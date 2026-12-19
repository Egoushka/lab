# Measured claims for lab

This file lists every measured claim in the lab repository, with the command or file that produces it, the last run date, and the output. A machine check can re-run the command to verify the claim.

## plans checker

| Claim | Command | Last run date | Output |
|---|---|---|---|
| Proves bounds on 7 good plans and rejects 5 bad ones | `cd plans && cargo test` | not measured yet | 24 tests pass, exit 0 (from plans/README.md line 59) |
| retry.plan: bound 21 total cost, 5 fetch calls, 1 log call | `cd plans && cargo run -- check examples/retry.plan` | not measured yet | `examples/retry.plan: OK, proven within budget\n  fetch        bound 5    budget 5\n  log          bound 1    budget 1\n  total cost   bound 21   budget 30` (from plans/README.md lines 44-51) |
| exclusive.plan: path-based bounds, total 21 vs 33 elementwise | `cd plans && cargo run -- check examples/exclusive.plan` | not measured yet | `examples/exclusive.plan: OK, proven within budget\n  ... total cost   bound 21   budget 30` (from plans/README.md line 27) |

## agent-views (experiment 01)

| Claim | File | Date | Output |
|---|---|---|---|
| view uses 14% of toml tokens, 98% accuracy on Haiku | experiments/01-agent-views/results/2026-11-07-summary.md | 2026-11-07 | view: 2,028 mean input tokens (14% of toml), 58/60 correct (97%) on toml, 59/60 (98%) on view |
| view gets 7.1x more correct answers per token than toml | experiments/01-agent-views/results/2026-11-07-summary.md | 2026-11-07 | Correct per 1k tokens: toml 0.068, view 0.485 (7.1x) |
| TOON buys nothing over CSV on Claude | experiments/01-agent-views/results/2026-11-07-summary.md | 2026-11-07 | TOON: 10,925 tokens (77% of toml), CSV: 10,729 tokens (75% of toml); accuracy within noise |

## codeview (part of experiment 01)

| Claim | File | Date | Output |
|---|---|---|---|
| View keeps ≤55% tokens on all repos | experiments/01-agent-views/README.md lines 88-95 | 2026-11-11 | chargehand C#: 50.7%, workspace C#: 44.0%, chargehand TS: 30.8%, workspace TS: 42.0%, personal-website TS: 34.6% |
| 100% symbol recall on all repos | experiments/01-agent-views/README.md lines 88-95 | 2026-11-11 | All repos: Found in view 100.00%, Exact files 100.0% |

## backup-verify (experiment 07)

| Claim | File | Date | Output |
|---|---|---|---|
| Good backup passes 2/2 checks | experiments/07-backup-verify/results/2026-11-15.md | 2026-11-15 | Case: good backup, floor 5,000 rows → Exit 0, PASS 2/2 checks, 1.1 s |
| Bad backup (wrong floor) fails 1/2 checks | experiments/07-backup-verify/results/2026-11-15.md | 2026-11-15 | Case: floor 6,000 → Exit 1, FAIL 1/2 checks; row check failed, freshness passed |
| Truncated dump fails during load | experiments/07-backup-verify/results/2026-11-15.md | 2026-11-15 | Case: truncated dump → Exit 1, load step raised (psql exit 3) |

## x402-webmcp-lab

| Claim | File | Date | Output |
|---|---|---|---|
| 25/25 tool calls succeed in each scenario | x402-webmcp-lab/results.json | 2026-11-11 | All 4 scenarios × 25 runs: 100/100 tool calls succeeded |
| 0 failures in 100 timed calls | x402-webmcp-lab/results.json | 2026-11-11 | Failures: 0 of 100 timed calls |
| Tool call to result p50 261.9 ms on 200 ms blocks | x402-webmcp-lab/results.json | 2026-11-11 | Scenario "200 ms blocks": p50 261.9 ms, p95 464.3 ms |
| Tool call to result p50 76.5 ms with instant mining | x402-webmcp-lab/results.json | 2026-11-11 | Scenario "instant mining": p50 76.5 ms, p95 89.5 ms |
| Facilitator settle p50 234.9 ms on 200 ms blocks | x402-webmcp-lab/results.json | 2026-11-11 | Scenario "200 ms blocks": settle p50 234.9 ms |
| Wallet sign p50 2.1 ms | x402-webmcp-lab/results.json | 2026-11-11 | All scenarios: wallet sign p50 ~2.1-2.4 ms |

## joules

| Claim | File | Date | Output |
|---|---|---|---|
| hands (MediaPipe, 60s synthetic frames): 156.9 J median net | joules/results/ | 2026-11-24 | n=5, seconds 61.0, net J median 156.9, spread 50.3% |
| llm (mlx-lm Qwen2.5-0.5B 4-bit, 200 tokens): 22.1 J median net | joules/results/ | 2026-11-24 | n=5, seconds 3.6, net J median 22.1, spread 47.3%, 0.110 J/token |
| stt (whisper.cpp base.en, one clip): 3.0 J median net | joules/results/ | 2026-11-24 | n=5, seconds 0.8, net J median 3.0, spread 277% (1.4 to 9.7 J) |
| noop (sleep 5): -1.0 J median net | joules/results/ | 2026-11-24 | n=3, net J median -1.0, range -3.7 to 11.9 J |

## Not measured yet

The following claims are stated in the repository but have not been reproduced with a command:

- joules: Linux or Intel Mac support (needs macmon, Apple Silicon only)
- joules: per-process energy attribution (measures whole SoC)
- joules: powermetrics cross-check (needs sudo)
- joules: repeatability within 10% for measurements
- x402-webmcp-lab: real chain deployment (currently local ganache only)
- x402-webmcp-lab: real funds transfer (currently test tokens only)

To reproduce these, run the respective commands or setups and update this file with the results.
