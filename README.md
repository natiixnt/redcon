<div align="center">

# Redcon

**Stop sending your coding agent the whole repository.**

Redcon ranks the files a task needs, compresses them, and packs the result under a token budget. Local and deterministic: no embeddings, and no model call in the loop.

```bash
pip install "redcon[mcp]" && redcon init
```

[Quick start](#quick-start) · [Numbers](#measured-on-this-repository) · [MCP setup](#mcp-client-setup) · [Docs](docs/)

[![PyPI](https://img.shields.io/pypi/v/redcon)](https://pypi.org/project/redcon/)
[![Tests](https://github.com/natiixnt/redcon/actions/workflows/test.yml/badge.svg)](https://github.com/natiixnt/redcon/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![VS Code Extension](https://img.shields.io/badge/VS%20Code-Marketplace-blue)](https://marketplace.visualstudio.com/items?itemName=redcon.redcon)
[![License: FSL-1.1-MIT](https://img.shields.io/badge/license-FSL--1.1--MIT-blue.svg)](LICENSE)

</div>

<p align="center">
  <img src="vscode-redcon/media/dashboard-dark.png" alt="Redcon VS Code analytics: budget used, tokens saved this run, and per-file compression" width="720">
</p>

> **TODO (launch):** record a terminal GIF of `redcon plan` then `redcon pack` on this repository and save it as `docs/assets/demo.gif`. Shot list: [`docs/assets/SHOTLIST.md`](docs/assets/SHOTLIST.md), items 1 and 2. The image above is the VS Code extension analytics view.

## Measured on this repository

| Result | Figure |
| --- | --- |
| Token reduction | **83%** fewer input tokens is the published floor: an earlier, smaller checkout of this repo, 512k tokens scanned and 88k packed. A later five-task run measured **93.6-94.9%**. [Method](docs/methodology.md). |
| Which files | **43.8%** of the files a real commit touched, inside a 24,000-token budget, across 33 commits. Keyword matching reached 29.8%. Aider's repo map reached 15.3%. [context-eval](context-eval/README.md). |
| Command output | A 8,078-token `git diff` fixture compresses **97.3%** at the compact level. [All 20 compressors](docs/benchmarks/cmd/). |

These runs are on this repository, which includes large generated fixtures. Smaller repositories save less. `redcon pack` prints a receipt for the tree you point it at.

## MCP client setup

`redcon init` writes these files. `redcon` must be on the agent's `PATH` (`pip install "redcon[mcp]"`).

Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`), and Windsurf (`~/.codeium/windsurf/mcp_config.json`) share one shape. Gemini, Junie, and Cline use the same `mcpServers` object in their own config files.

```json
{
  "mcpServers": {
    "redcon": {
      "command": "redcon",
      "args": ["mcp", "serve"]
    }
  }
}
```

VS Code (`.vscode/mcp.json`):

```json
{
  "servers": {
    "redcon": {
      "type": "stdio",
      "command": "redcon",
      "args": ["mcp", "serve"]
    }
  }
}
```

Codex CLI (`~/.codex/config.toml`):

```toml
[mcp_servers.redcon]
command = "redcon"
args = ["mcp", "serve"]
```

Zed uses a `context_servers.redcon` entry with `"env": {}` in `~/.config/zed/settings.json`. Paths and the full tool list: [MCP and hooks](docs/mcp-and-hooks.md).

---

## The Problem

AI coding agents burn tokens on irrelevant context. You either:
- Dump the whole repo and pay for a huge input on every request, or
- Let the agent grep blindly and waste tool calls figuring out where to look

Redcon ranks files by task relevance, compresses them with language-aware strategies (full, snippet, symbol extraction, summary), and packs the result under your token budget. Deterministic, local-first, no embeddings. One MCP server covers Claude Code, Cursor, Windsurf, Cline, and Zed; a plain CLI covers CI. The reduction figures above are measured on this repository ([methodology](docs/methodology.md)).

## Punch above your plan

On a flat subscription - Claude Pro/Max, Cursor, GitHub Copilot - the token bill isn't what stings, the **usage limit** is. Redcon cuts the tokens each task needs, so the same plan covers far more work before you hit the weekly wall. Same subscription, more runway.

It stretches the budget you already pay for, and reports exactly how much it saved.

## Install

### Option 1: VS Code Extension (easiest)

1. Install [Redcon - Context Budget](https://marketplace.visualstudio.com/items?itemName=redcon.redcon) from the marketplace
2. Open the Redcon sidebar, click **Install & Set Up**
3. Reload window. Done.

The extension installs the CLI via pip, registers the MCP server for Claude Code, Cursor, and Windsurf, and gives you a sidebar with budget analytics, file rankings, and compression dashboards.

### Option 2: CLI + MCP Server

```bash
pip install "redcon[mcp]"
redcon init                      # creates redcon.toml + registers MCP
```

The `init` command auto-configures MCP for Claude Code, Cursor and Windsurf, plus VS Code, Codex CLI, Gemini CLI, Junie CLI, Cline and Zed when they are detected, so your AI agent can call `redcon_rank`, `redcon_search`, `redcon_compress`, and `redcon_budget` as native tools. It also writes a short `AGENTS.md` section that tells agents to prefer these tools for context selection.

### Option 3: CLI only

```bash
pip install redcon
redcon init --no-mcp
```


## Quick Start

```bash
# Rank files relevant to a task
redcon plan "add rate limiting to auth API" --repo .

# Pre-seed a worker prompt with the selected paths and symbol signatures
redcon plan "add rate limiting to auth API" --repo . --format seed

# Pack context under a token budget
redcon pack "refactor payment flow" --repo . --max-tokens 30000

# Compare compression strategies
redcon benchmark "add caching" --repo .

# Task-independent map of the repo (no task, capped at 2k tokens)
redcon brief --repo .

# Audit a PR for context growth
redcon pr-audit --repo . --base origin/main --head HEAD
```

Output goes to `run.json` (machine-readable) and `run.md` (human-readable). Use them in CI, or feed the compressed context directly into your agent.

For a full end-to-end walkthrough on a realistic service repo (plan, pack, validate, with deterministic output), see [examples/service-repo](examples/service-repo/README.md).

## How It Works

```
task: "add rate limiting to auth"
       |
       v
  [1] scan    - incremental scan of repo files (cached)
       |
       v
  [2] rank    - score each file: keyword match, imports, file role, git history
       |
       v
  [3] compress - per-file strategy: full / snippet / symbol extraction / summary
       |
       v
  [4] pack    - fit top-N compressed files under token budget, drop the rest
       |
       v
  run.json + run.md + compressed_context ready for your agent
```

Every step is deterministic. Same input, same output. No embeddings, no random chunking.

## Benchmark: context-eval

Selection quality is measured, not claimed. [`context-eval/`](context-eval/)
is an open benchmark for context-selection tools: tasks come from real git
commits, ground truth is the files each commit actually modified, and every
tool packs the same token budget. Current results (33 tasks, 24k budget):

| Tool | Mean coverage | Tokens / coverage point |
|------|--------------:|------------------------:|
| `redcon` | **43.8%** | **306.8** |
| `keyword-topk` (baseline) | 29.8% | 538.9 |
| `aider-repomap` (real aider) | 15.3% | 533.3 |
| `pagerank` (baseline) | 11.4% | 720.0 |

Rerun it on any repo: `python context-eval/run.py --repo /path/to/repo`.
Methodology, limitations, and how to add your own tool:
[context-eval/README.md](context-eval/README.md).

## Benchmark: recall@k

File ranking is scored separately from token-budget coverage. [`evals/recall_bench/`](evals/recall_bench/run.py) measures recall@5/10/20 and the tokens in the top 5 whole files. Ground truth is the file that implements the behavior. Tasks are natural language, including Polish, over two public repositories pinned in [`evals/recall_bench/repos.json`](evals/recall_bench/repos.json): click 8.1.8 (`934813e4`) and itsdangerous 2.2.0 (`096c8d42`). The rg arm is plain ASCII keywords (path hits x5, content hits capped at 5). BM25 is the same tokenizer with no stemming and no Polish lexicon.

24 tasks, measured on this change against the parent ranker:

| Arm | recall@5 | recall@10 | recall@20 | whole-file tokens@5 |
|-----|--------:|----------:|----------:|--------------------:|
| redcon before | 0.563 | 0.854 | 0.979 | 31821 |
| redcon after | **0.875** | **0.979** | **1.000** | 34771 |
| rg keyword | 0.458 | 0.667 | 0.708 | 29414 |
| BM25 | 0.563 | 0.604 | 0.688 | 13497 |

recall@5 moved from 0.563 to 0.875. The gap over rg is +0.417 (was +0.104). Whole-file tokens went up because the new ranking selects the real modules, and several of those modules are large. `redcon plan --format seed` does not paste those files whole: the mean seed prompt for the top 5 is 411 tokens, with symbol signatures instead of the body when a file is over 250 lines. Per-task rows from this run are in [`evals/recall_bench/results/public.json`](evals/recall_bench/results/public.json).

```bash
python evals/recall_bench/prepare.py
python evals/recall_bench/run.py

# Local only. First user prompt is the task, Read/Edit/Write file_path is truth.
python evals/recall_bench/run.py \
  --transcripts ~/.claude/projects \
  --repo /path/to/repo \
  --truth-tools edit,write
```

## MCP Integration (Pull Model)

mcp-name: io.github.natiixnt/redcon

Instead of pushing a 30k-token blob to your agent, Redcon exposes 9 MCP tools the agent calls on demand:

| Tool | What it does |
|------|--------------|
| `redcon_rank` | Top-K files with scores and reasons - call this first |
| `redcon_overview` | Lightweight repo map grouped by directory |
| `redcon_repo_map` | Top ranked files plus their code signatures, fitted under a token budget |
| `redcon_compress` | Compressed single-file view for cheap inspection |
| `redcon_search` | Regex search scoped to ranked files or full repo |
| `redcon_structural_search` | ast-grep structural search - patterns match the AST, not text |
| `redcon_budget` | Plan fitting files within a token budget |
| `redcon_run` | Run a shell command and return its output compressed. Off unless `REDCON_MCP_ENABLE_RUN=1` |
| `redcon_quality_check` | Run a command and verify the compressed output against the quality harness. Same off-by-default gate as `redcon_run` |

Typical agent flow uses ~5k tokens for exploration instead of 30k for a blob. The agent itself decides what to read in full.

Config gets written automatically to:
- `.mcp.json` (Claude Code)
- `.cursor/mcp.json` (Cursor)
- `~/.codeium/windsurf/mcp_config.json` (Windsurf)

## Command Output Compression

Source files are only half the bloat. The other half is command output: `git diff`, `pytest`, `cargo test`, `grep`, `ls -R`. Redcon's `redcon_run` MCP tool (and `redcon run` CLI) wraps the call, parses the output, and returns a budget-aware compressed view that preserves every fact the agent actually needs.

Headline reductions on the large fixture of each schema in [`docs/benchmarks/cmd/`](docs/benchmarks/cmd/) (generated 2026-04-27). Compact is the level agents use. Fixtures under about 80 raw tokens are omitted: the format header can make those outputs larger, and each schema page records that.

| Compressor | Fixture | Raw tokens | Compact | Ultra |
|------------|---------|-----------:|--------:|------:|
| `git diff` | `git_diff_huge` | 8,078 | **97.3%** | 99.5% |
| `pytest` | `pytest_massive` | 2,555 | **83.8%** | 99.2% |
| `grep`/`rg` | `grep_massive` | 7,015 | **79.7%** | 99.9% |
| `find` | `find_massive` | 3,398 | **81.3%** | 99.8% |
| `ls -R` | `ls_huge` | 1,543 | **33.5%** | 99.0% |
| `py-spy collapsed` | `profiler_typical` | 2,366 | **89.2%** | 99.0% |
| `json-line log` | `json_log_typical` | 6,014 | **91.2%** | 99.6% |
| `coverage report` | `coverage_typical` | 738 | **73.2%** | 95.8% |
| `psql EXPLAIN ANALYZE` | `sql_explain_postgres` | 421 | **70.3%** | 93.6% |

Quality is enforced separately. Every compressor declares `must_preserve_patterns` (file paths in a diff, failing test names in pytest, branch name in `git status`, slowest node operator in EXPLAIN); the M8 quality harness rejects any compressor whose compact output drops a fact present in the raw input. Run it as a CI step:

```bash
redcon cmd-quality   # exits non-zero if any compressor regressed
redcon cmd-bench     # markdown table; --json for CI baselines
redcon run "git diff" --quality-floor compact --max-output-tokens 4000
```

**Twenty compressors** ship today: `git_diff`, `git_status`, `git_log`, `pytest`, `cargo_test`, `npm_test` (vitest+jest), `go_test`, `grep`, `ls`, `tree`, `find`, `lint` (ruff+mypy), `docker`, `pkg_install` (pip+npm+yarn), `kubectl_get`/`kubectl_events`, `profiler` (py-spy+perf), `json_log`, `coverage`, `sql_explain` (Postgres+MySQL TREE), `bundle_stats` (webpack + esbuild metafiles). Full per-schema benchmarks: [`docs/benchmarks/cmd/`](docs/benchmarks/cmd/).

### Cross-call dimension

Beyond per-call compression, these layers compose across an agent session:

- **Path aliases** (V41): repeated paths like `redcon/cmd/pipeline.py` collapse to `f001` on later mentions. Lazy first-use, never net-negative. In the five recorded sessions, 43% of distinct paths appear at least twice.
- **Content reference ledger** (V43): paragraph-shaped blocks above 6 cl100k tokens get session-stable `{ref:001}` aliases on second-and-later occurrences. Those sessions show 26.7% average overlap of 3-line shingles across calls.
- **Symbol aliases** (V49): CamelCase types / multi-word snake_case identifiers (>=8 chars) collapse to `c001` aliases the same way paths do. In those sessions, 81% of distinct symbols occur at least twice.
- **Snapshot delta vs prior call** (V47): when the same argv runs twice, ship only the delta. Schema-aware renderers cover `pytest` (set-diff over failure names), `git_diff` (file-set with per-file +/- counts), and `coverage` (per-file percentage-point moves), alongside a generic line-diff. The renderer sends `min(cost_delta, cost_abs)`, so a delta goes out only when it is smaller.
- **Invariant cert** (V93): every COMPACT/VERBOSE output stamps `mp_sha=<16hex>` over the sorted multiset of `(pattern, capture)` extracted from raw. Auditors recompute the cert against the compressed text to detect spurious additions or capture thinning - upgrades the existing must-preserve boolean to set-equality.

Five simulated sessions from `benchmarks/measure_sessions.py` are written up in [`benchmarks/session_measurements.md`](benchmarks/session_measurements.md): 17,938 raw tokens compressed to 7,781. The V85 adversarial fuzzer ratchets all 20 schemas as a CI gate (`REDCON_V85_ENFORCE=1` in [`.github/workflows/test.yml`](.github/workflows/test.yml)).

## VS Code Extension

Once installed you get:

- **Sidebar chat**: type a task, send, watch the pack run live
- **Dashboard**: donut/pie/bar charts for budget, strategies, token impact per file
- **Status bar**: current budget usage with risk indicator
- **CodeLens**: compression strategy and token count shown above each file
- **File decorations**: relevance score badges on files in the explorer
- **History**: browse past runs, diff them, export to clipboard

Branding: red->navy gradient with triple chevron mark, glass-style UI.

## Workspaces (Multi-Repo)

One task can span multiple repos. Place the workspace TOML in a folder that
contains all the repos (a monorepo root or a common parent directory) - repo
paths must resolve inside that folder, so a workspace file cannot reach above
itself:

```toml
name = "backend-services"

[scan]
include_globs = ["**/*.py", "**/*.ts"]

[budget]
max_tokens = 28000
top_files = 24

[[repos]]
label = "auth-service"
path = "auth-service"

[[repos]]
label = "billing-service"
path = "billing-service"
ignore_globs = ["tests/fixtures/**"]
```

Artifacts include `workspace`, `scanned_repos`, `selected_repos`, and repo-qualified paths like `auth-service:src/auth.py`.

See [docs/workspace.md](docs/workspace.md).

## Python API

```python
from redcon import RedconEngine

engine = RedconEngine()

# Rank files
plan = engine.plan(task="add user auth", repo=".", top_files=15)

# Pack context
result = engine.pack(
    task="add user auth",
    repo=".",
    max_tokens=30000,
    top_files=25,
)
print(f"Used {result['budget']['estimated_input_tokens']} of {result['max_tokens']} tokens")
print(f"Risk: {result['budget']['quality_risk_estimate']}")

for file in result["compressed_context"]:
    print(f"{file['path']}: {file['strategy']} ({file['compressed_tokens']} tokens)")
```

Full reference: [docs/python-api.md](docs/python-api.md).

## Features

- **Deterministic scoring**: keyword match, import graph, file role (test/docs/prod), git history
- **Language-aware compression**: Python, TypeScript, JavaScript, Go, Rust, Java, and more
- **Command output compression**: 20 compressors covering git, test runners, grep/rg, listings, lint, docker, pkg-install, kubectl, profilers, JSON logs, coverage, SQL EXPLAIN, and bundle stats. On the large fixtures, compact reduction runs from 33.5% (`ls`) to 97.3% (`git diff`)
- **Incremental scanning**: cached file metadata with git-aware change detection
- **Multi-repo workspaces**: single task, multiple repos, shared config
- **Budget policies**: enforce max tokens, quality risk levels, file counts in CI
- **Quality harness**: must-preserve regex assertions per compressor, deterministic, robust to truncated/binary input
- **Streaming runner**: chunked Popen reader with bounded memory and early SIGTERM/SIGKILL when output cap is hit
- **Run history**: SQLite-backed artifact store for both file packs and command runs, diff/heatmap/drift analysis
- **Cost analysis**: estimate token costs across GPT-4o, Claude, and other models
- **PR auditing**: detect context growth in pull requests
- **Plugin system**: custom scorers, compressors, token estimators, summarizers
- **Cache backends**: in-memory, local file, Redis
- **Doctor command**: diagnose environment, Python version, disk space, git availability

## Documentation

- [Getting Started](docs/getting-started.md) - first pack in 60 seconds
- [CLI Reference](docs/cli.md) - all commands and flags
- [MCP and Hooks](docs/mcp-and-hooks.md) - agent integration, tool list, deterministic context injection
- [Configuration](docs/configuration.md) - redcon.toml fields
- [Workspaces](docs/workspace.md) - multi-repo setup
- [Python API](docs/python-api.md) - programmatic usage
- [Agent Integration](docs/agent-integration.md) - middleware layer
- [Plugins](docs/plugins.md) - custom extensions
- [Architecture](docs/architecture.md) - how it all fits together
- [Migration Notes](docs/migration.md) - upgrading between versions

## License

Everything in this repository is licensed under the
[Functional Source License, FSL-1.1-MIT](LICENSE): use it freely for any
purpose except building a competing commercial product or service. Each
release automatically becomes MIT-licensed two years after it ships.

The hosted Redcon Cloud control plane (orgs, quotas, usage metering,
billing, team dashboards) is separate commercial software maintained in
a private repository.

Commercial licensing: natjiks@gmail.com
