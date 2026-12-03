"""Ranking behavior the keyword baseline used to win: Polish prose, exact
identifiers buried in a long file, and hub files that only import the hit.
"""

from __future__ import annotations

from pathlib import Path

from redcon.core.text import stem_token, task_keywords
from redcon.scanners.repository import scan_repository
from redcon.scorers.relevance import score_files


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_polish_stopwords_do_not_become_keywords() -> None:
    keywords = task_keywords("bez rotacji logow w hubie, nie ruszaj testow")
    assert "bez" not in keywords
    assert "nie" not in keywords
    assert "rotacji" in keywords
    assert "logow" in keywords


def test_polish_inflection_stems_match() -> None:
    assert stem_token("zamknięte") == stem_token("zamknięty")
    from redcon.scorers.lexical import lexicon_expansions

    assert "rotation" in lexicon_expansions("rotacji")


def test_exact_identifier_beats_a_hub_and_a_common_word(tmp_path: Path) -> None:
    filler = "def helper(i):\n    return i\n" * 80
    _write(
        tmp_path / "app.py",
        "from engine import create_escalation\nfrom other import create\n\n"
        "def main():\n    return create_escalation()\n",
    )
    _write(
        tmp_path / "engine.py",
        filler + "\ndef create_escalation(event_id: str) -> None:\n    return event_id\n",
    )
    _write(
        tmp_path / "other.py",
        "def create():\n    return 'create'\n" * 30,
    )
    ranked = score_files(
        "fix create_escalation so the event id is recorded",
        scan_repository(tmp_path),
    )
    assert ranked[0].file.path == "engine.py"
    assert any("exact identifier" in reason for reason in ranked[0].reasons)


def test_polish_task_ranks_the_rotation_module(tmp_path: Path) -> None:
    _write(
        tmp_path / "app.py",
        "from rotation import rotate_logs\n\ndef main():\n    rotate_logs()\n",
    )
    _write(
        tmp_path / "rotation.py",
        "def rotate_logs(path: str) -> None:\n    '''Rotate log files.'''\n    return path\n",
    )
    _write(tmp_path / "done.py", "def finish():\n    return 1\n")
    ranked = score_files(
        "bez rotacji logow w hubie, nie zmieniaj testow",
        scan_repository(tmp_path),
    )
    assert ranked[0].file.path == "rotation.py"


def test_hub_import_does_not_outrank_the_metrics_module(tmp_path: Path) -> None:
    imports = "\n".join(f"import extra_{i}" for i in range(12))
    _write(tmp_path / "app.py", imports + "\n\ndef main():\n    return 0\n")
    for i in range(12):
        _write(tmp_path / f"extra_{i}.py", f"VALUE_{i} = {i}\n")
    filler = "def unused(i):\n    return i\n" * 40
    _write(
        tmp_path / "metrics.py",
        filler + "\ndef prometheus_metrics() -> dict:\n    return {'up': 1}\n",
    )
    ranked = score_files("expose prometheus_metrics", scan_repository(tmp_path))
    top = [item.file.path for item in ranked[:5]]
    assert "metrics.py" in top
    assert top[0] == "metrics.py"


def test_cochange_boosts_a_partner_of_a_lexical_hit(tmp_path: Path) -> None:
    _write(tmp_path / "parser.py", "def split_arg_string(text):\n    return text.split()\n")
    _write(tmp_path / "notes.py", "def unrelated():\n    return 0\n")
    records = scan_repository(tmp_path)
    cochange = {"parser.py": {"notes.py": 3}, "notes.py": {"parser.py": 3}}
    ranked = {
        item.file.path: item
        for item in score_files("split_arg_string quotes", records, cochange=cochange)
    }
    assert "cochange" in ranked["notes.py"].score_breakdown
    assert any("changes alongside" in reason for reason in ranked["notes.py"].reasons)
