# Social Copy

## Repository Description

Suggested GitHub About description (the current one says "Open source"; the license is FSL-1.1-MIT):

Deterministic context budgeting for coding agents. Ranks, compresses, and packs a repository under a token budget. CLI, MCP server, VS Code extension, and the context-eval benchmark. Source-available (FSL-1.1-MIT).

Suggested homepage: https://pypi.org/project/redcon/

## Tagline
Stop sending your coding agent the whole repository.

## Tweet
Redcon packs the repository context a coding agent actually needs. Local, deterministic, no embeddings. `pip install "redcon[mcp]" && redcon init` registers it for Claude Code, Cursor, and Windsurf. On this repo the published token-reduction floor is 83% (later runs 93.6–94.9%); context-eval file coverage is 43.8% vs 29.8% for keywords. Source-available, FSL-1.1-MIT.

## Hacker News Description
Redcon ranks, compresses, and packs repository context under a token budget so a coding agent does not start from the whole tree. It is local and deterministic (no embeddings, no model call in the loop) and ships as a CLI, an MCP server (Claude Code, Cursor, Windsurf, and others), a VS Code extension, and a Python API. On this repository the published reduction floor is 83% fewer input tokens (an earlier, smaller checkout); a later five-task run measured 93.6–94.9%. context-eval, 33 real commits at a 24k budget, puts file coverage at 43.8% versus 29.8% for keyword matching and 15.3% for aider's repo map. `pip install "redcon[mcp]" && redcon init`. License: FSL-1.1-MIT (converts to MIT two years after each release). Telemetry is optional and off by default.
