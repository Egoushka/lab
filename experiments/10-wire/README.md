# 10 · wire

**Question.** What is the cheapest text form for messages between our own agents (brief, verdict, status,
event, finding) that Claude still reads without losing answers?

**Why.** Experiment 01 found that sending only the fields a question needs cut input to 14% of the full file with
no accuracy loss, and that syntax changes alone (CSV, TOON) saved about 25%. An offline count with `ctok` (a
third-party offline copy of Claude's tokenizer) put a dense notation with a legend at 1,407 tokens against 3,519
for minified JSON on one synthetic 40-row event log (-60%). Whether Claude understands it as well is untested;
that is this experiment.

**Hypothesis.** `view+dense` (only the needed fields, in a dense notation whose legend sits in a fixed prefix) keeps
accuracy and bills 40% or less of minified JSON's tokens. The fixed legend prefix is cached, and a cache read
bills at 0.05x of base input, so repeated messages pay the legend once.

**Setup.**
- Data: real chargehand event-log records and wheelhouse session messages, read at run time from the path given by
  `--data` (a JSONL file, one record per line, fields `ts`, `kind`, `src`, `dst`, `ref`, `status`, `text`). Never
  committed. `bench.py export` builds that file from the live stores; `bench.py selftest` uses a synthetic fixture.
- Questions, generated from the data with their true answers: counts (how many `verdict` messages from X), lookups
  (what is the `status` of message N), lists (which refs got a `fail` verdict) and a "what happened" summary of
  a ref's thread, judged against the source by a second Claude call with the true facts as the rubric.
- 4 encodings:
  - `json`: minified, every field.
  - `view`: only the fields the question needs (as in 01), minified JSON.
  - `dense`: every field, fixed field order, single-letter enums, a dictionary for repeated strings, timestamps as
    deltas, `|` separators, the legend in a fixed prefix (the system prompt), so the prompt cache holds it.
  - `view+dense`: both.
- Models: `claude -p` with no tools, no settings, no MCP servers, Haiku 5.5 and Sonnet 5.5, on the subscription as in
  01. Token counts come from the API usage report: cache-created tokens bill at 1.25x, cache reads at 0.05x, plain
  input at 1x, so the table shows both raw tokens and **billed** token-equivalents.
- Each cell runs 3 passes. The `json` arm's spread between its own passes is the noise the check is measured
  against.
- Optional: one open-weight model (DeepSeek V4.1-Flash-1214 or Qwen4-35B-A3B) through the Bifrost gateway, only if a
  key is in the environment. `bench.py run --gateway` skips with a line when none is.
- Assumption to know: as in 01, `view` is told which fields the question needs; this measures the upper bound of
  projection, not the cost of choosing fields.

**Check (it works).** `view+dense` keeps accuracy within `json`'s own spread between passes, on both models, using
40% or less of `json`'s billed tokens.
**Stop.** `dense` loses more than 5 points of accuracy against `json` on two models.
**Cost.** Calls: questions x 4 encodings x 3 passes per model. The runs use the Claude subscription; at API prices
this would be a few dollars on Sonnet 5.5 and cents on Haiku 5.5 (computed in the summary from the usage report).

**Run.**
```sh
uv run bench.py selftest                                  # offline round trips, exit 0
uv run bench.py export --out runs/wire.jsonl              # build the private input from the live stores
uv run bench.py tokens --data runs/wire.jsonl             # offline ctok counts per encoding
uv run bench.py run    --data runs/wire.jsonl --model haiku
uv run bench.py report runs/<file>.jsonl --write          # aggregates to results/
```

**Results (2026-12-15, [results/2026-12-15-summary.md](results/2026-12-15-summary.md)).** Verdict: **stop hit**. `dense`
lost more than 5 points of accuracy against `json` on both models (Haiku 88.3% vs 96.7%, Sonnet 91.7% vs 100%), and the check
was not met either: `view+dense` is 8.4 points under `json` on Haiku (spread 5) and 3.3 under on Sonnet (spread 0, so outside it).
Raw answers stay in `runs/` (git-ignored) because they quote the data.

| Model | Encoding | Correct (mean of passes) | Spread between passes | Raw input tokens | Billed token-equivalents | % of json billed | If the system prefix is cache-read | count | lookup | list | summary |
|---|---|---|---|---|---|---|---|---|---|---|---|
| claude-haiku-5-5 | json | 96.7% | 5.0% | 24,237 | 2,669 | 100% | 24,100 | 16/18 | 21/21 | 12/12 | 9/9 |
| claude-haiku-5-5 | view | 80.0% | 10.0% | 6,290 | 938 | 35% | 6,153 | 10/18 | 18/21 | 12/12 | 8/9 |
| claude-haiku-5-5 | dense | 88.3% | 5.0% | 10,109 | 1,115 | 42% | 9,763 | 16/18 | 19/21 | 12/12 | 6/9 |
| claude-haiku-5-5 | view+dense | 88.3% | 5.0% | 2,349 | 312 | 12% | 2,004 | 13/18 | 19/21 | 12/12 | 9/9 |
| claude-sonnet-5-5 | json | 100.0% | 0.0% | 24,216 | 2,667 | 100% | 24,079 | 18/18 | 21/21 | 12/12 | 9/9 |
| claude-sonnet-5-5 | view | 100.0% | 0.0% | 6,269 | 936 | 35% | 6,132 | 18/18 | 21/21 | 12/12 | 9/9 |
| claude-sonnet-5-5 | dense | 91.7% | 5.0% | 10,088 | 1,113 | 42% | 9,742 | 16/18 | 21/21 | 12/12 | 6/9 |
| claude-sonnet-5-5 | view+dense | 96.7% | 10.0% | 2,328 | 310 | 12% | 1,983 | 18/18 | 20/21 | 12/12 | 8/9 |

How to read it:
- Raw input tokens are the usage report's own count per call. `view+dense` is 9.6% of `json` (2,328 against 24,216 on Sonnet).
  "Billed" mixes that with prompt-cache hits: the same data repeated across calls in one run was largely read from cache, so
  its ratios follow the cache pattern as well as the encoding; the last-but-one column (system prefix read from cache, the rest
  new) is the case for fresh messages between agents.
- The cheap forms are cheap and `view` alone is the safe one on Sonnet (100%, 26% of `json`'s raw tokens). On Haiku `view` falls
  to 80%: the misses are counts over a one-column view (an actor and the `report` kind, 0 of 3 passes right on each).
  That is the observed pattern, not a tested cause.
- `dense` misses concentrate in the judged "what happened" question (6 of 9 on both models) and in counts and lookups on Haiku.
  Why the dictionary-coded type column costs accuracy was not tested.
- Small: 20 questions, 3 passes, one data window. One wrong question in one pass moves a column by 1.7 points; a full question lost in every pass moves it by 5.

Limits of the data. The kinds the brief lists (brief, verdict, finding) are not stored as separate message types, so the records
here are what exists: 128 events from the chargehand event stream and 50 wheelhouse report lines, mapped to the kinds
event, status and report. No claim is made about briefs. The Bifrost open-weight arm was skipped: no `BIFROST_URL`/`BIFROST_API_KEY` in the environment.

History kept for honesty: the first full run (same day) reported "check passed" because its judged question was degenerate
(every sampled thread was `report.fyi` repeated; `json` scored 0/9 on it for describing report text instead of naming types). The question
was changed after that run to name the record type of each record and to need at least two distinct types, then both models were rerun in full;
the table above is the rerun. The first run's files are in `runs/first/` (git-ignored).
