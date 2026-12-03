"""Seed prompt output and scan hygiene for backup leftovers."""

from __future__ import annotations

from pathlib import Path

from redcon.core.seed import render_seed_prompt
from redcon.scanners.repository import scan_repository


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_scan_skips_orig_files_and_backup_dirs(tmp_path: Path) -> None:
    _write(tmp_path / "engine.py", "def run():\n    return 1\n")
    _write(tmp_path / "engine.py.orig", "def run():\n    return 0\n")
    _write(tmp_path / "backups" / "engine.py", "def run():\n    return 0\n")
    _write(tmp_path / "pkg" / "backup" / "old.py", "x = 1\n")
    paths = [record.path for record in scan_repository(tmp_path)]
    assert "engine.py" in paths
    assert "engine.py.orig" not in paths
    assert "backups/engine.py" not in paths
    assert "pkg/backup/old.py" not in paths


def test_seed_prompt_lists_paths_and_slices_large_files(tmp_path: Path) -> None:
    body = "def filler(i):\n    return i\n" * 200
    body += "def create_escalation(event_id):\n    return event_id\n"
    target = tmp_path / "engine.py"
    target.write_text(body, encoding="utf-8")
    data = {
        "task": "fix create_escalation",
        "repo": str(tmp_path),
        "ranked_files": [
            {"path": "engine.py", "score": 9.5, "line_count": body.count("\n")},
        ],
    }
    seed = render_seed_prompt(data, limit=5)
    assert "engine.py" in seed
    assert "create_escalation" in seed
    assert "not the whole file" in seed
    assert "def filler" not in seed
