# lab

Public experiments repo. Read README.md for its rules; the ones agents break most:

- Never commit an experiment's inputs or raw model answers: they come from private files (`repos.toml`,
  transcripts). `runs/` is git-ignored; commit only `results/*.md` with aggregates.
- An experiment's README states hypothesis, check, stop and cost before its code lands.
- Python scripts carry their dependencies inline (PEP 723) and run with `uv run <script>`.

## Landing

This repo lands directly through the landing service (`ws ship`, `land = true` in workspace `repos.toml`; D-274): no PR, no rebase turn, GitHub is the mirror.

- The check runs only what the diff touches: `experiments/01-agent-views/codeview/` (go vet, test, build), `joules/` (`python3 -m unittest`), `plans/` (`cargo test`). Cold `plans/` is about 17 s, warm about 1 s (the service keeps its `target/`). Anything else, including `x402-webmcp-lab/` (needs ganache and a browser, so it has no check here), runs nothing.
- The only workflow on `main` is `readme` (a push to `main` runs it; green after the first landing, 2026-12-13); `codeview` is PR-only. So the net after a landing is the README check alone: what the tier misses stays missed. A red `readme` closes the breaker.
- A change under `.github/workflows/` stays a PR (a second reader).
- After a landing the mirror push fires `readme` only; Dependabot PRs still go through `dependabot-automerge` on GitHub.
