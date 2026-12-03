"""Independent rg-keyword and BM25 baselines.

These do not import Redcon's tokenizer, stop-word list, or stemmer. The
keyword arm matches the baseline from the 2026-12-03 review: ASCII words,
English stop-words only, path hits times 5, content hits capped at 5 per
keyword. Polish function words therefore stay in the query, and there is
no stemming.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "that",
    "this",
    "when",
    "add",
    "adds",
    "fix",
    "fixes",
    "make",
    "use",
    "uses",
    "via",
    "per",
    "all",
    "new",
    "now",
    "not",
    "are",
    "was",
    "were",
    "you",
    "your",
    "but",
    "its",
    "has",
    "had",
    "have",
    "will",
    "can",
    "our",
    "out",
}

_READ_CAP = 400_000


def _read(root: Path, rel: str) -> str:
    try:
        text = (root / rel).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    if len(text) <= _READ_CAP:
        return text
    half = _READ_CAP // 2
    return text[:half] + "\n" + text[-half:]


def keywords(task: str) -> list[str]:
    found: list[str] = []
    for word in _WORD.findall(task):
        lowered = word.lower()
        if lowered in _STOP or lowered in found:
            continue
        found.append(lowered)
    return found


def rg_keyword_rank(task: str, root: Path, files: list[str]) -> list[str]:
    """Path hits x5 plus content hits, capped at 5 per keyword per file."""

    terms = keywords(task)
    scored: list[tuple[float, str]] = []
    for rel in files:
        path_l = rel.lower()
        content_l = _read(root, rel).lower()
        score = 0.0
        for term in terms:
            score += 5.0 * path_l.count(term)
            score += float(min(content_l.count(term), 5))
        scored.append((score, rel))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [rel for score, rel in scored if score > 0]


def _tokens(text: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(text)]


def bm25_rank(task: str, root: Path, files: list[str]) -> list[str]:
    """BM25 over ASCII tokens. Path tokens are repeated so filenames count."""

    query = keywords(task)
    if not query or not files:
        return []
    docs: dict[str, list[str]] = {}
    for rel in files:
        body = _tokens(_read(root, rel))
        path_tokens = _tokens(rel.replace("/", " ").replace(".", " "))
        docs[rel] = body + path_tokens * 3
    n_docs = len(docs)
    df = dict.fromkeys(query, 0)
    tfs: dict[str, dict[str, int]] = {}
    lengths: dict[str, int] = {}
    for rel, tokens in docs.items():
        tf: dict[str, int] = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        tfs[rel] = tf
        lengths[rel] = max(1, len(tokens))
        for term in query:
            if term in tf:
                df[term] += 1
    avgdl = sum(lengths.values()) / n_docs
    k1 = 1.2
    b = 0.75
    idf = {term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
    scored: list[tuple[float, str]] = []
    for rel, tf in tfs.items():
        norm = k1 * (1.0 - b + b * lengths[rel] / avgdl)
        total = 0.0
        for term in query:
            freq = tf.get(term, 0)
            if freq:
                total += idf[term] * (freq * (k1 + 1.0)) / (freq + norm)
        scored.append((total, rel))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [rel for score, rel in scored if score > 0]
