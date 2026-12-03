"""Git co-change counts: files that land in the same commit.

A file that repeatedly changes next to a lexical hit is a better neighbor
than a file that merely imports the hit (or is imported by app.py). Huge
commits are ignored so a rename of the whole tree does not glue every file
together.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


def load_cochange(
    repo: Path,
    *,
    commits: int = 80,
    max_files_per_commit: int = 12,
) -> dict[str, dict[str, int]]:
    """Return ``path -> {other_path: shared_commit_count}`` for recent history.

    Paths are repo-relative and use forward slashes. A repository that is not
    a git checkout, or a history of one commit, yields an empty map.
    """

    if commits <= 0:
        return {}
    try:
        result = subprocess.run(
            [
                "git",
                "-c",
                "core.quotePath=false",
                "log",
                f"-n{commits}",
                "--name-only",
                "--format=%x1e",
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode != 0:
        return {}

    counts: dict[str, dict[str, int]] = {}
    for chunk in result.stdout.split("\x1e"):
        paths = []
        seen: set[str] = set()
        for line in chunk.splitlines():
            path = line.strip().replace("\\", "/")
            if not path or path in seen:
                continue
            seen.add(path)
            paths.append(path)
        if len(paths) < 2 or len(paths) > max_files_per_commit:
            continue
        for left in paths:
            bucket = counts.setdefault(left, {})
            for right in paths:
                if left == right:
                    continue
                bucket[right] = bucket.get(right, 0) + 1
    return counts
