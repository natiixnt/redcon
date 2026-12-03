"""Recall@k and token accounting for a file-ranking eval."""

from __future__ import annotations

import math
from pathlib import Path


def recall_at(ranked: list[str], truth: set[str], k: int) -> float:
    """Fraction of ground-truth files present in the first k ranked paths."""

    if not truth:
        return 0.0
    return len(set(ranked[:k]) & truth) / len(truth)


def whole_file_tokens(root: Path, paths: list[str]) -> int:
    """Heuristic token count (4 characters per token) of whole files."""

    total = 0
    for rel in paths:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if text:
            total += max(1, math.ceil(len(text) / 4))
    return total


def mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)
