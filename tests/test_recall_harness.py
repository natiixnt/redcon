"""Eval harness pieces: recall math, the rg baseline, transcript loading."""

from __future__ import annotations

import json
from pathlib import Path

from evals.recall_bench.baselines import rg_keyword_rank
from evals.recall_bench.metrics import recall_at
from evals.recall_bench.transcripts import load_transcript


def test_recall_at_is_the_fraction_of_truth_in_the_prefix() -> None:
    assert recall_at(["a.py", "b.py", "c.py"], {"b.py", "z.py"}, 2) == 0.5
    assert recall_at(["a.py"], set(), 5) == 0.0


def test_rg_baseline_ranks_a_content_hit_above_noise(tmp_path: Path) -> None:
    (tmp_path / "engine.py").write_text(
        "def create_escalation():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "other.py").write_text("def unrelated():\n    return 0\n", encoding="utf-8")
    ranked = rg_keyword_rank("fix create_escalation", tmp_path, ["engine.py", "other.py"])
    assert ranked[0] == "engine.py"


def test_transcript_uses_first_prompt_and_tool_paths(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    session = tmp_path / "session.jsonl"
    events = [
        {
            "type": "user",
            "message": {"role": "user", "content": "Napraw rotacje logow w engine."},
        },
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Read",
                        "input": {"file_path": str(repo / "src" / "engine.py")},
                    },
                    {
                        "type": "tool_use",
                        "name": "Edit",
                        "input": {"file_path": str(repo / "src" / "engine.py")},
                    },
                    {
                        "type": "tool_use",
                        "name": "Write",
                        "input": {"file_path": str(repo / "src" / "app.py")},
                    },
                ],
            },
        },
    ]
    session.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
    loaded = load_transcript(session, repo=repo, tools={"edit", "write"})
    assert loaded is not None
    assert loaded["task"].startswith("Napraw")
    assert loaded["relevant_files"] == ["src/engine.py", "src/app.py"]
