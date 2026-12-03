"""The customer-facing benchmark report must link to the canonical repository."""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

from redcon.cli import cmd_benchmark_report


def test_benchmark_report_footer_uses_canonical_repo_url(tmp_path: Path) -> None:
    artifact = tmp_path / "run.json"
    artifact.write_text(
        json.dumps(
            {
                "task": "add caching",
                "repo": str(tmp_path),
                "metadata": {
                    "baseline_full_context_tokens": 100,
                    "estimated_input_tokens": 20,
                    "estimated_saved_tokens": 80,
                },
            }
        ),
        encoding="utf-8",
    )
    prefix = tmp_path / "report"
    rc = cmd_benchmark_report(
        Namespace(
            runs=[str(artifact)],
            model="gpt-4o",
            title="Redcon Benchmark Report",
            out_prefix=str(prefix),
            format="human",
            json=False,
        )
    )
    assert rc == 0
    text = Path(f"{prefix}.md").read_text(encoding="utf-8")
    assert "https://github.com/natiixnt/redcon" in text
    assert "natiixnt/Redcon" not in text
    assert "github.com/redcon/" not in text
