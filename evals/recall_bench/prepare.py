"""Clone the pinned public repos used by the in-repo recall benchmark.

Checkouts land in ``evals/recall_bench/repos/<name>`` and are gitignored.
Re-running resets each checkout to the recorded commit.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPOS = ROOT / "repos"


def main() -> None:
    manifest = json.loads((ROOT / "repos.json").read_text(encoding="utf-8"))
    REPOS.mkdir(parents=True, exist_ok=True)
    for name, spec in manifest.items():
        dest = REPOS / name
        if not (dest / ".git").exists():
            subprocess.run(
                ["git", "clone", "--filter=blob:none", spec["url"], str(dest)],
                check=True,
            )
        subprocess.run(
            ["git", "-C", str(dest), "fetch", "--depth=1", "origin", spec["sha"]], check=True
        )
        subprocess.run(["git", "-C", str(dest), "checkout", "--detach", spec["sha"]], check=True)
        head = subprocess.run(
            ["git", "-C", str(dest), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        print(f"{name} {head} ({spec['ref']})")


if __name__ == "__main__":
    main()
