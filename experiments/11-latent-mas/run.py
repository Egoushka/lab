# /// script
# requires-python = ">=3.10"
# dependencies = ["torch", "transformers>=4.51", "datasets"]
# ///
"""Latent hand-off between agents (LatentMAS-style) against text and a single agent. See README.md.

  uv run run.py smoke                          # CPU, Qwen/Qwen3-0.6B, three modes answer, exit 0
  uv run run.py run --model Qwen/Qwen3-8B --bench gsm8k [--limit 200] [--passes 3]
  uv run run.py report runs/*.jsonl [--write]  # aggregates to results/

Modes: single (one agent), text (planner writes a plan, solver reads it), latent (planner thinks in hidden
states, solver reads its KV cache), mismatch (latent from a different question: the control).
Each latent hop also writes a text shadow: its hidden states decoded through the output head (logit lens).
Core idea after LatentMAS (arXiv 2511.20639, Gen-Verse/LatentMAS, Apache-2.0); reimplemented, not copied.
"""
import argparse, json, os, random, re, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS, RESULTS = HERE / "runs", HERE / "results"
MODES = ["single", "text", "latent", "mismatch"]
BENCHES = ["gsm8k", "gpqa", "mbpp"]
# Hand-off methods. Only latent_mas runs without training; the others are listed so the table is the one place to add one.
METHODS = {
    "latent_mas": "implemented: last hidden state fed back as input embedding, KV cache handed to the next agent",
    "cache_to_cache": "needs a trained fuser between two models' KV caches: not run here (README, 'Other methods')",
    "interlat": "needs a trained compressor for last hidden states: not run here (README, 'Other methods')",
}

PLANNER = ("You are the planner. Read the task and think it through step by step. "
           "Do not give the final answer yet.\n\nTask:\n{q}")
SOLVER_TEXT = ("You are the solver. A planner wrote these notes:\n{plan}\n\n"
               "Now solve the task. {fmt}\n\nTask:\n{q}")
SOLVER_LATENT = ("You are the solver. The planner's thinking is already in your context. "
                 "Now solve the task. {fmt}\n\nTask:\n{q}")
SINGLE = "Solve the task. Think step by step. {fmt}\n\nTask:\n{q}"
FMT = {"gsm8k": "End with a line `Final answer: <number>`.",
       "gpqa": "End with a line `Final answer: <letter>` where the letter is A, B, C or D.",
       "mbpp": "Reply with one ```python code block that defines the function and nothing else after it."}


# ---- model ---------------------------------------------------------------------------------------------

class LM:
    def __init__(self, name, device=None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        self.tok = AutoTokenizer.from_pretrained(name)
        self.model = AutoModelForCausalLM.from_pretrained(name, torch_dtype=dtype).to(self.device).eval()
        self.eos = {self.tok.eos_token_id, self.tok.convert_tokens_to_ids("<|im_end|>")}
        self._wa = None

    def ids(self, text):
        return self.tok(text, return_tensors="pt", add_special_tokens=False).input_ids.to(self.device)

    def chat(self, user):
        try:
            return self.tok.apply_chat_template([{"role": "user", "content": user}], tokenize=False,
                                                add_generation_prompt=True, enable_thinking=False)
        except TypeError:
            return self.tok.apply_chat_template([{"role": "user", "content": user}], tokenize=False,
                                                add_generation_prompt=True)

    def fwd(self, cache, ids=None, emb=None):
        with self.torch.no_grad():
            return self.model(input_ids=ids, inputs_embeds=emb, past_key_values=cache, use_cache=True,
                              output_hidden_states=emb is not None or ids is not None)

    def realign(self, h):
        """LatentMAS W_a: ridge map from the output-head space to the input-embedding space."""
        t = self.torch
        if self._wa is None:
            wo = self.model.get_output_embeddings().weight.float()
            wi = self.model.get_input_embeddings().weight.float()
            d = wo.shape[1]
            gram = wo.T @ wo + 1e-3 * wo.new_ones(()) * t.eye(d, device=wo.device) * wo.pow(2).mean()
            self._wa = (t.linalg.solve(gram, wo.T @ wi)).to(self.model.dtype)
        return h @ self._wa

    def lens(self, h, k=5):
        """Logit lens: a hidden state read as tokens through the output head."""
        with self.torch.no_grad():
            top = self.model.get_output_embeddings()(h).float().softmax(-1).topk(k, dim=-1)
        return [[self.tok.decode([i]), round(p, 3)] for i, p in zip(top.indices[0].tolist(), top.values[0].tolist())]

    def sample(self, logits, temp, gen):
        t = self.torch
        if temp <= 0:
            return logits.argmax(-1)
        p = (logits.float() / temp).softmax(-1)
        sp, si = p.sort(descending=True)
        keep = sp.cumsum(-1) - sp < 0.95
        sp = sp * keep
        return si.gather(-1, t.multinomial(sp / sp.sum(-1, keepdim=True), 1, generator=gen))[..., 0]

    def generate(self, cache, text, max_new, temp, gen):
        out = self.fwd(cache, ids=self.ids(text))
        toks = []
        for _ in range(max_new):
            nxt = self.sample(out.logits[:, -1, :], temp, gen)
            if nxt.item() in self.eos:
                break
            toks.append(nxt.item())
            out = self.fwd(cache, ids=nxt[:, None])
        return self.tok.decode(toks, skip_special_tokens=True), len(toks)

    def think(self, cache, text, steps):
        """Planner hop: read the prompt, then feed the last hidden state back as the next input `steps` times."""
        out = self.fwd(cache, ids=self.ids(text))
        h, shadow = out.hidden_states[-1][:, -1, :], []
        for s in range(steps):
            shadow.append({"step": s, "top": self.lens(h)})
            out = self.fwd(cache, emb=self.realign(h)[:, None, :])
            h = out.hidden_states[-1][:, -1, :]
        return shadow


def new_cache():
    from transformers import DynamicCache
    return DynamicCache()


# ---- one question through one mode ------------------------------------------------------------------------

def run_mode(lm, mode, bench, q, other_q, a, gen):
    fmt = FMT[bench]
    r = {"mode": mode, "plan_tokens": 0, "solver_tokens": 0, "latent_steps": 0, "shadow": None}
    if mode == "single":
        text, n = lm.generate(new_cache(), lm.chat(SINGLE.format(fmt=fmt, q=q)), a.plan_tokens + a.max_new, a.temperature, gen)
        r.update(output=text, solver_tokens=n)
    elif mode == "text":
        plan, n = lm.generate(new_cache(), lm.chat(PLANNER.format(q=q)), a.plan_tokens, a.temperature, gen)
        text, m = lm.generate(new_cache(), lm.chat(SOLVER_TEXT.format(plan=plan, fmt=fmt, q=q)), a.max_new, a.temperature, gen)
        r.update(output=text, plan_tokens=n, solver_tokens=m)
    else:
        src = q if mode == "latent" else other_q
        cache = new_cache()
        r["shadow"] = lm.think(cache, lm.chat(PLANNER.format(q=src)), a.latent_steps)
        solver = "<|im_end|>\n" + lm.chat(SOLVER_LATENT.format(fmt=fmt, q=q))
        text, m = lm.generate(cache, solver, a.max_new, a.temperature, gen)
        r.update(output=text, solver_tokens=m, latent_steps=a.latent_steps)
    r["gen_tokens"] = r["plan_tokens"] + r["solver_tokens"]
    return r


# ---- benchmarks ----------------------------------------------------------------------------------------------

def load_bench(bench, limit, seed):
    from datasets import load_dataset
    items = []
    if bench == "gsm8k":
        for x in load_dataset("openai/gsm8k", "main", split="test"):
            items.append({"q": x["question"], "truth": x["answer"].split("####")[-1].strip().replace(",", "")})
    elif bench == "gpqa":
        rnd = random.Random(seed)
        for x in load_dataset("Idavidrein/gpqa", "gpqa_diamond", split="train"):  # gated: needs HF_TOKEN
            opts = [x["Correct Answer"], x["Incorrect Answer 1"], x["Incorrect Answer 2"], x["Incorrect Answer 3"]]
            order = list(range(4))
            rnd.shuffle(order)
            body = x["Question"] + "\n" + "\n".join(f"{'ABCD'[i]}. {opts[o]}" for i, o in enumerate(order))
            items.append({"q": body, "truth": "ABCD"[order.index(0)]})
    elif bench == "mbpp":
        for x in load_dataset("google-research-datasets/mbpp", "sanitized", split="test"):
            body = f"{x['prompt']}\nIt must pass:\n" + "\n".join(x["test_list"][:1])
            items.append({"q": body, "truth": {"tests": x["test_list"], "imports": x["test_imports"]}})
    random.Random(seed).shuffle(items)
    return items[:limit] if limit else items


def last_final(text):
    m = re.findall(r"final answer\s*[:\-]?\s*(.+)", text or "", re.I)
    return m[-1].strip() if m else None


def judge(bench, item, text):
    try:
        if bench == "gsm8k":
            tail = last_final(text) or (text or "")
            nums = re.findall(r"-?\d[\d,]*\.?\d*", tail)
            return bool(nums) and abs(float(nums[-1 if not last_final(text) else 0].replace(",", "")) - float(item["truth"])) < 1e-6
        if bench == "gpqa":
            m = re.search(r"\b([ABCD])\b", last_final(text) or "")
            return bool(m) and m.group(1) == item["truth"]
        code = re.findall(r"```(?:python)?\n(.*?)```", text or "", re.S)
        if not code:
            return False
        src = "\n".join(item["truth"]["imports"]) + "\n" + code[-1] + "\n" + "\n".join(item["truth"]["tests"]) + "\n"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t.py").write_text(src)
            return subprocess.run([sys.executable, "-I", "t.py"], cwd=d, capture_output=True, timeout=15).returncode == 0
    except (ValueError, subprocess.TimeoutExpired):
        return False


# ---- commands ----------------------------------------------------------------------------------------------

def args_common(p):
    p.add_argument("--latent-steps", type=int, default=16)
    p.add_argument("--plan-tokens", type=int, default=512)
    p.add_argument("--max-new", type=int, default=768)
    p.add_argument("--temperature", type=float, default=0.6)
    p.add_argument("--mismatch-passes", type=int, default=1, help="the control runs on this many passes only")


def cmd_smoke(a):
    import torch
    lm = LM(a.model, a.device)
    qs = ["Tom has 3 boxes with 4 apples each and eats 2 apples. How many apples are left?",
          "A train goes 60 km in 1 hour. How far does it go in 3 hours?"]
    gen = torch.Generator(device="cpu").manual_seed(0)
    a.temperature, bad = 0.0, []
    print(f"smoke: {a.model} on {lm.device}; latent_steps={a.latent_steps}, max_new={a.max_new}")
    for mode in MODES:
        r = run_mode(lm, mode, "gsm8k", qs[0], qs[1], a, gen)
        said = r["output"].strip().replace("\n", " ")
        hops = len(r["shadow"] or [])
        print(f"  {mode:9s} gen_tokens={r['gen_tokens']:3d} latent_steps={r['latent_steps']:2d} shadow_hops={hops:2d} answer={said[:70]!r}")
        if r["shadow"]:
            print("    shadow (logit lens, step 0, top 3):", [t for t, _ in r["shadow"][0]["top"][:3]])
        if not said:
            bad.append(f"{mode}: empty answer")
        if mode in ("latent", "mismatch") and hops != a.latent_steps:
            bad.append(f"{mode}: shadow has {hops} entries, expected {a.latent_steps}")
        if mode in ("latent", "mismatch") and not all(s["top"] for s in r["shadow"]):
            bad.append(f"{mode}: empty shadow readout")
    print("smoke FAILED: " + "; ".join(bad) if bad else "smoke ok: single, text, latent and mismatch each answered; every latent hop wrote a shadow")
    return 1 if bad else 0


def cmd_run(a):
    import torch
    if a.method != "latent_mas":
        sys.exit(f"method {a.method}: {METHODS[a.method]}")
    items = load_bench(a.bench, a.limit, a.seed)
    lm = LM(a.model, a.device)
    RUNS.mkdir(exist_ok=True)
    path = RUNS / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{a.model.split('/')[-1]}-{a.bench}.jsonl"
    done, t_start = 0, time.time()
    with path.open("w") as f:
        for p in range(a.passes):
            gen = torch.Generator(device="cpu").manual_seed(a.seed + p)
            for i, it in enumerate(items):
                other = items[(i + 1) % len(items)]["q"]
                for mode in a.modes:
                    if mode == "mismatch" and p >= a.mismatch_passes:
                        continue
                    t0 = time.time()
                    r = run_mode(lm, mode, a.bench, it["q"], other, a, gen)
                    r.update(model=a.model, bench=a.bench, item=i, passno=p, ok=judge(a.bench, it, r["output"]),
                             secs=round(time.time() - t0, 2),
                             peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2) if lm.device == "cuda" else None)
                    f.write(json.dumps(r) + "\n")
                    f.flush()
                done += 1
                left = (a.passes * len(items) - done) * (time.time() - t_start) / done / 3600
                usd = os.environ.get("GPU_USD_PER_HOUR")
                print(f"[pass {p + 1}/{a.passes}] item {i + 1}/{len(items)}  about {left:.2f} h left"
                      + (f" (${left * float(usd):.2f} at ${usd}/h)" if usd else ""), file=sys.stderr)
    print(path)
    report([path], write=False)


def agg(recs):
    by = {}
    for r in recs:
        by.setdefault((r["model"], r["bench"], r["mode"]), []).append(r)
    rows = {}
    for k, rs in by.items():
        passes = {}
        for r in rs:
            passes.setdefault(r["passno"], []).append(r["ok"])
        accs = [sum(v) / len(v) for v in passes.values()]
        rows[k] = dict(n=len(rs), acc=sum(accs) / len(accs), spread=max(accs) - min(accs),
                       tok=sum(r["gen_tokens"] for r in rs) / len(rs), steps=sum(r["latent_steps"] for r in rs) / len(rs),
                       secs=sum(r["secs"] for r in rs) / len(rs))
    return rows


def report(paths, write):
    recs = [json.loads(l) for p in paths for l in Path(p).read_text().splitlines() if l]
    rows, lines, lost = agg(recs), [], []
    lines += ["| Model | Bench | Mode | n | Accuracy | Spread between passes | Gen tokens per item | Latent steps | Secs per item |",
              "|---|---|---|---|---|---|---|---|---|"]
    for (m, b, mode), x in sorted(rows.items()):
        lines.append(f"| {m} | {b} | {mode} | {x['n']} | {x['acc']:.1%} | {x['spread']:.1%} | {x['tok']:.0f} | {x['steps']:.0f} | {x['secs']:.1f} |")
    lines += ["", "| Model | Bench | Latent vs text accuracy | Noise | Token cut vs text | Mismatch vs latent |", "|---|---|---|---|---|---|"]
    for (m, b) in sorted({(m, b) for m, b, _ in rows}):
        t, l, mm = rows.get((m, b, "text")), rows.get((m, b, "latent")), rows.get((m, b, "mismatch"))
        if not (t and l):
            continue
        noise = max(t["spread"], l["spread"])
        diff, cut = l["acc"] - t["acc"], 1 - l["tok"] / t["tok"] if t["tok"] else 0
        if diff < -noise:
            lost.append(f"{m}/{b}")
        lines.append(f"| {m} | {b} | {diff:+.1%} | {noise:.1%} | {cut:.0%} | {(mm['acc'] - l['acc']):+.1%} |" if mm else
                     f"| {m} | {b} | {diff:+.1%} | {noise:.1%} | {cut:.0%} | n/a |")
    benches = {b for _, b, _ in rows}
    ok = all((rows[(m, b, "latent")]["acc"] - rows[(m, b, "text")]["acc"] >= -max(rows[(m, b, "text")]["spread"], rows[(m, b, "latent")]["spread"]))
             and rows[(m, b, "latent")]["tok"] <= 0.5 * rows[(m, b, "text")]["tok"]
             for (m, b, mode) in rows if mode == "latent" and (m, b, "text") in rows)
    verdict = ("stop hit" if len({x.split('/')[1] for x in lost}) >= 2 else "check passed" if ok else "check not met, stop not hit")
    lines += ["", f"Latent below text beyond noise on: {', '.join(lost) or 'none'} ({len(benches)} benchmarks).", f"Verdict: {verdict}"]
    text = "\n".join(lines) + "\n"
    print(text)
    if write:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"{datetime.now(timezone.utc):%Y-%m-%d}-summary.md"
        out.write_text(text)
        print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("smoke")
    s.add_argument("--model", default="Qwen/Qwen3-0.6B")
    s.add_argument("--device")
    args_common(s)
    s.set_defaults(latent_steps=4, plan_tokens=24, max_new=32)
    r = sub.add_parser("run")
    r.add_argument("--model", required=True)
    r.add_argument("--bench", required=True, choices=BENCHES)
    r.add_argument("--method", default="latent_mas", choices=list(METHODS))
    r.add_argument("--modes", nargs="+", default=MODES, choices=MODES)
    r.add_argument("--limit", type=int, default=0, help="items; 0 = all")
    r.add_argument("--passes", type=int, default=3)
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--device")
    args_common(r)
    p = sub.add_parser("report")
    p.add_argument("runs", nargs="+")
    p.add_argument("--write", action="store_true")
    a = ap.parse_args()
    if a.cmd == "smoke":
        sys.exit(cmd_smoke(a))
    if a.cmd == "run":
        return cmd_run(a)
    report(a.runs, a.write)


if __name__ == "__main__":
    main()
