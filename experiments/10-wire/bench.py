# /// script
# requires-python = ">=3.10"
# dependencies = ["ctok"]
# ///
"""Which text form of an agent-to-agent message does Claude read cheapest without losing answers? See README.md.

  uv run bench.py selftest                                   # offline: every encoding round-trips, exit 0
  uv run bench.py export --out runs/wire.jsonl               # private input, from the live stores
  uv run bench.py tokens --data runs/wire.jsonl              # offline ctok counts per encoding
  uv run bench.py run    --data runs/wire.jsonl --model haiku
  uv run bench.py report runs/<a>.jsonl runs/<b>.jsonl --write

A record is {ts, kind, type, actor, repo, ref, status, text}, all strings, ts as 2026-12-15T10:56:07Z.
"""
import argparse, difflib, json, os, random, re, subprocess, sys, time, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS, RESULTS = HERE / "runs", HERE / "results"
FIELDS = ["ts", "kind", "type", "actor", "repo", "ref", "status", "text"]
ENCODINGS = ["json", "view", "dense", "view+dense"]
KINDS = {"event": "e", "status": "s", "report": "r"}
CACHE_WRITE, CACHE_READ = 1.25, 0.05  # billing multipliers of base input tokens

BASE = ("You answer one question about the records in the user's message. Use only those records. "
        'Reply with exactly one JSON object and nothing else: {"answer": X}. X is a number for "how many" '
        'questions, the exact value copied from the data for "what is" questions, a JSON list of strings for '
        '"list" questions ([] when none match), and a string of at most 60 words for "what happened" questions. '
        "Each record is one JSON object or one row; nothing else counts as a record.")
LEGEND = (
    'Notation "dense": the data is a header line and one line per record. The header is `#t0=<epoch seconds> '
    "cols=<names>`: the columns in order, separated by `|`. A name ending in `*` is dictionary-coded: its cells "
    "hold a 0-based index into the line `@name v0|v1|v2...`. Column `dt` is seconds since the previous record "
    "(the first: since t0), so a record's time is t0 plus the sum of dt up to it. Column `k` is e = event, "
    "s = status, r = report. Inside a cell `\\|` is a bar, `\\n` a newline, `\\\\` a backslash. An empty cell "
    "is an empty value. Decode the rows with these rules before answering.")


# ---- encodings -------------------------------------------------------------------------------------------

def project(rows, fields):
    return [{f: r[f] for f in FIELDS if f in fields} for r in rows]


def enc_json(rows):
    return json.dumps(rows, separators=(",", ":"), ensure_ascii=False)


def esc(s):
    return s.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "\\n")


def unesc_split(line, sep="|"):
    out, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append({"n": "\n"}.get(line[i + 1], line[i + 1]))
            i += 2
        elif c == sep:
            out.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(c)
            i += 1
    out.append("".join(cur))
    return out


def ts_epoch(s):
    return int(datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def ts_iso(e):
    return datetime.fromtimestamp(e, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def enc_dense(rows, fields=FIELDS):
    cols = [f for f in FIELDS if f in fields]
    t0 = ts_epoch(rows[0]["ts"]) if rows and "ts" in cols else 0
    dicts = {}
    for c in cols:
        if c in ("ts", "kind", "text"):
            continue
        vals = [r[c] for r in rows if r[c] != ""]
        if len(set(vals)) < len(vals):
            dicts[c] = sorted(set(vals), key=lambda v: (-vals.count(v), v))
    names = [{"ts": "dt", "kind": "k"}.get(c, c) + ("*" if c in dicts else "") for c in cols]
    out = [f"#t0={t0} cols={'|'.join(names)}"]
    out += [f"@{c} " + "|".join(esc(v) for v in vs) for c, vs in dicts.items()]
    prev = t0
    for r in rows:
        cells = []
        for c in cols:
            v = r[c]
            if c == "ts":
                e = ts_epoch(v)
                cells.append(str(e - prev))
                prev = e
            elif c == "kind":
                cells.append(KINDS[v])
            elif c in dicts:
                cells.append("" if v == "" else str(dicts[c].index(v)))
            else:
                cells.append(esc(v))
        out.append("|".join(cells))
    return "\n".join(out)


def dec_dense(text):
    lines = text.split("\n")
    head = re.match(r"#t0=(\d+) cols=(.*)", lines[0])
    t0, names = int(head.group(1)), head.group(2).split("|")
    dicts, i = {}, 1
    while i < len(lines) and lines[i].startswith("@"):
        name, _, rest = lines[i][1:].partition(" ")
        dicts[name] = unesc_split(rest)
        i += 1
    rows, prev = [], t0
    for line in lines[i:]:
        rec = {}
        for n, cell in zip(names, unesc_split(line)):
            star, base = n.endswith("*"), n.rstrip("*")
            if base == "dt":
                prev += int(cell)
                rec["ts"] = ts_iso(prev)
            elif base == "k":
                rec["kind"] = {v: k for k, v in KINDS.items()}[cell]
            elif star:
                rec[base] = "" if cell == "" else dicts[base][int(cell)]
            else:
                rec[base] = cell
        rows.append(rec)
    return rows


def render(enc, rows, fields):
    """(system prompt, data text) for one encoding and one question's fields."""
    if enc == "json":
        return BASE, enc_json(rows)
    if enc == "view":
        return BASE, enc_json(project(rows, fields))
    if enc == "dense":
        return BASE + " " + LEGEND, enc_dense(rows)
    return BASE + " " + LEGEND, enc_dense(project(rows, fields), fields)


# ---- questions ---------------------------------------------------------------------------------------------

def by(rows, key):
    d = {}
    for r in rows:
        d.setdefault(r[key], []).append(r)
    return d


def questions(rows, seed=7):
    rnd = random.Random(seed)
    qs = []

    def add(kind, text, truth, fields, facts=None):
        qs.append(dict(id=f"q{len(qs) + 1:02d}", kind=kind, text=text, truth=truth, fields=fields, facts=facts))

    types = by(rows, "type")
    for t in rnd.sample(sorted(types), min(3, len(types))):
        add("count", f"How many records have type {t}?", len(types[t]), ["type"])
    for a, rs in rnd.sample(sorted(by(rows, "actor").items()), min(2, len(set(r["actor"] for r in rows)))):
        add("count", f"How many records have actor {a}?", len(rs), ["actor"])
    k = Counter(r["kind"] for r in rows)
    add("count", "How many records have kind report?", k.get("report", 0), ["kind"])
    refs = by([r for r in rows if r["ref"] and r["status"]], "ref")
    pool = [(ref, rs[0]) for ref, rs in sorted(refs.items()) if len(rs) == 1]
    for ref, r in rnd.sample(pool, min(4, len(pool))):
        add("lookup", f"What is the status of the record with ref {ref}?", r["status"], ["ref", "status"])
    ts_count = Counter(r["ts"] for r in rows)
    for r in rnd.sample([r for r in rows if ts_count[r["ts"]] == 1 and r["type"]], min(3, len(rows))):
        add("lookup", f"What is the type of the record at time {r['ts']}?", r["type"], ["ts", "type"])
    for (t, s), rs in rnd.sample(sorted(by_pair(rows, "type", "status").items()), min(3, len(by_pair(rows, "type", "status")))):
        if 1 <= len(rs) <= 12:
            add("list", f"List the refs of every record with type {t} and status {s}.",
                sorted({r["ref"] for r in rs if r["ref"]}), ["type", "status", "ref"])
    for kd in ("event", "status"):
        acts = sorted({r["actor"] for r in rows if r["kind"] == kd and r["actor"]})
        if acts:
            add("list", f"Which actors have records of kind {kd}?", acts, ["kind", "actor"])
    threads = [(ref, rs) for ref, rs in sorted(by([r for r in rows if r["ref"]], "ref").items())
               if 3 <= len(rs) <= 10 and len({r["type"] for r in rs}) >= 2]
    for ref, rs in rnd.sample(threads, min(3, len(threads))):
        facts = [f"{r['type']}" + (f" with status {r['status']}" if r["status"] else "") for r in rs]
        add("summary", f"What happened to ref {ref}? Name each record's type in order, with its status when it has one.", facts, ["ts", "type", "status", "ref"], facts)
    return qs


def by_pair(rows, a, b):
    d = {}
    for r in rows:
        if r[a] and r[b]:
            d.setdefault((r[a], r[b]), []).append(r)
    return d


# ---- scoring -----------------------------------------------------------------------------------------------

def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().strip('"').lower()


def score(q, answer):
    try:
        if q["kind"] == "count":
            return int(answer) == q["truth"]
        if q["kind"] == "lookup":
            return difflib.SequenceMatcher(None, norm(answer), norm(q["truth"])).ratio() >= 0.9
        if q["kind"] == "list":
            return {norm(x) for x in answer} == {norm(x) for x in q["truth"]}
        return None  # summary: judged by a second call
    except (TypeError, ValueError):
        return False


def parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0))["answer"] if m else None
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def billed(u):
    """Input token-equivalents at base price: cache writes 1.25x, cache reads 0.05x."""
    return (u.get("input_tokens", 0) + CACHE_WRITE * u.get("cache_creation_input_tokens", 0)
            + CACHE_READ * u.get("cache_read_input_tokens", 0))


# ---- data --------------------------------------------------------------------------------------------------

def load(path):
    rows = [json.loads(l) for l in Path(path).expanduser().read_text().splitlines() if l]
    return sorted(rows, key=lambda r: r["ts"])


def _trim(s, n=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def from_event(e):
    d, actor = e.get("data") or {}, e.get("actor") or {}
    ref = d.get("run_id") or (f"{d['repo']}#{d['number']}" if d.get("number") else "") or d.get("session") or e.get("correlationid") or ""
    kind = "status" if e["type"].startswith("thread.") else "event"
    text = d.get("done") if kind == "status" else d.get("reason") or d.get("title") or d.get("gate") or ""
    return dict(ts=e["time"][:19] + "Z", kind=kind, type=e["type"], actor=_trim(actor.get("id") or e.get("source"), 40),
                repo=_trim(d.get("repo"), 40), ref=_trim(ref, 60), status=_trim(d.get("status") or d.get("state"), 30),
                text=_trim(text))


def cmd_export(a):
    token = os.environ.get("CHARGEHAND_EVENTS_TOKEN") or Path(a.token_file).read_text().strip()
    url = (os.environ.get("CHARGEHAND_EVENTS_URL") or os.environ.get("CHARGEHAND_URL") or "http://127.0.0.1:4300").rstrip("/")

    def get(after):
        req = urllib.request.Request(f"{url}/v1/events?after={after}&limit=500", headers={"Authorization": f"Bearer {token}"})
        return json.load(urllib.request.urlopen(req, timeout=30))

    lo, hi = 0, 1 << 31  # the API echoes `after` as last_seq, so find the tail: the largest `after` that still returns events
    while hi - lo > 500:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if get(mid)["events"] else (lo, mid)
    last = lo
    evs = []
    for after in range(max(0, last - 500 * a.pages), last, 500):
        evs += get(after)["events"]
    keep = [e for e in evs if not e["type"].startswith("claude.tool.")][-a.events:]
    tools = [e for e in evs if e["type"].startswith("claude.tool.") and e["seq"] >= keep[0]["seq"]]
    random.Random(1).shuffle(tools)
    rows = [from_event(e) for e in keep + tools[: len(keep) // 6]]
    reports = []
    for p in sorted(Path(a.reports_dir).expanduser().glob("*.ndjson")):
        for line in p.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                reports.append(dict(ts=ts_iso(int(r["at"]) // 1000), kind="report", type="report." + r.get("k", "fyi"),
                                 actor=_trim(r.get("a"), 40), repo="", ref=_trim(r.get("child"), 60), status="",
                                 text=_trim(r.get("line"))))
    rows = sorted(rows + sorted(reports, key=lambda r: r["ts"])[-a.reports:], key=lambda r: r["ts"])
    Path(a.out).parent.mkdir(exist_ok=True)
    Path(a.out).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    print(f"{len(rows)} records -> {a.out}  kinds {dict(Counter(r['kind'] for r in rows))}  "
          f"types {len({r['type'] for r in rows})}  (private: runs/ is git-ignored)")


# ---- commands ----------------------------------------------------------------------------------------------

def ctok_count(text):
    from ctok import token_count
    return token_count(text, "4.8")


def cmd_tokens(a):
    rows, qs = load(a.data), None
    qs = questions(rows)
    print(f"{len(rows)} records, {len(qs)} questions; counts are ctok v4.8 (offline copy of Claude's tokenizer)")
    print(f"  legend (fixed prefix, cacheable): {ctok_count(LEGEND)} tokens")
    base = None
    for e in ENCODINGS:
        t = [ctok_count(render(e, rows, q["fields"])[1]) for q in qs]
        m = sum(t) / len(t)
        base = base or m
        print(f"  {e:11s} data mean {m:8.0f}  total {sum(t):8d}  ({m / base:5.1%} of json)")


def claude(a, system, user, model):
    cmd = [a.claude, "-p", "--model", model, "--system-prompt", system, "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence", "--output-format", "json"]
    p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=300)
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"is_error": True, "result": (p.stdout + p.stderr)[-500:]}


def judge(a, q, answer):
    sysm = ('You check whether an answer states every listed fact. Reply with exactly {"covered": N}, N the number '
            "of listed facts the answer states in the right order. Use only the answer and the facts.")
    out = claude(a, sysm, f"Facts, in order: {json.dumps(q['facts'])}\n\nAnswer: {json.dumps(answer)}", "haiku")
    try:
        return json.loads(re.search(r"\{.*\}", out.get("result") or "", re.S).group(0))["covered"] == len(q["facts"])
    except (AttributeError, KeyError, ValueError, TypeError):
        return False


def call(a, rows, enc, q, passno):
    system, data = render(enc, rows, q["fields"])
    user = f"{data}\n\nQuestion: {q['text']}"
    t0 = time.time()
    out = claude(a, system, user, a.model)
    u = out.get("usage") or {}
    answer = parse(out.get("result"))
    ok = score(q, answer)
    if ok is None:
        ok = judge(a, q, answer) if answer is not None else False
    raw = sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return dict(q=q["id"], kind=q["kind"], enc=enc, passno=passno, models=sorted(out.get("modelUsage") or {}), ok=bool(ok),
                answer=answer, truth=q["truth"], error=out.get("result") if out.get("is_error") else None,
                raw=raw, billed=billed(u), sys_tokens=ctok_count(system), cost=out.get("total_cost_usd", 0),
                secs=round(time.time() - t0, 1))


def gateway_call(a, rows, enc, q, passno):
    system, data = render(enc, rows, q["fields"])
    body = json.dumps({"model": a.model, "messages": [{"role": "system", "content": system},
                       {"role": "user", "content": f"{data}\n\nQuestion: {q['text']}"}]}).encode()
    req = urllib.request.Request(os.environ["BIFROST_URL"].rstrip("/") + "/v1/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + os.environ["BIFROST_API_KEY"], "Content-Type": "application/json"})
    out = json.load(urllib.request.urlopen(req, timeout=300))
    answer = parse(out["choices"][0]["message"]["content"])
    ok = score(q, answer)
    n = out["usage"]["prompt_tokens"]
    return dict(q=q["id"], kind=q["kind"], enc=enc, passno=passno, models=[a.model], ok=bool(ok), answer=answer,
                truth=q["truth"], error=None, raw=n, billed=n, sys_tokens=ctok_count(system), cost=0, secs=0)


def cmd_run(a):
    if a.gateway and not (os.environ.get("BIFROST_URL") and os.environ.get("BIFROST_API_KEY")):
        sys.exit("gateway: BIFROST_URL / BIFROST_API_KEY not set; skipped (no key, no run)")
    rows = load(a.data)
    qs = questions(rows)
    jobs = [(rows, e, q, p) for p in range(a.passes) for q in qs for e in a.encodings]
    if a.dry_run:
        print(f"{len(jobs)} calls ({len(qs)} questions x {len(a.encodings)} encodings x {a.passes} passes)")
        return
    RUNS.mkdir(exist_ok=True)
    path = RUNS / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{a.model.replace('/', '_')}.jsonl"
    fn = (lambda *j: gateway_call(a, *j)) if a.gateway else (lambda *j: call(a, *j))
    with ThreadPoolExecutor(a.jobs) as pool, path.open("w") as f:
        for i, rec in enumerate(pool.map(lambda j: fn(*j), jobs), 1):
            f.write(json.dumps(rec) + "\n")
            f.flush()
            print(f"[{i}/{len(jobs)}] {rec['q']} {rec['enc']:10s} {'ok' if rec['ok'] else 'MISS'}"
                  f"{'  error: ' + str(rec['error'])[:80] if rec['error'] else ''}", file=sys.stderr)
    print(path)
    report([path], write=False)


def summarize(recs):
    """Per (model, encoding): accuracy per pass, mean raw/billed/steady tokens."""
    out = {}
    for model in sorted({r["model"] for r in recs}):
        for e in ENCODINGS:
            rs = [r for r in recs if r["model"] == model and r["enc"] == e]
            if not rs:
                continue
            passes = {}
            for r in rs:
                passes.setdefault(r["passno"], []).append(r["ok"])
            accs = [sum(v) / len(v) for v in passes.values()]
            n = len(rs)
            out[(model, e)] = dict(
                n=n, acc=sum(accs) / len(accs), lo=min(accs), hi=max(accs), spread=max(accs) - min(accs),
                raw=sum(r["raw"] for r in rs) / n, billed=sum(r["billed"] for r in rs) / n,
                steady=sum(max(0, r["raw"] - r["sys_tokens"]) + CACHE_READ * r["sys_tokens"] for r in rs) / n,
                cost=sum(r["cost"] or 0 for r in rs),
                kinds={k: (sum(r["ok"] for r in rs if r["kind"] == k), sum(1 for r in rs if r["kind"] == k))
                       for k in ("count", "lookup", "list", "summary")})
    return out


def verdict(s):
    models = sorted({m for m, _ in s})
    stop = [m for m in models if ("json" in {e for mm, e in s if mm == m}) and (m, "dense") in s
            and s[(m, "dense")]["acc"] < s[(m, "json")]["acc"] - 0.05]
    works = bool(models) and all((m, "view+dense") in s and (m, "json") in s
                                 and s[(m, "view+dense")]["acc"] >= s[(m, "json")]["acc"] - s[(m, "json")]["spread"]
                                 and s[(m, "view+dense")]["billed"] <= 0.40 * s[(m, "json")]["billed"] for m in models)
    if len(stop) >= 2:
        return "stop hit", f"dense lost more than 5 points against json on {', '.join(stop)}"
    if works:
        return "check passed", "view+dense is within json's own spread and at or under 40% of its billed tokens on every model"
    return "check not met, stop not hit", f"dense lost more than 5 points on {len(stop)} model(s) (stop needs 2)"


def report(paths, write):
    recs = []
    for p in map(Path, paths):
        model = p.stem.split("-", 1)[1]
        recs += [dict(json.loads(l), model=model) for l in p.read_text().splitlines() if l]
    s = summarize(recs)
    lines = ["| Model | Encoding | Correct (mean of passes) | Spread between passes | Raw input tokens | Billed token-equivalents | % of json billed | If the system prefix is cache-read | count | lookup | list | summary |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (m, e), x in s.items():
        j = s.get((m, "json"))
        k = x["kinds"]
        lines.append(f"| {m} | {e} | {x['acc']:.1%} | {x['spread']:.1%} | {x['raw']:,.0f} | {x['billed']:,.0f} | "
                     f"{x['billed'] / j['billed']:.0%} | {x['steady']:,.0f} | " + " | ".join(f"{k[c][0]}/{k[c][1]}" for c in k) + " |")
    v, why = verdict(s)
    lines += ["", f"Calls: {len(recs)}, errors {sum(1 for r in recs if r['error'])}, cost ${sum(r['cost'] or 0 for r in recs):.2f} (subscription, API-price equivalent).",
              f"Models seen: {', '.join(sorted({m for r in recs for m in r['models']}))}.", "", f"Verdict: {v}. {why}."]
    text = "\n".join(lines) + "\n"
    print(text)
    if write:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"{datetime.now(timezone.utc):%Y-%m-%d}-summary.md"
        out.write_text(text)
        print(out)


# ---- selftest ------------------------------------------------------------------------------------------------

def fixture(n=40, seed=3):
    rnd = random.Random(seed)
    types = ["run.started", "run.finished", "pr.merged", "step.recorded", "weird|type"]
    t = ts_epoch("2026-12-01T00:00:00Z")
    rows = []
    for i in range(n):
        t += rnd.randint(0, 90)
        rows.append(dict(ts=ts_iso(t), kind=rnd.choice(list(KINDS)), type=rnd.choice(types), actor=rnd.choice(["a1", "a2", ""]),
                         repo=rnd.choice(["lab", "homelab", ""]), ref=f"r{rnd.randint(1, 9)}",
                         status=rnd.choice(["ok", "failed", ""]),
                         text=rnd.choice(["", "plain", "has | bar", "line\nbreak", "back\\slash \\|", "ünï — 日本", "#t0=1 cols=x"])))
    return rows


def cmd_selftest(a):
    rows = fixture()
    for e in ENCODINGS:
        for fields in (FIELDS, ["type"], ["ts", "type", "status"], ["ref", "status"], ["kind", "actor"]):
            system, data = render(e, rows, fields)
            want = project(rows, fields) if e in ("view", "view+dense") else rows
            got = json.loads(data) if e in ("json", "view") else dec_dense(data)
            assert got == want, f"{e} {fields}: round trip differs"
    qs = questions(rows)
    assert {q["kind"] for q in qs} >= {"count", "lookup", "list"}, "question kinds missing"
    for q in qs:  # a question's true answer must be derivable from its own view
        view = project(rows, q["fields"])
        assert all(f in view[0] for f in q["fields"])
    c = next(q for q in qs if q["kind"] == "count")
    assert score(c, c["truth"]) and not score(c, c["truth"] + 1)
    lk = next(q for q in qs if q["kind"] == "lookup")
    assert score(lk, lk["truth"]) and not score(lk, "zzz-nothing")
    ls = next(q for q in qs if q["kind"] == "list")
    assert score(ls, list(reversed(ls["truth"]))) and not score(ls, [])
    assert parse('x {"answer": 3} y') == 3 and parse("no json") is None
    assert billed({"input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}) == 10 + 125 + 50
    fake = []
    for m, accs in (("m1", [1.0, 1.0, 0.9]), ("m2", [1.0, 0.9, 1.0])):
        for e, tok in (("json", 1000), ("view", 400), ("dense", 500), ("view+dense", 300)):
            for p in range(3):
                for i in range(10):
                    fake.append(dict(model=m, enc=e, passno=p, kind="count", ok=i / 10 < accs[p], raw=tok, billed=tok,
                                     sys_tokens=50, cost=0, error=None, models=[m]))
    assert verdict(summarize(fake))[0] == "check passed", verdict(summarize(fake))
    bad = [dict(r, ok=r["ok"] and r["enc"] != "dense") for r in fake]
    assert verdict(summarize(bad))[0] == "stop hit"
    print("selftest ok: every encoding round-trips on the fixture, questions, scoring, billing and verdict logic pass")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    x = sub.add_parser("export")
    x.add_argument("--out", required=True)
    x.add_argument("--events", type=int, default=70, help="newest non-tool events kept (a sixth as many tool events are added)")
    x.add_argument("--reports", type=int, default=50, help="newest wheelhouse report lines kept")
    x.add_argument("--pages", type=int, default=60, help="event pages of 500 read from the newest back")
    x.add_argument("--token-file", default="/run/chargehand/claude-events-key")
    x.add_argument("--reports-dir", default="~/.wheelhouse/reports")
    t = sub.add_parser("tokens")
    t.add_argument("--data", required=True)
    r = sub.add_parser("run")
    r.add_argument("--data", required=True)
    r.add_argument("--model", default="haiku")
    r.add_argument("--encodings", nargs="+", default=ENCODINGS, choices=ENCODINGS)
    r.add_argument("--passes", type=int, default=3)
    r.add_argument("--jobs", type=int, default=4)
    r.add_argument("--claude", default="claude")
    r.add_argument("--gateway", action="store_true", help="OpenAI-style call through Bifrost (BIFROST_URL, BIFROST_API_KEY)")
    r.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("runs", nargs="+")
    p.add_argument("--write", action="store_true")
    a = ap.parse_args()
    {"selftest": cmd_selftest, "export": cmd_export, "tokens": cmd_tokens, "run": cmd_run,
     "report": lambda a: report(a.runs, a.write)}[a.cmd](a)


if __name__ == "__main__":
    main()
