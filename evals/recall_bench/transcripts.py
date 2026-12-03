"""Load eval tasks from Claude Code session transcripts.

A transcript is a JSONL file under ``~/.claude/projects``. The task is the
first user prompt. Ground truth is the set of ``file_path`` values on
Read / Edit / Write tool calls. Nothing here is uploaded; the owner runs
this against her own transcripts locally.

Default tools are Read, Edit, and Write. Pass ``tools={"edit", "write"}``
to keep only files the session actually changed.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

_TOOL_NAMES = {
    "read": "read",
    "edit": "edit",
    "write": "write",
    "read_file": "read",
    "write_file": "write",
}


def _text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in {None, "text"}:
                text = block.get("text") or ""
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(part.strip() for part in parts if part.strip()).strip()
    return ""


def _iter_tool_uses(message: Any) -> Iterable[dict[str, Any]]:
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            yield block


def _tool_path(block: dict[str, Any]) -> str | None:
    name = str(block.get("name") or "").lower()
    if name not in _TOOL_NAMES:
        return None
    payload = block.get("input") or block.get("parameters") or {}
    if not isinstance(payload, dict):
        return None
    raw = payload.get("file_path") or payload.get("path") or payload.get("target_file")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw.strip().replace("\\", "/")


def _relative(path: str, repo: Path | None) -> str | None:
    if repo is None:
        return path.lstrip("./")
    candidate = Path(path)
    if not candidate.is_absolute():
        return path.lstrip("./")
    try:
        return candidate.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return None


def load_transcript(
    path: Path,
    *,
    repo: Path | None = None,
    tools: set[str] | None = None,
) -> dict[str, Any] | None:
    """Return one task dict, or None when the session has no usable truth."""

    allowed = {name.lower() for name in (tools or {"read", "edit", "write"})}
    task = ""
    files: list[str] = []
    seen: set[str] = set()
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        message = event.get("message") if isinstance(event.get("message"), dict) else event
        role = str(event.get("type") or message.get("role") or "").lower()
        if role in {"user", "human"} and not task:
            text = _text_from_content(message.get("content"))
            if len(text) >= 12 and not text.startswith("<"):
                task = text
        for block in _iter_tool_uses(message):
            name = str(block.get("name") or "").lower()
            kind = _TOOL_NAMES.get(name)
            if kind is None or kind not in allowed:
                continue
            raw = _tool_path(block)
            if raw is None:
                continue
            rel = _relative(raw, repo)
            if rel and rel not in seen:
                seen.add(rel)
                files.append(rel)
    if not task or not files:
        return None
    return {
        "id": path.stem,
        "task": task,
        "relevant_files": files,
        "source": str(path),
    }


def load_transcripts(
    root: Path,
    *,
    repo: Path | None = None,
    tools: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Load every ``*.jsonl`` transcript under ``root`` (recursive)."""

    tasks: list[dict[str, Any]] = []
    paths = [root] if root.is_file() else sorted(root.rglob("*.jsonl"))
    for path in paths:
        loaded = load_transcript(path, repo=repo, tools=tools)
        if loaded is not None:
            loaded["repo"] = str(repo) if repo is not None else ""
            tasks.append(loaded)
    return tasks
