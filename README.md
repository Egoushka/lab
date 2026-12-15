<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/readme/banner-dark.svg">
  <img alt="lab: A public playground of small experiments, each with a question, a check, a stop rule and a cost, and an honest result when it ends." src=".github/readme/banner-light.svg" width="100%">
</picture>

<p>
  <a href="LICENSE"><img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-5f5a51"></a>
</p>

A public playground of small experiments, each with a question, a check, a stop rule and a cost, and an honest result when it ends.

A playground for experiments with code, agents and data, kept apart from my everyday tools on purpose:
here it's fine for things to break.

Every experiment is a folder in `experiments/` with a claim it tests, a result that counts as working,
a result that stops it, and its cost. An experiment ends in one of three states: **kept** (it graduates into
a real project), **killed** (the stop rule hit) or **open**. The banner shows real output:
`plans check` proving a plan within budget (see [plans](plans/)).

## Experiments

| # | Experiment | Question | State |
|---|---|---|---|
| 01 | [agent-views](experiments/01-agent-views/) | Does a cut-down view of a file beat a token-cheap syntax (CSV, TOON) for AI reading? | open |
| 02 | [picked-fields](experiments/02-picked-fields/) | Does the view still win when the agent picks its own fields, counting both calls? | open |
| 03 | [vague-questions](experiments/03-vague-questions/) | Does the pick still work when the question does not name its fields? | killed |
| 04 | [value-hints](experiments/04-value-hints/) | Does giving the pick the values of few-valued columns fix 03's miss? | open |
| 05 | [skillgate](experiments/05-skillgate/) | Does `skillgate audit` say anything useful about a skills folder? | open |
| 06 | [agent-readiness](experiments/06-agent-readiness/) | What does agent-readiness find on a live site that levelset does not? | open |
| 07 | [backup-verify](experiments/07-backup-verify/) | Does a restore-and-check plan fail loudly on a bad backup? | open |
| 08 | [lint4sg](experiments/08-lint4sg/) | How many of lint4sg's findings on a working generator are worth acting on? | open |
| 09 | [quotamax](experiments/09-quotamax/) | Does `quotamax trend` agree with subgate's numbers? | open (blocked) |
| 10 | [wire](experiments/10-wire/) | What is the cheapest text form Claude reads between our agents without losing answers? | open |
| 11 | [latent-mas](experiments/11-latent-mas/) | Does handing a KV cache between open-weight agents match text hand-off for half the tokens? | open (waits for a GPU) |

## Install

There is nothing to install and no release: clone it and open an experiment's README.

```sh
git clone https://github.com/Egoushka/lab.git && cd lab
python3 joules/joules.py --help          # first run: the folded joules tool (the measuring needs an Apple Silicon Mac)
(cd plans && cargo run -- check examples/retry.plan)   # the folded plans checker, Rust
```

Experiments 01-04 read a private manifest from the path you pass with `--data`; each README's **Run** section has the command. There is no `doctor` command here. For a bug report, name the folder, your OS and the tool versions.

## Rules

- **No personal or employer data in git.** Experiments read private inputs from a path at run time and
  commit only aggregate results (scores, token counts), never the inputs or the model's answers.
- **Numbers carry their source:** a script, a commit and the date of the run.
- Shared code moves into `kernel/` only once two experiments use it. Until then each experiment owns its code.

## Folded repos

Three finished-or-running experiments moved in on 2026-12-06 (files only; full history stays in each archived source, see the `FOLDED-FROM.md` in each folder):

- [plans](plans/): a small language for agent plans where every loop and tool call carries a budget the checker proves, from `Egoushka/plans`.
- [joules](joules/): joules per command on an Apple Silicon Mac, no sudo, from `Egoushka/joules`.
- [x402-webmcp-lab](x402-webmcp-lab/): an agent pays per call for a WebMCP tool with x402 (test chain only), from `Egoushka/x402-webmcp-lab`.

## Help and feedback

- **Something is wrong or a number does not reproduce:** [open an issue](https://github.com/Egoushka/lab/issues/new/choose) and name the experiment folder.
- **A security problem:** use the repository's security policy (Security tab), not a public issue.

## Licence

MIT, see [LICENSE](LICENSE). The folded projects keep their own `LICENSE` in their folders.
