"""Relevance scoring stage for repository files."""

from __future__ import annotations

import logging
import re
from collections import defaultdict

from redcon.config import ScoreSettings
from redcon.core.text import task_keywords, tokenize
from redcon.schemas.models import FileRecord, RankedFile
from redcon.scorers.history import TaskSimilarityCallable, compute_historical_adjustments
from redcon.scorers.import_graph import build_import_graph
from redcon.scorers.lexical import (
    bm25_query_terms,
    bm25_scores,
    build_doc,
    extract_identifiers,
    lexicon_expansions,
    term_hit_weight,
)

logger = logging.getLogger(__name__)

_PATH_SEG_RE = re.compile(r"[a-z0-9]+")


def _path_tokens(path_lower: str) -> frozenset[str]:
    """Extract word tokens from a file path (split on separators, min 4 chars)."""
    return frozenset(t for t in _PATH_SEG_RE.findall(path_lower) if len(t) >= 4)


def _add_reason(reasons: list[str], reason: str) -> None:
    if reason not in reasons:
        reasons.append(reason)


def _format_graph_reason(prefix: str, related: set[str]) -> str:
    sorted_related = sorted(related)
    if len(sorted_related) == 1:
        return f"{prefix}: {sorted_related[0]}"
    return f"{prefix}: {sorted_related[0]} (+{len(sorted_related) - 1} more)"


_PY_TEST_PREFIX_RE = re.compile(r"^test_(.+)\.py$")
_PY_TEST_SUFFIX_RE = re.compile(r"^(.+)_test\.py$")
_GO_TEST_RE = re.compile(r"^(.+)_test\.go$")
_JS_TEST_RE = re.compile(r"^(.+)\.(?:test|spec)\.(?:ts|tsx|js|jsx|mjs|cjs)$")


def _test_base_name(filename: str) -> str | None:
    """Return the source stem a test filename refers to, or None if not a test."""
    for pattern in (_PY_TEST_PREFIX_RE, _PY_TEST_SUFFIX_RE, _GO_TEST_RE, _JS_TEST_RE):
        match = pattern.match(filename)
        if match:
            return match.group(1)
    return None


def _build_test_source_pairs(files: list[FileRecord]) -> dict[str, set[str]]:
    """Map each file to its test/source counterparts by filename.

    Pairs ``test_foo.py``/``foo_test.py``/``foo_test.go``/``foo.test.ts`` with a
    same-repo source file whose stem is ``foo``. Bidirectional, so a relevant
    source pulls in its test and vice versa.
    """
    tests_by_base: dict[tuple[str, str], set[str]] = defaultdict(set)
    sources_by_base: dict[tuple[str, str], set[str]] = defaultdict(set)
    for record in files:
        filename = record.path.rsplit("/", 1)[-1].lower()
        key_repo = record.repo_label or ""
        base = _test_base_name(filename)
        if base is not None:
            tests_by_base[(key_repo, base)].add(record.path)
        elif "." in filename:
            stem = filename.rsplit(".", 1)[0]
            if stem:
                sources_by_base[(key_repo, stem)].add(record.path)

    pairs: dict[str, set[str]] = defaultdict(set)
    for key, test_paths in tests_by_base.items():
        source_paths = sources_by_base.get(key)
        if not source_paths:
            continue
        for test_path in test_paths:
            for source_path in source_paths:
                if test_path == source_path:
                    continue
                pairs[test_path].add(source_path)
                pairs[source_path].add(test_path)
    return pairs


def score_files(
    task: str,
    files: list[FileRecord],
    settings: ScoreSettings | None = None,
    *,
    history_entries=None,
    similarity: TaskSimilarityCallable | None = None,
    dirty_paths: set[str] | None = None,
    recent_paths: dict[str, float] | None = None,
    changed_paths: set[str] | None = None,
    cochange: dict[str, dict[str, int]] | None = None,
) -> list[RankedFile]:
    """Score files for a task using deterministic keyword and import-graph heuristics."""

    # Handle empty task string - return 0 score for all files with a warning
    if not task or not task.strip():
        logger.warning("Empty task string provided - returning zero scores for all files")
        return []

    cfg = settings if settings is not None else ScoreSettings()
    keywords = task_keywords(task)
    identifiers = extract_identifiers(task)
    docs = {record.path: build_doc(record) for record in files}
    raw_bm25 = bm25_scores(bm25_query_terms(task), docs)
    bm25_peak = max(raw_bm25.values(), default=0.0)

    heuristic_scores: dict[str, float] = {}
    lexical_scores: dict[str, float] = {}
    reasons_by_path: dict[str, list[str]] = {}
    breakdowns: dict[str, dict[str, float]] = {}

    for record in files:
        # Handle None values in file metadata gracefully (use defaults)
        path_lower = (record.path or "").lower()
        doc = docs[record.path]
        score = 0.0
        reasons: list[str] = []
        breakdown: dict[str, float] = {}

        for critical_keyword in cfg.critical_path_keywords:
            if critical_keyword and critical_keyword in path_lower:
                score += cfg.critical_path_bonus
                breakdown["critical_path"] = (
                    breakdown.get("critical_path", 0) + cfg.critical_path_bonus
                )
                _add_reason(reasons, f"critical path keyword '{critical_keyword}'")

        path_tokens = doc.path_tokens or list(_path_tokens(path_lower))
        symbols_lower = tokenize(record.symbol_names or "")
        for keyword in keywords:
            path_weight = term_hit_weight(path_tokens, keyword)
            # A literal path substring still counts for multi-segment names
            # ("auth" inside "auth_middleware.py") when tokenization split it.
            if path_weight <= 0 and len(keyword) >= 4 and keyword in path_lower:
                path_weight = 1.0
            content_weight = term_hit_weight(doc.body_tokens, keyword)
            symbol_weight = term_hit_weight(symbols_lower, keyword) if symbols_lower else 0.0
            if path_weight > 0:
                delta = cfg.path_keyword_weight * min(path_weight, 3.0)
                score += delta
                breakdown["path_keyword"] = breakdown.get("path_keyword", 0) + delta
                _add_reason(reasons, f"path contains '{keyword}'")
            elif tokens_matching := [
                t for t in _path_tokens(path_lower) if len(t) >= 5 and keyword.startswith(t)
            ]:
                delta = cfg.path_keyword_weight * 0.6
                score += delta
                breakdown["path_keyword"] = breakdown.get("path_keyword", 0) + delta
                _add_reason(
                    reasons, f"path abbreviation '{tokens_matching[0]}' matches '{keyword}'"
                )
            if content_weight > 0:
                delta = min(cfg.content_keyword_cap, cfg.content_keyword_weight * content_weight)
                score += delta
                breakdown["content_keyword"] = breakdown.get("content_keyword", 0) + delta
                _add_reason(reasons, f"content mentions '{keyword}'")
            if symbol_weight > 0 and content_weight <= 0:
                delta = min(cfg.content_keyword_cap, cfg.symbol_name_weight * symbol_weight)
                score += delta
                breakdown["symbol_match"] = breakdown.get("symbol_match", 0) + delta
                _add_reason(reasons, f"defines symbol matching '{keyword}'")

        identifier_total = 0.0
        for ident in identifiers:
            in_content = ident in doc.raw_lower
            in_path = ident in path_lower
            if not in_content and not in_path:
                continue
            delta = 0.0
            if in_content:
                delta += 4.0
                # A definition outranks a file that only imports or calls it.
                if (
                    f"def {ident}" in doc.raw_lower
                    or f"class {ident}" in doc.raw_lower
                    or f"function {ident}" in doc.raw_lower
                    or f"func {ident}" in doc.raw_lower
                ):
                    delta += 3.0
            if in_path:
                delta += 2.0
            identifier_total += delta
            _add_reason(reasons, f"exact identifier '{ident}'")
        if identifier_total > 0:
            identifier_total = min(16.0, identifier_total)
            score += identifier_total
            breakdown["identifier"] = identifier_total

        if bm25_peak > 0:
            # Kept smaller than the history cap (3) so a repeated prior
            # selection can still overturn a close lexical call.
            bm25_delta = 1.0 * (raw_bm25.get(record.path, 0.0) / bm25_peak)
            if bm25_delta >= 0.05:
                score += bm25_delta
                breakdown["bm25"] = round(bm25_delta, 3)
                _add_reason(reasons, "bm25 term match")

        lexicon_hits = 0
        for keyword in keywords:
            for alt in lexicon_expansions(keyword):
                if (
                    term_hit_weight(doc.body_tokens, alt) > 0
                    or term_hit_weight(doc.path_tokens, alt) > 0
                ):
                    lexicon_hits += 1
        if lexicon_hits:
            lexicon_delta = min(3.0, 1.4 * lexicon_hits)
            score += lexicon_delta
            breakdown["lexicon"] = round(lexicon_delta, 3)
            _add_reason(reasons, "translated term match")

        name = record.path.rsplit("/", 1)[-1].lower()
        signals = cfg.signal_files
        if name in signals:
            score += signals[name]
            breakdown["signal_file"] = signals[name]
            _add_reason(reasons, f"signal file {name}")

        if (record.extension or "") in cfg.code_extensions:
            score += cfg.code_extension_bonus
            breakdown["code_extension"] = cfg.code_extension_bonus

        if "test" in path_lower:
            score += cfg.test_path_bonus
            breakdown["test_proximity"] = cfg.test_path_bonus
            _add_reason(reasons, "test proximity")

        if (record.line_count or 0) > cfg.large_file_line_threshold:
            score -= cfg.large_file_penalty
            breakdown["large_file_penalty"] = -cfg.large_file_penalty

        if dirty_paths and cfg.git_dirty_boost > 0 and (record.relative_path or "") in dirty_paths:
            score += cfg.git_dirty_boost
            breakdown["git_dirty"] = cfg.git_dirty_boost
            _add_reason(reasons, "has uncommitted changes")

        if recent_paths and cfg.git_recent_boost > 0:
            recency = recent_paths.get(record.relative_path or "", 0.0)
            if recency > 0:
                delta = round(cfg.git_recent_boost * recency, 3)
                score += delta
                breakdown["git_recent"] = delta
                _add_reason(reasons, "recently committed")

        lexical_scores[record.path] = (
            breakdown.get("path_keyword", 0.0)
            + breakdown.get("content_keyword", 0.0)
            + breakdown.get("symbol_match", 0.0)
            + breakdown.get("identifier", 0.0)
            + breakdown.get("bm25", 0.0)
            + breakdown.get("lexicon", 0.0)
        )
        heuristic_scores[record.path] = score
        reasons_by_path[record.path] = reasons
        breakdowns[record.path] = breakdown

        logger.debug(
            "Scored %s: %.3f (reasons: %s)",
            record.path,
            score,
            ", ".join(reasons) if reasons else "none",
        )

    # -- File-role multipliers --
    if cfg.role_multipliers:
        keywords_lower = {k.lower() for k in keywords}
        for record in files:
            # record.role is populated at scan time and cached in the index.
            role = record.role
            multiplier = cfg.role_multipliers.get(role, 1.0)
            # Override: when task keywords mention the role's domain, boost
            # instead of penalizing (e.g. "test" keyword boosts test files).
            for override_role, override_keywords in (cfg.role_keyword_overrides or {}).items():
                if role == override_role and any(kw in keywords_lower for kw in override_keywords):
                    multiplier = cfg.role_keyword_override_multiplier
                    break
            if multiplier != 1.0:
                old_score = heuristic_scores[record.path]
                heuristic_scores[record.path] = old_score * multiplier
                reasons = reasons_by_path[record.path]
                _add_reason(reasons, f"role={role} (x{multiplier:.1f})")
                breakdowns[record.path]["role_multiplier"] = multiplier

    if cfg.test_pair_boost > 0 and files:
        pairs = _build_test_source_pairs(files)
        if pairs:
            # Seed on genuine keyword/path relevance (before graph propagation)
            # so a relevant file pulls its test/source counterpart along.
            pair_seed = {
                path
                for path, score in heuristic_scores.items()
                if score >= cfg.graph_seed_score_threshold
                and lexical_scores.get(path, 0.0) >= 1.0
            }
            for record in files:
                path = record.path
                relevant_pair = pairs.get(path, set()) & pair_seed
                if relevant_pair:
                    heuristic_scores[path] += cfg.test_pair_boost
                    breakdowns.setdefault(path, {})["test_pair"] = cfg.test_pair_boost
                    _add_reason(
                        reasons_by_path[path],
                        _format_graph_reason("paired with relevant file", relevant_pair),
                    )

    if cfg.enable_import_graph_signals and files:
        graph = build_import_graph(files, entrypoint_filenames=cfg.entrypoint_filenames)

        # Graph propagation model:
        # 1) Seed only files with a real lexical hit (not merely "is code"
        #    or "is imported by app.py").
        # 2) One-hop neighbors get a bonus. Hubs that import many modules
        #    are decayed by out-degree so they cannot outrank the hit.
        # 3) Two hops get a smaller bonus and never fan out through a hub.
        seed_paths = {
            path
            for path, score in heuristic_scores.items()
            if score >= cfg.graph_seed_score_threshold
            and lexical_scores.get(path, 0.0) >= 1.0
        }
        if not seed_paths:
            positive = sorted(
                (
                    (path, lexical)
                    for path, lexical in lexical_scores.items()
                    if lexical > 0
                ),
                key=lambda item: (-item[1], item[0]),
            )
            if positive:
                seed_paths = {positive[0][0]}

        one_hop: set[str] = set()
        for seed in seed_paths:
            one_hop |= graph.outgoing.get(seed, set())
            one_hop |= graph.incoming.get(seed, set())
        one_hop -= seed_paths
        two_hop: set[str] = set()
        for node in one_hop:
            # A hub (app.py importing the world) must not spread relevance
            # to every module it happens to import.
            if len(graph.outgoing.get(node, ())) > 8:
                continue
            two_hop |= graph.outgoing.get(node, set())
            two_hop |= graph.incoming.get(node, set())
        two_hop -= seed_paths
        two_hop -= one_hop
        two_hop -= graph.entrypoints

        for record in files:
            path = record.path
            score = heuristic_scores[path]
            reasons = reasons_by_path[path]

            bd = breakdowns.get(path, {})
            graph_total = 0.0

            inbound_from_seed = graph.incoming.get(path, set()) & seed_paths
            if inbound_from_seed:
                bonus = min(
                    cfg.graph_bonus_cap,
                    cfg.graph_imported_by_relevant_bonus * len(inbound_from_seed),
                )
                score += bonus
                graph_total += bonus
                _add_reason(
                    reasons, _format_graph_reason("imported by relevant file", inbound_from_seed)
                )

            outbound_to_seed = graph.outgoing.get(path, set()) & seed_paths
            if outbound_to_seed:
                bonus = min(
                    cfg.graph_bonus_cap, cfg.graph_depends_on_relevant_bonus * len(outbound_to_seed)
                )
                out_degree = len(graph.outgoing.get(path, ()))
                if out_degree >= 6:
                    bonus *= 6.0 / out_degree
                score += bonus
                graph_total += bonus
                _add_reason(
                    reasons, _format_graph_reason("depends on relevant module", outbound_to_seed)
                )

            adjacent_entrypoints = (
                graph.incoming.get(path, set()) | graph.outgoing.get(path, set())
            ) & graph.entrypoints
            # Adjacency to app.py/main.py is not evidence on its own. Only a
            # file that already matches the task gets the small nudge.
            if adjacent_entrypoints and lexical_scores.get(path, 0.0) >= 1.0:
                score += cfg.graph_entrypoint_adjacency_bonus
                graph_total += cfg.graph_entrypoint_adjacency_bonus
                _add_reason(
                    reasons, _format_graph_reason("adjacent to entrypoint", adjacent_entrypoints)
                )

            if path in two_hop:
                bonus = min(0.8, cfg.graph_depends_on_relevant_bonus * 0.45)
                score += bonus
                graph_total += bonus
                _add_reason(reasons, "near a relevant file")

            if graph_total > 0:
                bd["import_graph"] = round(graph_total, 3)
                breakdowns[path] = bd

            heuristic_scores[path] = score
            reasons_by_path[path] = reasons

    if cochange and files:
        lexical_seeds = {
            path
            for path, lexical in lexical_scores.items()
            if lexical >= 1.0 and heuristic_scores.get(path, 0.0) >= cfg.graph_seed_score_threshold
        }
        if not lexical_seeds:
            lexical_seeds = {
                path
                for path, lexical in lexical_scores.items()
                if lexical == max(lexical_scores.values(), default=0.0) and lexical > 0
            }
        rel_of = {
            record.path: (record.relative_path or record.path) for record in files
        }
        path_of = {rel: path for path, rel in rel_of.items()}
        for seed in lexical_seeds:
            partners = cochange.get(rel_of.get(seed, ""), {})
            if len(partners) > 25:
                continue
            for other_rel, count in partners.items():
                if count < 2:
                    continue
                other = path_of.get(other_rel)
                if other is None or other in lexical_seeds:
                    continue
                if len(cochange.get(other_rel, {})) > 25:
                    continue
                bd = breakdowns.setdefault(other, {})
                already = bd.get("cochange", 0.0)
                room = max(0.0, 1.5 - already)
                bonus = min(room, min(1.0, 0.3 * count))
                if bonus <= 0:
                    continue
                heuristic_scores[other] = heuristic_scores.get(other, 0.0) + bonus
                bd["cochange"] = round(already + bonus, 3)
                _add_reason(
                    reasons_by_path.setdefault(other, []),
                    "changes alongside a relevant file",
                )

    # -- Changed-file targeting --
    # Files named as changed (and their one-hop import-graph neighbours) get a
    # deterministic boost so a task scoped to a diff surfaces what it touches.
    if changed_paths and (cfg.changed_file_boost > 0 or cfg.changed_neighbor_boost > 0):
        by_rel: dict[str, str] = {}
        by_path: dict[str, str] = {}
        for record in files:
            by_path[record.path] = record.path
            if record.relative_path:
                by_rel.setdefault(record.relative_path, record.path)
        matched: set[str] = set()
        for cp in changed_paths:
            resolved = by_rel.get(cp) or by_path.get(cp)
            if resolved is not None:
                matched.add(resolved)
        neighbours: set[str] = set()
        if matched and cfg.changed_neighbor_boost > 0:
            graph = build_import_graph(files, entrypoint_filenames=cfg.entrypoint_filenames)
            for path in matched:
                neighbours |= graph.incoming.get(path, set())
                neighbours |= graph.outgoing.get(path, set())
            neighbours -= matched
        if cfg.changed_file_boost > 0:
            for path in sorted(matched):
                heuristic_scores[path] = heuristic_scores.get(path, 0.0) + cfg.changed_file_boost
                bd = breakdowns.setdefault(path, {})
                bd["changed_file"] = round(bd.get("changed_file", 0.0) + cfg.changed_file_boost, 3)
                _add_reason(reasons_by_path.setdefault(path, []), "explicitly changed file")
        if cfg.changed_neighbor_boost > 0:
            for path in sorted(neighbours):
                heuristic_scores[path] = (
                    heuristic_scores.get(path, 0.0) + cfg.changed_neighbor_boost
                )
                bd = breakdowns.setdefault(path, {})
                bd["changed_neighbor"] = round(
                    bd.get("changed_neighbor", 0.0) + cfg.changed_neighbor_boost, 3
                )
                _add_reason(
                    reasons_by_path.setdefault(path, []),
                    "imports or imported by a changed file",
                )

    historical_adjustments = compute_historical_adjustments(
        task,
        files,
        cfg,
        history_entries=history_entries,
        similarity=similarity,
    )

    ranked: list[RankedFile] = []
    for record in files:
        heuristic_score = round(heuristic_scores[record.path], 3)
        historical_score = historical_adjustments.get(record.path, None)
        historical_value = historical_score.score if historical_score is not None else 0.0
        combined_score = round(heuristic_scores[record.path] + historical_value, 3)
        # Floor at 0. A hard cap of 10 flattened every file that matched a few
        # common terms, so recall@k fell back to sorting by path.
        combined_score = max(0.0, combined_score)
        heuristic_score = max(0.0, heuristic_score)
        if combined_score <= 0:
            continue
        reasons = reasons_by_path[record.path]
        if historical_score is not None:
            for reason in historical_score.reasons:
                _add_reason(reasons, reason)
        bd = breakdowns.get(record.path, {})
        if historical_value:
            bd["historical"] = round(historical_value, 3)
        logger.debug(
            "Final ranked score for %s: %.3f (heuristic=%.3f, historical=%.3f)",
            record.path,
            combined_score,
            heuristic_score,
            historical_value,
        )
        ranked.append(
            RankedFile(
                file=record,
                score=combined_score,
                heuristic_score=heuristic_score,
                historical_score=round(historical_value, 3),
                reasons=reasons[:6],
                score_breakdown={k: round(v, 3) for k, v in bd.items()},
                role=record.role,
            )
        )

    ranked.sort(key=lambda item: (-item.score, item.file.path))
    return ranked
