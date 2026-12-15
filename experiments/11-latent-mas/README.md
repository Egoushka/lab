# 11 · latent-mas

**Question.** When one open-weight agent hands its working memory (hidden states, then KV cache) to the next agent
instead of text, does the answer stay as good, for at least half the tokens?

**Why.** Agents today pass text. LatentMAS ([arXiv 2511.20639](https://arxiv.org/abs/2511.20639), Zou et al.)
reports up to 14.6% higher accuracy than single agents and text multi-agent baselines and 70.8% to 83.7% fewer
output tokens on 9 benchmarks, training-free, with Qwen3 4B/8B/14B (fetched 2026-12-15; the code examples name
those sizes). Those are the paper's numbers on its own setup; this experiment checks them on mine before any of it
goes near a real agent hand-off.

**Hypothesis.** On Qwen3-8B and 14B, a planner that thinks for a fixed number of latent steps and hands its KV
cache to a solver matches the text hand-off's accuracy within run-to-run noise, with at least 50% fewer generated
tokens. A mismatched latent (the planner's hidden states from a different question) scores clearly lower; if it
does not, the gain is not from the latent.

**Setup.**
- Modes, same two roles (planner, solver) in each:
  - `single`: one agent solves alone (given the planner's plus the solver's token budget).
  - `text`: the planner writes a plan, the solver reads it as text.
  - `latent`: the planner reads the task, then feeds its last hidden state back as the next input for N steps
    (mapped to the input-embedding space by LatentMAS's ridge matrix W_a). The solver continues from that KV cache.
  - `mismatch`: as `latent`, but the planner's task is the next item's. The control.
- Text shadow: every latent step also writes its hidden state decoded through the output head (logit lens, top 5
  tokens with probabilities) into the run record, a readout of what the model is "thinking". Whether the readout
  predicts the final answer is checked on the first 50 latent items by `report` once a GPU run exists (open).
- Benchmarks: GSM8K (150 items), GPQA Diamond (100 items; gated on Hugging Face, needs `HF_TOKEN`), MBPP sanitized
  (100 items, scored by running the tests). Items are a seeded sample. 3 passes with different sampling seeds
  (temperature 0.6, top-p 0.95, as LatentMAS); `mismatch` runs one pass.
- Tokens: generated tokens of both agents (planner plus solver). Latent steps are reported next to them, not hidden:
  they cost compute but are not text.
- Reuse: LatentMAS ([Gen-Verse/LatentMAS](https://github.com/Gen-Verse/LatentMAS)) is Apache-2.0 (README header,
  fetched 2026-12-15), so its code may be reused with the notice. `run.py` reimplements the core (about 60 lines:
  latent loop, W_a, KV hand-off) so one file runs on a rented box with no clone of a second repo; the idea and the
  W_a formula are LatentMAS's, and `--method` lists the others.
- Smoke: `uv run run.py smoke` runs Qwen/Qwen3-0.6B on CPU, shows the four modes each producing an answer and each
  latent hop writing its shadow. It checks the plumbing, not accuracy (a 0.6B model).

**Other methods (listed, not run).** Both need a trained module, so they come after this baseline.
- Cache-to-Cache ([arXiv 2510.03215](https://arxiv.org/abs/2510.03215), Fu et al., [thu-nics/C2C](https://github.com/thu-nics/C2C),
  Apache-2.0): a trained fuser maps one model's KV cache into another's; reports +3.1 to 5.4% over text-to-text and
  about 2.5x lower latency. Works across two different models, which LatentMAS here does not.
- Interlat ([arXiv 2511.09149](https://arxiv.org/abs/2511.09149), Du et al., [XiaoDu-flying/Interlat](https://github.com/XiaoDu-flying/Interlat),
  Apache-2.0): last-layer hidden states passed with a learned compression; reports up to 24x faster inference
  (a different baseline from C2C's, not comparable).
  Facts fetched 2026-12-15 from the arXiv abstract pages and repo LICENSE files.

**Check (it works).** Per benchmark and model, `latent` accuracy is within the larger of `text`'s and `latent`'s own
spread between passes (or above), with at least 50% fewer generated tokens than `text`, and `mismatch` scores below `latent`.
**Stop.** `latent` loses accuracy against `text` beyond that spread on two benchmarks.
**Cost.** Rent nothing until the owner says so. Prices fetched with `ws web read` on 2026-12-15, USD per GPU-hour, on demand:

| Provider | GPU | $/h | Source |
|---|---|---|---|
| Hyperstack | A100 80 GB | 1.40 (spot 1.08) | [hyperstack.cloud/gpu-pricing](https://www.hyperstack.cloud/gpu-pricing) |
| Hyperstack | H100 80 GB | 2.70 | same |
| RunPod | A100 PCIe 80 GB | 2.09 | [runpod.io/pricing](https://www.runpod.io/pricing) (updated 2026-12-11) |
| RunPod | RTX A5000 24 GB | 0.27 | same |
| Lambda | H100 PCIe 80 GB | 3.79 | [lambda.ai/pricing](https://lambda.ai/pricing) |

Vast.ai and TensorDock gave no readable prices (Vast loads them dynamically; TensorDock now redirects).
Qwen3-14B in bf16 is about 28 GB, so both models need the 80 GB class (8B alone would fit 24 GB).

Hours, from assumptions the first run replaces: 350 items per model, 10 runs per item (3 modes x 3 passes + 1
control) is 3,500 runs per model; about 500 generated tokens per run at 35 tokens/s (8B) and 25 tokens/s (14B),
batch 1 in plain transformers, is about 13.6 h and 19.4 h, so about 33 GPU-hours one process at a time, or
about $46 on the Hyperstack A100 at $1.40/h. `box.sh` runs the three benchmarks side by side on the one card (two for
14B); that should shorten the wall clock, and by how much is unmeasured. `run` prints hours left (and dollars when
`GPU_USD_PER_HOUR` is set) after every item, so the first minutes show the real figure and the run can be stopped.
No paid call is made by anything in this folder except the rented box itself.

**Run.**
```sh
uv run run.py smoke                                   # CPU, Qwen3-0.6B, exits 0
uv run run.py run --model Qwen/Qwen3-8B --bench gsm8k --limit 150
uv run run.py report runs/*.jsonl --write             # aggregates to results/
```
On a rented box, one paste (clones the repo, runs the smoke, then 8B and 14B on all three benchmarks, then the report):
```sh
GPU_USD_PER_HOUR=1.40 HF_TOKEN=hf_... bash <(curl -fsSL https://raw.githubusercontent.com/Egoushka/lab/main/experiments/11-latent-mas/box.sh)
```
`run.py` executes the code a model writes for MBPP in a throwaway directory: use the rented box, not a machine with
secrets. Raw answers and latent shadows stay in `runs/` (git-ignored); only `results/*.md` aggregates are committed.

**Results.** No GPU run yet: it waits for the owner's word. The CPU smoke passed on 2026-12-15 (exit 0, Qwen/Qwen3-0.6B,
latent_steps 4, max_new 32): `single`, `text`, `latent` and `mismatch` each produced an answer, and each of the 4 latent
hops wrote a logit-lens shadow (step 0 top 3: `To`, `Let`, `Step`). A 0.6B model at 32 tokens says nothing about accuracy; it
shows the hand-off runs end to end (latent used 32 generated tokens against 56 for `text` and `single`, a plumbing number, not a result).
