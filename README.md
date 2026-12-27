<picture>
  <source media="(max-width: 600px)" srcset=".github/readme/welcome-phone.svg">
  <img alt="A greenhouse of ideas in pots. A grown one: 98 percent right after reading 14 percent of the file. A growing one says it is not measured yet. A new one starts with one question and a rule for giving up. Some grow, some get pulled out." src=".github/readme/welcome.svg" width="100%">
</picture>

<p>
  <a href="https://github.com/Egoushka/lab/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Egoushka/lab/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-5f5a51"></a>
</p>

A public notebook of small experiments with AI agents and code. Each one starts with a question, a check, a cost and the rule that ends it.

## Take an answer, or take the method

- **Spend fewer tokens on data you give an agent.** Showing a model only the fields a question needs used 14% of the tokens and lost no answers ([experiment 1](experiments/01-agent-views/results/2026-11-07-summary.md)). The [script](experiments/01-agent-views/bench.py) that measured it takes your own file.
- **Skip what did not work.** A dense text format for messages between agents looked cheap and lost more than 5 points of accuracy on both models ([experiment 10](experiments/10-wire/)). Vague questions broke field picking ([experiment 3](experiments/03-vague-questions/results/2026-11-07-summary.md)). Both are written up with the same care as the wins.
- **Know the most an agent plan can cost before it runs.** [plans](plans/) reads a plan, works out the highest number of calls and the highest cost, and refuses it if that is over budget.
- **Find out if your backup restores.** [Experiment 7](experiments/07-backup-verify/) loads a good backup and two bad ones into a scratch database. The [script](experiments/07-backup-verify/run.sh) makes its own test data.
- **Measure the energy of one command.** [joules](joules/) reads the power use of a Mac with Apple silicon, through [macmon](https://github.com/vladkens/macmon), around any command you give it.

## Stop a plan before it costs anything

An agent that calls paid tools in a loop is usually stopped after the money is gone. A `.plan` file names each tool, its cost and the budget:

```
tool search cost 2;
tool fetch cost 5;
tool summarize cost 3;

budget { total 40; search 3; fetch 2; summarize 1; }
```

The checker proves the limit from the text of the plan. Try a good one and two bad ones:

```sh
cd plans
cargo run --quiet -- check examples/research.plan
cargo run --quiet -- check examples/bad/a_no_fuel.plan
cargo run --quiet -- check examples/bad/d_total_cost.plan
```

```
examples/research.plan: OK, proven within budget
  fetch        bound 2    budget 2
  search       bound 3    budget 3
  summarize    bound 1    budget 1
  total cost   bound 19   budget 40
examples/bad/a_no_fuel.plan: REJECTED at line 6: `while` without `fuel`: the loop cannot be bounded
examples/bad/d_total_cost.plan: REJECTED at line 8: budget exceeded: total cost may reach 120, budget allows 100
```

A rejected plan exits with code 1, so a script or a CI job can refuse it.

## Every experiment so far

| # | Question | What came out |
|---|---|---|
| [1](experiments/01-agent-views/) | Does a cut-down view of a file beat the whole file on right answers per token? | **Yes.** 14% of the tokens, answers as good or better |
| [2](experiments/02-picked-fields/) | Does that still hold when the agent picks the fields itself? | **Open.** 24% of the tokens, but 58 right of 60 against 60; the check allows a gap of one |
| [3](experiments/03-vague-questions/) | And when the question does not name the fields? | **Ended by its own rule.** 16.7 points behind the whole file |
| [4](experiments/04-value-hints/) | Do hints about the values fix that? | **Open.** The right fields were picked 95% of the time, up from 85%; answers still 10 points behind |
| [5](experiments/05-skillgate/) | Does `skillgate audit` say something useful about a folder of agent skills? | **Only with your own rules file** |
| [6](experiments/06-agent-readiness/) | Does `agent-readiness` find things that [levelset](https://github.com/Egoushka/levelset) does not? | **Yes, and the other way round.** Use both |
| [7](experiments/07-backup-verify/) | Does `backup-verify` fail when the backup is bad? | **Yes**, on both bad backups |
| [8](experiments/08-lint4sg/) | Is lint4sg worth running on a C# source generator that works? | **Yes**, with four of its rules as warnings |
| [9](experiments/09-quotamax/) | Does `quotamax trend` agree with another counter? | **Not measured yet.** There was nothing to compare with |
| [10](experiments/10-wire/) | What is the cheapest text between agents that a model still reads well? | **Ended by its own rule.** The dense form lost answers |
| [11](experiments/11-latent-mas/) | Can agents hand over memory in place of text? | **Not measured yet.** The code runs end to end on a small model |

Numbers come from the dated result file in each folder. The models and sample sizes are named there; most runs are small, 60 answers per setting.

## Quickstart

You need git, Python 3 and, for `plans`, Rust. Nothing to install.

```sh
git clone --depth 1 https://github.com/Egoushka/lab
cd lab
python3 joules/joules.py --help
(cd plans && cargo run --quiet -- check examples/retry.plan)
```

## What it does

Each experiment is a folder. Its README is written before the run and holds four things: the question, the check that would count as a yes, the rule that ends it, and the cost. Then the script runs, and the result goes into a dated file next to it, with the command. The verdict follows from the rules set before the run, which is how number 3 ended itself.

To run your own: copy a folder, change the four things, run it, write down what came out. [CONTRIBUTING](.github/CONTRIBUTING.md) has the rules.

Three larger pieces live here with their own READMEs: [plans](plans/), [joules](joules/), and [x402-webmcp-lab](x402-webmcp-lab/), a web page whose tools an agent pays for on a local test chain.

## What it does not do

- Nothing runs by itself. Each folder has its own command.
- Some experiments read private files, so you need your own data to repeat them. Only totals are published.
- `joules` works on Apple silicon only and measures the whole chip, not one process.
- `plans` checks a plan and runs it with stand-in tools. It does not call real ones.

## Where it is going

| | State | Source |
|---|---|---|
| Plans with a proven upper cost | Works today | [plans](plans/) |
| `plans` reads a real server's list of tools, so a plan can name them | Planned, once a project needs it | [plans roadmap](plans/README.md#roadmap) |
| Memory handed between agents, measured for accuracy | Planned: needs a run on a graphics card | [experiment 11](experiments/11-latent-mas/) |
| Does a model answer as well from a short view of code as from the whole file? | Planned | [experiment 1](experiments/01-agent-views/), last verdict |

## Help and feedback

- **Docs**: Each experiment's README documents its setup, run commands, and results. plans/ has [plan-language.md](plans/docs/plan-language.md) and [ADR 0001](plans/docs/adr/0001-checked-plans.md).
- **Measured claims**: See [docs/claims.md](docs/claims.md) for the full list with commands, dates, and outputs.
- **Something is wrong or a number does not reproduce**: [open an issue](https://github.com/Egoushka/lab/issues/new/choose) and name the experiment folder.
- **A security problem**: use the repository's security policy (Security tab), not a public issue.

## Licence

MIT, see [LICENSE](LICENSE). The folded projects keep their own `LICENSE` in their folders.
