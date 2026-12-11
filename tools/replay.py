"""Replay a Night file (official format) against the service and diff every graded field.
usage: py -3 tools/replay.py --url http://127.0.0.1:18080 problem_set/Night_Watch_Night_0.json [more.json]
"""
import argparse, json, sys, threading, time, uuid, urllib.request, urllib.error

sys.stdout.reconfigure(encoding="utf-8")
GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"]


def post_raw(url, raw):
    """Send a body verbatim (malformed-JSON / not-an-object cases)."""
    data = raw.encode() if isinstance(raw, str) else raw
    req = urllib.request.Request(url + "/decide", data=data, headers={"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read()), time.time() - t
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body), time.time() - t
        except Exception:
            return e.code, body.decode(errors="replace"), time.time() - t


def post(url, ev):
    data = json.dumps(ev).encode()
    req = urllib.request.Request(url + "/decide", data=data, headers={"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read()), time.time() - t
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body), time.time() - t
        except Exception:
            return e.code, body.decode(errors="replace"), time.time() - t


def diff(exp_status, exp, got_status, got):
    out = []
    if exp_status != got_status:
        out.append(f"status exp {exp_status} got {got_status} body {got}")
        return out
    if not isinstance(got, dict):
        return [f"non-JSON body {got!r}"]
    if "error" in exp:
        if exp.get("error") != got.get("error"):
            out.append(f"error exp {exp.get('error')} got {got.get('error')}")
        return out
    for f in GRADED:
        if exp.get(f) != got.get(f):
            out.append(f"{f}: exp {exp.get(f)} got {got.get(f)}")
    ef, gf = exp.get("facts") or {}, got.get("facts") or {}
    for k, v in ef.items():
        if gf.get(k) != v:
            out.append(f"facts.{k}: exp {v!r} got {gf.get(k)!r}")
    return out


def run(url, path, sid=None, part=None):
    night = json.load(open(path, encoding="utf-8"))
    sid = sid or f"T-{uuid.uuid4().hex[:8]}"
    dels = night["deliveries"]
    if part:
        a, b = map(int, part.split(":"))
        dels = dels[a:b]
    blocks = {}
    for i, d in enumerate(dels):
        if d.get("raw") is not None:
            continue  # raw bodies are posted verbatim, nothing to tag
        # The night file's own session_id is meaningful (e.g. "S-GHOST" must stay unknown),
        # so keep it and namespace it with this run's id to keep parallel replays apart.
        d["event"]["session_id"] = f"{sid}:{d['event'].get('session_id', '')}"
        if d.get("wave") == "ooo":
            blocks.setdefault(d.get("block", 0), []).append(d)
    orders = [w.get("order") for w in night.get("waves", []) if w.get("kind") == "ooo"]
    fails, done_blocks, results = [], set(), {}
    for d in dels:
        if d.get("wave") != "ooo":
            s, b, dt = post_raw(url, d["raw"]) if d.get("raw") is not None else post(url, d["event"])
            results[id(d)] = (s, b, dt)
        else:
            blk = d.get("block", 0)
            if blk in done_blocks:
                continue
            done_blocks.add(blk)
            group = blocks[blk]
            order = (orders[blk] if blk < len(orders) and orders[blk] else [g["event"]["seq"] for g in group])
            by_seq = {}
            for g in group:
                by_seq.setdefault(g["event"]["seq"], []).append(g)
            seqd = [g for s in order for g in by_seq.get(s, [])]
            ths = []
            for g in seqd:
                th = threading.Thread(target=lambda g=g: results.__setitem__(id(g), post(url, g["event"])))
                th.start(); ths.append(th); time.sleep(0.05)
            for th in ths:
                th.join()
    for d in dels:
        s, b, dt = results[id(d)]
        ev = d.get("event") or {}
        label = f"  seq {ev.get('seq', '?')} {ev.get('type', 'RAW')}"
        for p in diff(d["status"], d["body"], s, b):
            fails.append(f"{label}: {p}")
        if dt > 7.5:
            fails.append(f"{label}: slow {dt:.1f}s")
    print(("PASS " if not fails else "FAIL ") + path + f" ({len(dels)} deliveries)")
    for f in fails:
        print(f)
    return not fails


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:18080")
    ap.add_argument("--sid")
    ap.add_argument("--part", help="delivery slice a:b")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    ok = all([run(a.url.replace("localhost", "127.0.0.1"), f, a.sid, a.part) for f in a.files])
    sys.exit(0 if ok else 1)
