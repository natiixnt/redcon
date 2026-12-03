"""Recall@k eval for Redcon against an rg-keyword baseline and BM25.

Examples:

    python evals/recall_bench/prepare.py
    python evals/recall_bench/run.py

    # Owner's own Claude Code sessions (nothing is uploaded):
    python evals/recall_bench/run.py \\
        --transcripts ~/.claude/projects \\
        --repo /path/to/the/repo \\
        --truth-tools edit,write
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.recall_bench.baselines import bm25_rank, rg_keyword_rank  # noqa: E402
from evals.recall_bench.metrics import mean, recall_at, whole_file_tokens  # noqa: E402
from evals.recall_bench.transcripts import load_transcripts  # noqa: E402

_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".redcon",
    "backup",
    "backups",
}
_TEXT_EXT = {
    ".py",
    ".pyi",
    ".toml",
    ".md",
    ".rst",
    ".txt",
    ".json",
    ".yml",
    ".yaml",
    ".ini",
    ".cfg",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".rb",
    ".css",
    ".html",
    ".sh",
}


def list_files(root: Path) -> list[str]:
    found: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        parts = set(path.relative_to(root).parts)
        if parts & _SKIP_DIRS:
            continue
        if path.name.endswith((".orig", ".bak", ".swp")) or path.name.endswith("~"):
            continue
        if path.suffix.lower() not in _TEXT_EXT and path.name not in {"Dockerfile", "Makefile"}:
            continue
        found.append(rel)
    found.sort()
    return found


def load_task_file(path: Path, repo_root: Path) -> list[dict]:
    manifest_path = Path(__file__).resolve().parent / "repos.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    )
    tasks: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        repo_field = str(item.get("repo") or "")
        if repo_field in manifest:
            item["repo_path"] = str(repo_root / repo_field)
        else:
            item["repo_path"] = str(Path(repo_field).expanduser())
        tasks.append(item)
    return tasks


def redcon_rank(task: str, root: Path) -> tuple[list[str], int | None]:
    from redcon.engine import RedconEngine

    plan = RedconEngine().plan(task=task, repo=str(root), top_files=40)
    ranked = [str(entry.get("path")) for entry in plan.get("ranked_files", []) if entry.get("path")]
    seed_tokens: int | None = None
    try:
        from redcon.core.seed import render_seed_prompt
    except ImportError:
        render_seed_prompt = None  # type: ignore[assignment]
    if render_seed_prompt is not None:
        seed = render_seed_prompt(plan, limit=5)
        seed_tokens = max(1, math.ceil(len(seed) / 4)) if seed else 0
    return ranked, seed_tokens


def evaluate(tasks: list[dict]) -> dict:
    arms = ("redcon", "rg", "bm25")
    buckets: dict[str, dict[str, list[float]]] = {
        arm: {"recall@5": [], "recall@10": [], "recall@20": [], "tokens@5": []} for arm in arms
    }
    buckets["redcon"]["seed_tokens@5"] = []
    rows: list[dict] = []
    file_cache: dict[str, list[str]] = {}
    for item in tasks:
        root = Path(item["repo_path"]).resolve()
        if not root.is_dir():
            raise SystemExit(f"repo not found: {root} (run evals/recall_bench/prepare.py)")
        key = str(root)
        if key not in file_cache:
            file_cache[key] = list_files(root)
        files = file_cache[key]
        truth = set(item["relevant_files"])
        task = str(item["task"])
        redcon_ranked, seed_tokens = redcon_rank(task, root)
        rankings = {
            "redcon": redcon_ranked,
            "rg": rg_keyword_rank(task, root, files),
            "bm25": bm25_rank(task, root, files),
        }
        row: dict = {"id": item.get("id") or task[:60], "truth": sorted(truth), "arms": {}}
        for arm, ranked in rankings.items():
            scores = {
                "recall@5": round(recall_at(ranked, truth, 5), 4),
                "recall@10": round(recall_at(ranked, truth, 10), 4),
                "recall@20": round(recall_at(ranked, truth, 20), 4),
                "tokens@5": whole_file_tokens(root, ranked[:5]),
                "top5": ranked[:5],
            }
            for metric in ("recall@5", "recall@10", "recall@20"):
                buckets[arm][metric].append(scores[metric])
            buckets[arm]["tokens@5"].append(float(scores["tokens@5"]))
            row["arms"][arm] = scores
        if seed_tokens is not None:
            buckets["redcon"]["seed_tokens@5"].append(float(seed_tokens))
            row["arms"]["redcon"]["seed_tokens@5"] = seed_tokens
        rows.append(row)

    summary: dict[str, dict[str, float]] = {}
    for arm in arms:
        summary[arm] = {
            "recall@5": round(mean(buckets[arm]["recall@5"]), 4),
            "recall@10": round(mean(buckets[arm]["recall@10"]), 4),
            "recall@20": round(mean(buckets[arm]["recall@20"]), 4),
            "tokens@5": round(mean(buckets[arm]["tokens@5"]), 1),
        }
    if buckets["redcon"]["seed_tokens@5"]:
        summary["redcon"]["seed_tokens@5"] = round(mean(buckets["redcon"]["seed_tokens@5"]), 1)
    summary["redcon"]["recall@5_minus_rg"] = round(
        summary["redcon"]["recall@5"] - summary["rg"]["recall@5"], 4
    )
    return {"tasks": len(tasks), "summary": summary, "rows": rows}


def _print_table(report: dict) -> None:
    summary = report["summary"]
    print(f"tasks: {report['tasks']}")
    header = f"{'arm':<10} {'recall@5':>10} {'recall@10':>10} {'recall@20':>10} {'tokens@5':>10}"
    print(header)
    for arm in ("redcon", "rg", "bm25"):
        row = summary[arm]
        print(
            f"{arm:<10} {row['recall@5']:>10.3f} {row['recall@10']:>10.3f} "
            f"{row['recall@20']:>10.3f} {row['tokens@5']:>10.1f}"
        )
    delta = summary["redcon"].get("recall@5_minus_rg")
    print(f"redcon recall@5 - rg recall@5 = {delta:+.3f}")
    if "seed_tokens@5" in summary["redcon"]:
        print(f"redcon seed prompt tokens@5 (mean) = {summary['redcon']['seed_tokens@5']:.1f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recall@k eval for Redcon vs rg/BM25")
    parser.add_argument(
        "--tasks",
        type=Path,
        default=Path(__file__).resolve().parent / "tasks" / "public.jsonl",
        help="JSONL tasks. Each row needs task, relevant_files, and repo.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent / "repos",
        help="Directory that holds checkouts named in repos.json.",
    )
    parser.add_argument(
        "--transcripts",
        type=Path,
        default=None,
        help="Claude Code JSONL file or ~/.claude/projects directory.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Repository the transcript file paths are relative to.",
    )
    parser.add_argument(
        "--truth-tools",
        default="read,edit,write",
        help="Tool calls that count as ground truth (comma-separated).",
    )
    parser.add_argument("--out", type=Path, default=None, help="Write the JSON report here.")
    args = parser.parse_args(argv)

    if args.transcripts is not None:
        tools = {part.strip().lower() for part in args.truth_tools.split(",") if part.strip()}
        tasks = load_transcripts(
            args.transcripts.expanduser(),
            repo=args.repo.expanduser().resolve() if args.repo else None,
            tools=tools,
        )
        if args.repo is not None:
            for item in tasks:
                item["repo_path"] = str(args.repo.expanduser().resolve())
        if not tasks:
            print("no transcript tasks with a prompt and file paths", file=sys.stderr)
            return 2
    else:
        tasks = load_task_file(args.tasks, args.repo_root)

    report = evaluate(tasks)
    _print_table(report)
    if args.out is not None:
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
