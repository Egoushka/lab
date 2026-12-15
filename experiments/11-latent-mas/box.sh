#!/usr/bin/env bash
# One paste on a rented GPU box (Ubuntu, NVIDIA driver, one 80 GB card):
#   HF_TOKEN=hf_... bash <(curl -fsSL https://raw.githubusercontent.com/Egoushka/lab/main/experiments/11-latent-mas/box.sh)
# HF_TOKEN is only for GPQA (a gated dataset); without it GPQA is skipped. Env knobs: GPU_USD_PER_HOUR (progress
# line shows the projected spend), N_GSM8K, N_GPQA, N_MBPP (items per benchmark), PASSES.
set -euo pipefail
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
[ -d lab ] || git clone --depth 1 https://github.com/Egoushka/lab
cd lab/experiments/11-latent-mas
mkdir -p runs
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
uv run run.py smoke --model Qwen/Qwen3-0.6B                       # stops here if the box cannot run it
benches=(gsm8k mbpp); [ -n "${HF_TOKEN:-}" ] && benches+=(gpqa) || echo "no HF_TOKEN: GPQA skipped"
n() { case $1 in gsm8k) echo "${N_GSM8K:-150}";; gpqa) echo "${N_GPQA:-100}";; mbpp) echo "${N_MBPP:-100}";; esac; }
export -f n
for model in Qwen/Qwen3-8B Qwen/Qwen3-14B; do
  par=$([ "$model" = Qwen/Qwen3-8B ] && echo 3 || echo 2)           # weights x par must fit the card; decode at batch 1 leaves it idle
  printf '%s\n' "${benches[@]}" | xargs -P "$par" -I{} bash -c \
    "uv run run.py run --model $model --bench {} --limit \$(n {}) --passes ${PASSES:-3} 2> runs/\$(basename $model)-{}.log" \
    _ || true
done
uv run run.py report runs/*.jsonl --write
echo "results: $(pwd)/results/  (aggregates only; runs/ holds the raw answers, copy results/ back and keep runs/ private)"
