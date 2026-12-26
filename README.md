<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/readme/banner-dark.svg">
  <img alt="lab: A public playground of small experiments, each with a question, a check, a stop rule and a cost, and an honest result when it ends." src=".github/readme/banner-light.svg" width="100%">
</picture>

<p>
  <a href="https://github.com/Egoushka/lab/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Egoushka/lab/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-5f5a51"></a>
</p>

A public playground of small experiments, each with a question, a check, a stop rule and a cost, and an honest result when it ends.

<!-- readme:status:start -->
**Research**. Question, check, stop rule and cost; results are recorded as they land.
<!-- readme:status:end -->

## Why

Running experiments with agents, code and data produces partial results, unclear costs and no reliable way to declare success or failure. Without a stop rule, experiments run forever or until the budget is gone. Without a check, you do not know if the result is real. lab gives each experiment a clear contract: here is what we are testing, here is how we know it works, here is when we stop, and here is what it costs.

## Who uses it

| Person | Job | Command |
|---|---|---|
| Researcher | Run a token-efficiency experiment on structured data | `uv run experiments/01-agent-views/bench.py run --data ~/data/repos.toml --model haiku` |
| Developer | Verify a backup restore fails on bad data | `experiments/07-backup-verify/run.sh` |
| Engineer | Check a plan stays within budget before it runs | `(cd plans && cargo run -- check examples/retry.plan)` |
| Operator | Measure energy cost of a command on Apple Silicon | `(cd joules && python3 joules.py run --pair-idle 6 --label sleep -- sleep 5)` |

## Quickstart

Clone and run an experiment's README command. No release, no install beyond what each experiment needs.

```sh
 git clone https://github.com/Egoushka/lab.git && cd lab
 python3 joules/joules.py --help
 (cd plans && cargo run -- check examples/retry.plan)
```

Output of `cargo run -- check examples/retry.plan` (from plans/README.md lines 44-51):

```
examples/retry.plan: OK, proven within budget
  fetch        bound 5    budget 5
  log          bound 1    budget 1
  total cost   bound 21   budget 30
```

## What it does

- Each experiment is a folder with a README that states its question, its check, its stop rule and its cost.
- Results end in one of three states: **kept**, **killed**, or **open**; every number names its source.
- Shared code moves to `kernel/` only after two experiments use it.
- Folded projects (`plans/`, `joules/`, `x402-webmcp-lab/`) and standalone experiments live side by side.

## Experiments

| # | Experiment | Question it tests |
|---|---|---|
| 01 | [agent-views](experiments/01-agent-views/) | Does a cut-down view of a structured file beat a token-cheap syntax (CSV, TOON) on correct answers per token? |
| 02 | [picked-fields](experiments/02-picked-fields/) | When the agent chooses the fields itself, does the view still beat the whole file once both calls are counted? |
| 03 | [vague-questions](experiments/03-vague-questions/) | Can the agent still pick the fields it needs when the question does not name them? |
| 04 | [value-hints](experiments/04-value-hints/) | Does showing the pick the values of few-valued columns stop it missing the column an everyday word stands for? |
| 05 | [skillgate](experiments/05-skillgate/) | Does `skillgate audit` say anything useful about a folder of agent skills? |
| 06 | [agent-readiness](experiments/06-agent-readiness/) | On the same live site, does `@canonry/agent-readiness` find things levelset does not? |
| 07 | [backup-verify](experiments/07-backup-verify/) | Does `backup-verify` turn "we have a backup" into a restore that fails loudly when the backup is bad? |
| 08 | [lint4sg](experiments/08-lint4sg/) | What does lint4sg say about a source generator that works, and how many findings are worth acting on? |
| 09 | [quotamax](experiments/09-quotamax/) | Does `quotamax trend` agree with the numbers subgate keeps? |
| 10 | [wire](experiments/10-wire/) | What is the cheapest text form for messages between agents that Claude still reads without losing answers? |
| 11 | [latent-mas](experiments/11-latent-mas/) | Does handing a KV cache between open-weight agents keep answers as good as handing over text, for at least half the tokens? |

## Measured claims

| Claim | Command or file | Date | Reproduced |
|---|---|---|---|
| plans checker proves bounds on 7 good plans and rejects 5 bad ones | `cargo test` in plans/ | not measured yet (run `cd plans && cargo test`) | no |
| plans checker: retry.plan bound 21 cost, 5 fetch calls | `cargo run -- check examples/retry.plan` | not measured yet (run `cd plans && cargo run -- check examples/retry.plan`) | no |
| agent-views: view uses 14% of toml tokens, 98% accuracy on Haiku | experiments/01-agent-views/results/2026-11-07-summary.md | 2026-11-07 | yes |
| backup-verify: good backup passes, bad backups fail loudly | experiments/07-backup-verify/results/2026-11-15.md | 2026-11-15 | yes |
| x402-webmcp-lab: 25/25 tool calls succeed, 0 failures in 100 timed calls | x402-webmcp-lab/results.json, `npm test` | 2026-11-11 | yes |
| x402-webmcp-lab: tool call to result p50 261.9 ms on 200 ms blocks | x402-webmcp-lab/results.json | 2026-11-11 | yes |
| codeview: view keeps ≤55% tokens, 100% symbol recall on 5 repos | experiments/01-agent-views/README.md lines 88-95 | 2026-11-11 | yes |

Not measured yet: Linux or Intel Mac support for joules (needs macmon, Apple Silicon only); per-process energy attribution; powermetrics cross-check; repeatability within 10% for joules measurements.

## What it does not do

- Does not run experiments automatically; each folder's README has its own run command.
- Does not store private inputs or raw model answers; experiments read private data from paths at run time and commit only aggregate results.
- Does not deploy or release; this is a playground, not a product.
- joules: does not work on Linux or Intel Macs (macmon limitation).
- joules: does not attribute energy per process (measures whole SoC).
- plans: does not call real tools; only checks and runs with fake tools.
- x402-webmcp-lab: does not use real funds or public chains (local ganache only).

## How it works

Each experiment is a folder with a README that states: the question, the check (how we know it works), the stop rule (when we end it), and the cost. The experiment runs, produces results, and finishes in one of three states. Shared code lives in `kernel/` only after two experiments use it. Until then, each experiment owns its code.

Three folded repositories live under [plans](plans/), [joules](joules/) and [x402-webmcp-lab](x402-webmcp-lab/): they are complete projects moved into lab for convenience, with their history preserved in their original repos.

## Status

Experiments are added and updated regularly. The latest change: 2026-12-19.

## Help and feedback

- **Docs**: Each experiment's README documents its setup, run commands, and results. plans/ has [plan-language.md](plans/docs/plan-language.md) and [ADR 0001](plans/docs/adr/0001-checked-plans.md).
- **Measured claims**: See [docs/claims.md](docs/claims.md) for the full list with commands, dates, and outputs.
- **Something is wrong or a number does not reproduce**: [open an issue](https://github.com/Egoushka/lab/issues/new/choose) and name the experiment folder.
- **A security problem**: use the repository's security policy (Security tab), not a public issue.

## Licence

MIT, see [LICENSE](LICENSE). The folded projects keep their own `LICENSE` in their folders.
