"""Prompt block an orchestrator can paste into a worker before it starts.

`redcon plan --format seed` prints the selected paths plus symbol signatures.
Large files contribute signatures of the matching symbols, not the whole file,
so a 3_000 line module does not land in the prompt as 30k tokens.
"""

from __future__ import annotations

import re
from pathlib import Path

from redcon.core.text import task_keywords

_SIG_RES = (
    re.compile(r"^\s*(?:async\s+def|def|class)\s+\w+.*"),
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|interface|type)\s+\w+.*"),
    re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?[A-Za-z_]\w*.*"),
)

_LARGE_FILE_LINES = 250


def _signature_lines(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        if any(pattern.match(line) for pattern in _SIG_RES):
            if len(stripped) > 160:
                stripped = stripped[:157] + "..."
            found.append(stripped)
    return found


def _read(repo: Path, rel: str) -> str:
    try:
        return (repo / rel).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def render_seed_prompt(data: dict, *, limit: int = 8) -> str:
    """Render a worker pre-seed from a plan payload.

    `data` is the dict returned by ``RedconEngine.plan`` / ``run_plan``.
    """

    repo = Path(str(data.get("repo") or "."))
    terms = [term.lower() for term in task_keywords(str(data.get("task") or ""))]
    lines = [
        "Relevant files for this task. Read these first.",
        f"Task: {data.get('task', '')}",
        "",
    ]
    ranked = data.get("ranked_files") or []
    if not isinstance(ranked, list) or not ranked:
        lines.append("(no files matched)")
        return "\n".join(lines) + "\n"

    for index, item in enumerate(ranked[:limit], start=1):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "")
        score = item.get("score", 0)
        line_count = int(item.get("line_count") or 0)
        text = _read(repo, path)
        if line_count <= 0:
            line_count = text.count("\n") + (1 if text else 0)
        lines.append(f"{index}. {path} (score={score}, {line_count} lines)")
        signatures = _signature_lines(text)
        large = line_count > _LARGE_FILE_LINES
        if large:
            matched = [
                sig
                for sig in signatures
                if any(term in sig.lower() for term in terms)
            ]
            shown = matched[:8] or signatures[:4]
            if shown:
                lines.append("   large file: read these symbols, not the whole file")
                for sig in shown:
                    lines.append(f"   - {sig}")
            else:
                lines.append("   large file: no symbol signatures extracted")
        else:
            matched = [
                sig
                for sig in signatures
                if any(term in sig.lower() for term in terms)
            ]
            for sig in (matched or signatures)[:5]:
                lines.append(f"   - {sig}")
    lines.append("")
    return "\n".join(lines)
