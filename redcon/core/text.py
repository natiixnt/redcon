"""Text normalization helpers used by scoring and compression."""

from __future__ import annotations

import re
import unicodedata

_WORD_RE = re.compile(r"[A-Za-z\u00C0-\u024F][A-Za-z0-9_\u00C0-\u024F]{2,}")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

# English function words and verbs that show up in task prose, plus a few
# identifiers that appear in almost every Python file and carry no task signal.
_EN_STOP = {
    "add",
    "fix",
    "for",
    "the",
    "with",
    "to",
    "and",
    "api",
    "refactor",
    "change",
    "update",
    "use",
    "from",
    "into",
    "make",
    "move",
    "also",
    "when",
    "that",
    "this",
    "based",
    "its",
    "per",
    "non",
    "via",
    "any",
    "few",
    "too",
    "yet",
    "now",
    "how",
    "why",
    "was",
    "has",
    "had",
    "but",
    "not",
    "all",
    "can",
    "may",
    "our",
    "let",
    "old",
    "are",
    "were",
    "been",
    "being",
    "have",
    "does",
    "did",
    "will",
    "would",
    "could",
    "should",
    "shall",
    "might",
    "must",
    "about",
    "after",
    "before",
    "between",
    "through",
    "during",
    "while",
    "where",
    "which",
    "what",
    "your",
    "you",
    "their",
    "them",
    "they",
    "she",
    "him",
    "her",
    "his",
    "out",
    "off",
    "very",
    "just",
    "than",
    "then",
    "more",
    "most",
    "some",
    "each",
    "other",
    "such",
    "only",
    "same",
    "over",
    "under",
    "again",
    "once",
    "file",
    "time",
    "self",
    "none",
    "true",
    "data",
}

# Polish function words and the same class of task verbs ("napraw", "dodaj").
# Compared after diacritics are stripped, so "się" and "sie" both drop.
_PL_STOP = {
    "aby",
    "albo",
    "ale",
    "ani",
    "bez",
    "bedzie",
    "beda",
    "byc",
    "byl",
    "byla",
    "byly",
    "bylo",
    "cala",
    "cale",
    "caly",
    "cos",
    "czy",
    "dla",
    "dlaczego",
    "dlatego",
    "gdy",
    "gdzie",
    "jego",
    "jej",
    "jest",
    "jestem",
    "jestes",
    "jesli",
    "jezeli",
    "juz",
    "kiedy",
    "kilka",
    "kilku",
    "ktora",
    "ktore",
    "ktory",
    "ktorzy",
    "ktos",
    "lub",
    "maja",
    "malo",
    "miec",
    "mimo",
    "mnie",
    "moze",
    "mozna",
    "nad",
    "nam",
    "nas",
    "nawet",
    "nich",
    "nie",
    "niej",
    "niego",
    "nigdy",
    "nim",
    "one",
    "oraz",
    "oto",
    "pod",
    "podczas",
    "pomiedzy",
    "poniewaz",
    "przed",
    "przez",
    "przy",
    "prosze",
    "rowniez",
    "sie",
    "sobie",
    "tak",
    "takze",
    "tam",
    "tej",
    "temu",
    "ten",
    "teraz",
    "tez",
    "tego",
    "tylko",
    "trzeba",
    "tutaj",
    "twoj",
    "tym",
    "was",
    "wedlug",
    "wiele",
    "wiecej",
    "wiec",
    "wobec",
    "wtedy",
    "wszystkie",
    "wszystko",
    "zamiast",
    "zanim",
    "zatem",
    "zeby",
    "znowu",
    "zostal",
    "zostala",
    "zostanie",
    "bardzo",
    "bardziej",
    "jednak",
    "inne",
    "inna",
    "inny",
    "jaka",
    "jaki",
    "jakie",
    "jakis",
    "nic",
    "potem",
    "najpierw",
    "nastepnie",
    "prawie",
    "czesto",
    "rzadko",
    "duzo",
    "kazdy",
    "kazda",
    "kazde",
    "oprocz",
    "wewnatrz",
    "napraw",
    "naprawic",
    "popraw",
    "poprawic",
    "dodaj",
    "dodac",
    "usun",
    "usunac",
    "zmien",
    "zmienic",
    "zmieniaj",
    "zrob",
    "zrobic",
    "uzyj",
    "uzyc",
    "uzywaj",
    "pokaz",
    "pokazac",
    "pokazywac",
    "wyswietl",
    "wyswietlac",
    "wyswietlic",
    "rzuc",
    "rzucac",
    "zwroc",
    "zwrocic",
    "przyjmij",
    "przyjac",
    "sprawdz",
    "sprawdzic",
    "wdroz",
    "wdrozyc",
}

_STOP = _EN_STOP | _PL_STOP
STOPWORDS = _STOP
WORD_RE = _WORD_RE

# Longest-first inflectional suffixes. A suffix is removed only when the
# remaining stem is at least 4 characters, and at most one suffix is removed.
_SUFFIXES = (
    "acjami",
    "acjach",
    "acja",
    "acji",
    "acje",
    "iami",
    "owie",
    "ami",
    "ach",
    "owi",
    "owe",
    "owy",
    "ych",
    "ymi",
    "ego",
    "emu",
    "ing",
    "ies",
    "iem",
    "om",
    "ow",
    "em",
    "ie",
    "ia",
    "iu",
    "te",
    "ty",
    "ta",
    "ed",
    "es",
    "a",
    "e",
    "i",
    "y",
    "u",
    "s",
)


def strip_diacritics(text: str) -> str:
    """Fold Latin diacritics so Polish and ASCII forms compare equal."""

    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_token(token: str) -> str:
    """Lowercase and strip diacritics."""

    return strip_diacritics(token).lower()


def stem_token(token: str) -> str:
    """Light English/Polish stem. Deterministic, one suffix, no dictionary."""

    stemmed = normalize_token(token)
    if len(stemmed) <= 4:
        return stemmed
    for suffix in _SUFFIXES:
        if not stemmed.endswith(suffix):
            continue
        remain = len(stemmed) - len(suffix)
        if remain < 4:
            continue
        stemmed = stemmed[:remain]
        if suffix == "ing" and len(stemmed) >= 4 and stemmed[-1] == stemmed[-2]:
            stemmed = stemmed[:-1]
        break
    return stemmed


def tokenize(text: str) -> list[str]:
    """Split text into normalized tokens, breaking camelCase and snake_case."""

    tokens: list[str] = []
    for raw in _WORD_RE.findall(text):
        parts = _CAMEL_RE.split(raw)
        for part in parts:
            for piece in part.split("_"):
                norm = normalize_token(piece)
                if len(norm) >= 3 and norm not in _STOP:
                    tokens.append(norm)
    return tokens


def task_keywords(task: str) -> list[str]:
    """Extract deduplicated scoring keywords from a task description.

    Handles CamelCase / PascalCase and snake_case by keeping the whole token
    and its parts. Polish diacritics are folded and Polish stop-words are
    dropped, so a task like "bez rotacji logow" keeps "rotacji" and "logow".
    3-character acronyms are preserved; 1-2 character noise is filtered.
    """

    pool: list[str] = []
    for raw in _WORD_RE.findall(task):
        parts = _CAMEL_RE.split(raw)
        pieces: list[str] = []
        for part in parts:
            pieces.extend(part.split("_"))
        # Whole token first when it is a single identifier (no snake split).
        if "_" not in raw and len(parts) == 1:
            pool.append(normalize_token(raw))
        else:
            pool.append(normalize_token(raw.replace("_", "")))
            pool.extend(normalize_token(piece) for piece in pieces if len(piece) >= 3)
        if len(parts) > 1:
            pool.extend(normalize_token(part) for part in parts if len(part) >= 3)

    unique: list[str] = []
    for term in pool:
        if len(term) < 3:
            continue
        if term in _STOP:
            continue
        if term not in unique:
            unique.append(term)
    return unique[:24]


def clamp(value: float, low: float, high: float) -> float:
    """Clamp a numeric value to a closed range."""

    return max(low, min(value, high))
