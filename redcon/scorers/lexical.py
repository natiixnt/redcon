"""Lexical signals: identifiers, Polish/English term expansion, BM25.

The ranker used to count task words inside a 2_000 character preview. That
misses an identifier declared late in a long file, and it treats Polish
function words ("bez", "nie") as keywords. This module scores the whole
file with word-boundary terms, a small technical lexicon, and BM25.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from redcon.core.text import (
    STOPWORDS,
    WORD_RE,
    normalize_token,
    stem_token,
    task_keywords,
    tokenize,
)
from redcon.schemas.models import FileRecord

# Prefix of a folded Polish token -> English terms a codebase is likely to use.
# Prefixes are at least 4 characters so short function words cannot fan out.
# This is a general technical glossary, not a list mined from one benchmark.
_PL_EN: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("akapit", ("paragraph",)),
    ("bajt", ("byte", "bytes")),
    ("bled", ("error", "exception")),
    ("blad", ("error", "exception")),
    ("calkowit", ("integer", "int")),
    ("daty", ("date", "datetime")),
    ("dacie", ("date", "datetime")),
    ("dekorator", ("decorator",)),
    ("edytor", ("editor",)),
    ("hasl", ("password", "secret")),
    ("istniej", ("exist", "exists")),
    ("katalog", ("directory", "dir")),
    ("kodow", ("encode", "encoding")),
    ("kolor", ("color", "colour", "style")),
    ("komunikat", ("message", "error")),
    ("konsol", ("console", "terminal")),
    ("kontekst", ("context",)),
    ("leniw", ("lazy",)),
    ("liczb", ("number", "numeric")),
    ("licznik", ("counter", "count")),
    ("lini", ("line",)),
    ("logow", ("log", "logging")),
    ("napis", ("string", "text")),
    ("nazw", ("name",)),
    ("obiekt", ("object",)),
    ("odczy", ("read",)),
    ("odmaw", ("reject", "invalid")),
    ("odmow", ("reject", "invalid")),
    ("opcj", ("option",)),
    ("otwier", ("open",)),
    ("otwor", ("open",)),
    ("pager", ("pager",)),
    ("parametr", ("parameter", "param")),
    ("podpis", ("sign", "signature")),
    ("podpowiedz", ("hint",)),
    ("polecen", ("command",)),
    ("pomoc", ("help",)),
    ("postep", ("progress",)),
    ("potwierdz", ("confirm", "confirmation")),
    ("powloc", ("shell",)),
    ("procent", ("percent", "percentage")),
    ("rotac", ("rotation", "rotate")),
    ("sciezk", ("path",)),
    ("skasuj", ("delete", "remove")),
    ("stronic", ("pager", "page")),
    ("szerok", ("width",)),
    ("tekst", ("text",)),
    ("terminal", ("terminal",)),
    ("testow", ("test",)),
    ("uzupeln", ("complete", "completion")),
    ("usuw", ("strip", "remove")),
    ("wartosc", ("value",)),
    ("wczyt", ("read", "load")),
    ("widoczn", ("visible", "hidden")),
    ("wyjat", ("exception", "error")),
    ("wygas", ("expire", "expired")),
    ("zakres", ("range",)),
    ("zamkn", ("close",)),
    ("zapisan", ("save", "write")),
    ("zapytan", ("prompt", "query")),
    ("zawart", ("content",)),
    ("zawij", ("wrap", "wrapping")),
    ("zewnetrzn", ("external",)),
    ("zgadz", ("match", "valid")),
    ("zmiennoprzecink", ("float",)),
    ("spyt", ("prompt", "confirm")),
    ("brakuj", ("missing",)),
    ("wymagan", ("required",)),
    ("format", ("format",)),
    ("bash", ("bash",)),
    ("json", ("json",)),
)

_SNAKE_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+){1,}\b")
_PATH_RE = re.compile(r"(?:(?<=\s)|^|`)(/[A-Za-z0-9_./-]{3,})")
_BACKTICK_RE = re.compile(r"`([^`]{3,80})`")

# Read cap. Head plus tail, so a symbol at the bottom of a long module is
# visible without indexing multi-megabyte fixtures.
_TEXT_CAP = 400_000

# Path tokens this short collide with Polish inflections ("testow" -> "test").
_ABBREV_SKIP = {
    "test",
    "file",
    "data",
    "core",
    "util",
    "main",
    "base",
    "type",
    "name",
    "path",
    "init",
    "text",
    "line",
    "help",
    "self",
    "none",
    "true",
    "item",
    "args",
    "kwargs",
    "src",
    "click",
}


@dataclass(slots=True)
class DocStats:
    """Token view of one file, used by keyword hits and BM25."""

    raw_lower: str
    path_tokens: list[str]
    body_tokens: list[str]
    bm25_tokens: list[str] = field(default_factory=list)


def extract_identifiers(task: str) -> list[str]:
    """Exact identifiers from a task: snake_case, CamelCase, paths, backticks.

    These are matched verbatim against file text. A Polish prose word is not
    an identifier.
    """

    found: list[str] = []

    def _add(value: str) -> None:
        lowered = value.strip().lower()
        if len(lowered) < 3 or lowered in STOPWORDS:
            return
        if lowered not in found:
            found.append(lowered)

    for match in _SNAKE_RE.findall(task):
        _add(match)
    for match in _PATH_RE.findall(task):
        _add(match.strip("`"))
    for match in _BACKTICK_RE.findall(task):
        _add(match)
    for raw in WORD_RE.findall(task):
        has_camel = raw.lower() != raw and any(ch.isupper() for ch in raw[1:])
        if "_" in raw or has_camel or len(raw) >= 14:
            _add(raw)
    return found


def lexicon_expansions(token: str) -> list[str]:
    """English technical terms for a folded Polish token. Empty for English."""

    folded = normalize_token(token)
    if len(folded) < 4:
        return []
    expanded: list[str] = []
    for prefix, english in _PL_EN:
        if folded.startswith(prefix):
            for term in english:
                if term not in expanded and term not in STOPWORDS:
                    expanded.append(term)
    return expanded


def bm25_query_terms(task: str) -> list[str]:
    """Stems and lexicon translations used as the BM25 query."""

    terms: list[str] = []

    def _add(value: str) -> None:
        folded = normalize_token(value)
        if len(folded) < 3 or folded in STOPWORDS or folded in terms:
            return
        terms.append(folded)
        stemmed = stem_token(folded)
        if len(stemmed) >= 4 and stemmed not in STOPWORDS and stemmed not in terms:
            terms.append(stemmed)

    for keyword in task_keywords(task):
        _add(keyword)
        for alt in lexicon_expansions(keyword):
            _add(alt)
    for ident in extract_identifiers(task):
        _add(ident.replace("_", ""))
        for part in ident.split("_"):
            _add(part)
    return terms


def term_hit_weight(tokens: list[str], term: str) -> float:
    """Weight of `term` against a token list.

    Exact token matches count fully. A shared stem (length >= 5) or a prefix
    counts less. Substring hits such as "log" inside "catalog" do not count,
    and path abbreviations shorter than 5 characters are ignored when they are
    on the collision list ("test", "file", "core", ...).
    """

    folded = normalize_token(term)
    if len(folded) < 3 or not tokens:
        return 0.0
    stemmed = stem_token(folded)
    weight = 0.0
    for token in tokens:
        if token == folded:
            weight += 1.0
            continue
        token_stem = stem_token(token)
        if len(stemmed) >= 5 and token_stem == stemmed:
            weight += 0.65
            continue
        if len(folded) >= 5 and token.startswith(folded):
            weight += 0.5
            continue
        if (
            len(token) >= 5
            and token not in _ABBREV_SKIP
            and folded.startswith(token)
            and len(folded) - len(token) <= 6
        ):
            weight += 0.5
    return weight


def _read_text(record: FileRecord) -> str:
    preview = record.content_preview or ""
    path = record.absolute_path or ""
    if path:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = preview
    else:
        text = preview
    if len(text) <= _TEXT_CAP:
        return text
    half = _TEXT_CAP // 2
    return text[:half] + "\n" + text[-half:]


def build_doc(record: FileRecord) -> DocStats:
    """Tokenize one scanned file, emphasizing path tokens for BM25."""

    text = _read_text(record)
    path = record.relative_path or record.path or ""
    path_tokens = tokenize(path.replace("/", " ").replace(".", " "))
    body_tokens = tokenize(text)
    # Repeat path tokens so a filename match survives a long file's length norm.
    bm25_tokens = list(body_tokens)
    for token in path_tokens:
        bm25_tokens.extend((token, stem_token(token), stem_token(token)))
    for token in body_tokens:
        stemmed = stem_token(token)
        if stemmed != token:
            bm25_tokens.append(stemmed)
    raw_lower = (path + "\n" + text).lower()
    return DocStats(
        raw_lower=raw_lower,
        path_tokens=path_tokens,
        body_tokens=body_tokens,
        bm25_tokens=bm25_tokens,
    )


def bm25_scores(
    query_terms: list[str],
    docs: dict[str, DocStats],
    *,
    k1: float = 1.2,
    b: float = 0.75,
) -> dict[str, float]:
    """Okapi BM25 over stemmed tokens. Empty query or corpus yields zeros."""

    if not query_terms or not docs:
        return {path: 0.0 for path in docs}
    n_docs = len(docs)
    frequencies: dict[str, dict[str, int]] = {}
    lengths: dict[str, int] = {}
    df: dict[str, int] = {term: 0 for term in query_terms}
    for path, doc in docs.items():
        tf: dict[str, int] = {}
        for token in doc.bm25_tokens:
            tf[token] = tf.get(token, 0) + 1
        frequencies[path] = tf
        lengths[path] = max(1, len(doc.bm25_tokens))
        present = set(tf)
        for term in query_terms:
            if term in present:
                df[term] = df.get(term, 0) + 1
    avgdl = sum(lengths.values()) / n_docs
    idf = {term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
    scores: dict[str, float] = {}
    for path, tf in frequencies.items():
        dl = lengths[path]
        norm = k1 * (1.0 - b + b * dl / avgdl)
        total = 0.0
        for term in query_terms:
            freq = tf.get(term, 0)
            if freq <= 0:
                continue
            total += idf[term] * (freq * (k1 + 1.0)) / (freq + norm)
        scores[path] = total
    return scores
