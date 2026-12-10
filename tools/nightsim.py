#!/usr/bin/env python3
"""Replay Night Watch nights against a /decide server and diff every response like the grader (issue #1).

    py -3 tools/nightsim.py --url http://127.0.0.1:18080 problem_set/Night_Watch_Night_0.json tests/nights/*.json
    py -3 tools/nightsim.py --lint tests/nights/*.json        # check the night files themselves, no server

Night format = problem_set/Night_Watch_Night_0.json. Deliveries with "wave": "seq" are sent one at a time;
"wave": "ooo" deliveries sharing a "block" are sent concurrently, in the order of waves[block].order (the ooo
waves, by index) or else in listed order, spread over at most --stagger-ms. Optional extra keys per delivery:
  raw              literal request body (string), sent instead of "event" (MALFORMED_JSON tests)
  delay_ms         sleep before sending it (before the whole block for ooo)
  min_latency_ms   lower latency bound (gap-timeout waits)
  max_latency_ms   upper latency bound; default 2000 (issue #1 Part C: anything slower is a bug), but 8000 for
                   gap waits and SESSION_START / RULES_UPDATE (rule compiling counts toward 8 s, RL §1.8)
  why              spec citation; ignored here
Compared: status, then error (error bodies) or decision, reason_codes, matched_rules, actions, balance_after
(missing = null) and each expected facts key (missing = null). explanation is never compared. Values are
compared as canonical JSON, so 5 != 5.0 and true != 1.
"""
import argparse
import glob
import json
import random
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

FIELDS = ("decision", "reason_codes", "matched_rules", "actions", "balance_after")
HTTP_TIMEOUT = 9  # grader allows 8 s; wait a bit longer so a slow reply is reported as latency, not a hang


def canon(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def seq_of(d):
    ev = d.get("event")
    return ev.get("seq") if isinstance(ev, dict) else None


def steps(night):
    """Delivery indexes grouped into send steps: each seq delivery alone, each ooo block together."""
    ooo = [w for w in night.get("waves", []) if w.get("kind") == "ooo"]
    out, blocks = [], {}
    for i, d in enumerate(night["deliveries"]):
        if d.get("wave") != "ooo":
            out.append([i])
            continue
        b = d.get("block", 0)
        if b not in blocks:
            blocks[b] = []
            out.append(blocks[b])
        blocks[b].append(i)
    for b, idx in blocks.items():
        order = ooo[b].get("order") if isinstance(b, int) and b < len(ooo) else None
        if order:
            rank = {s: n for n, s in reversed(list(enumerate(order)))}
            idx.sort(key=lambda i: rank.get(seq_of(night["deliveries"][i]), len(order)))
    return out


def send(url, tag, d, sidmap):
    if "raw" in d:
        data = d["raw"].encode()
    else:
        ev = dict(d["event"])
        if isinstance(ev.get("session_id"), str):
            ev["session_id"] = sidmap[ev["session_id"]]
        data = json.dumps(ev, ensure_ascii=False).encode()
    req = urllib.request.Request(url.rstrip("/") + "/decide", data=data, method="POST",
                                 headers={"Content-Type": "application/json", "X-Nightsim-Delivery": tag})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # timeout, refused, reset: every check on this event fails
        status, raw = None, repr(e).encode()
    ms = (time.perf_counter() - t0) * 1000
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    return status, body, raw, ms


def slow_ok(d):
    """Gap waits and rule compiles (RL §1.8: compiling counts toward the 8 s) may take up to 8 s."""
    ev = d.get("event") if isinstance(d.get("event"), dict) else {}
    return "min_latency_ms" in d or ev.get("type") in ("SESSION_START", "RULES_UPDATE")


def diff(d, status, body, raw, ms):
    out = []
    if status != d["status"]:
        out.append(("status", d["status"], status))
    exp = d["body"]
    if not isinstance(body, dict):
        out.append(("body", "a JSON object", raw[:160].decode(errors="replace")))
    elif "error" in exp:
        if canon(body.get("error")) != canon(exp["error"]):
            out.append(("error", exp["error"], body.get("error")))
    else:
        for f in FIELDS:
            if canon(exp.get(f)) != canon(body.get(f)):
                out.append((f, exp.get(f), body.get(f)))
        facts = body.get("facts") if isinstance(body.get("facts"), dict) else {}
        for k, v in (exp.get("facts") or {}).items():
            if canon(v) != canon(facts.get(k)):
                out.append(("facts." + k, v, facts.get(k)))
    lo = d.get("min_latency_ms", 0)
    hi = d.get("max_latency_ms", 8000 if slow_ok(d) else 2000)
    if not lo <= ms <= hi:
        out.append(("latency_ms", f"{lo}..{hi}", round(ms)))
    return out


def run_night(url, path, night, stagger_ms):
    name = night.get("night", path)
    dels = night["deliveries"]
    # fresh session ids every run so a live server can be replayed against; one per original id (isolation)
    sids = {d["event"]["session_id"] for d in dels
            if isinstance(d.get("event"), dict) and isinstance(d["event"].get("session_id"), str)}
    sidmap = {s: f"{s}-{uuid.uuid4().hex[:12]}" for s in sids}
    res = {}
    for step in steps(night):
        time.sleep(dels[step[0]].get("delay_ms", 0) / 1000)
        if len(step) == 1:
            res[step[0]] = send(url, f"{name}#{step[0]}", dels[step[0]], sidmap)
            continue
        offsets = sorted(random.uniform(0, stagger_ms) for _ in step)

        def go(i, off):
            time.sleep(off / 1000)
            return send(url, f"{name}#{i}", dels[i], sidmap)

        with ThreadPoolExecutor(len(step)) as ex:
            futs = [(i, ex.submit(go, i, off)) for i, off in zip(step, offsets)]
        for i, f in futs:
            res[i] = f.result()
    lines, lat = [], []
    for i, d in enumerate(dels):
        if i not in res:
            continue
        status, body, raw, ms = res[i]
        if not slow_ok(d):  # gap waits and compiles are excluded from p50/p99
            lat.append(ms)
        for field, e, g in diff(d, status, body, raw, ms):
            lines.append(f"  seq {seq_of(d)} (delivery {i}) {field}: expected {canon(e)} got {canon(g)}")
    return name, lines, lat


def lint(night):
    """Problems inside a night file: duplicates that expect different answers, ts order, missing 'why'."""
    dels, probs = night["deliveries"], []
    first, accepted = {}, {}
    wants_why = any("why" in d for d in dels)
    for i in [i for step in steps(night) for i in step]:
        d = dels[i]
        if wants_why and "why" not in d:
            probs.append(f"delivery {i}: no 'why'")
        ev = d.get("event")
        if not isinstance(ev, dict) or d["status"] == 400:
            continue
        key = (ev.get("session_id"), ev.get("seq"))
        strip = {k: v for k, v in d["body"].items() if k != "explanation"}
        if key not in first:
            if d["body"].get("error") == "PAYLOAD_MISMATCH":
                probs.append(f"delivery {i}: PAYLOAD_MISMATCH but seq {key[1]} was never accepted")
            if d["status"] == 409:  # STALE_SEQ: not stored
                continue
            first[key] = (canon(ev), d["status"], canon(strip))
            accepted.setdefault(key[0], []).append(ev)
        elif canon(ev) == first[key][0]:
            if (d["status"], canon(strip)) != first[key][1:]:
                probs.append(f"delivery {i}: duplicate of seq {key[1]} expects a different answer")
        elif d["body"].get("error") != "PAYLOAD_MISMATCH":
            probs.append(f"delivery {i}: seq {key[1]} with a new payload should expect PAYLOAD_MISMATCH")
    for sid, evs in accepted.items():
        evs.sort(key=lambda e: e.get("seq"))
        for a, b in zip(evs, evs[1:]):
            if not a["ts"] < b["ts"]:  # same +06:00 format, so string order is time order
                probs.append(f"session {sid}: ts of seq {b['seq']} is not after seq {a['seq']}")
        for e in evs:
            if e.get("received_at", e["ts"]) < e["ts"]:
                probs.append(f"session {sid}: seq {e['seq']} received_at is before ts")
    return probs


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:18080")
    ap.add_argument("--parallel", type=int, default=1, help="nights run at once")
    ap.add_argument("--stagger-ms", type=float, default=100, help="max spread of the sends in one ooo block")
    ap.add_argument("--lint", action="store_true", help="only check the night files")
    ap.add_argument("nights", nargs="+")
    a = ap.parse_args(argv)
    paths = [p for pat in a.nights for p in (sorted(glob.glob(pat)) or [pat])]  # PowerShell does not expand *
    nights = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            nights.append((p, json.load(f)))

    if a.lint:
        bad = 0
        for p, n in nights:
            probs = lint(n)
            bad += bool(probs)
            print(("FAIL " if probs else "OK   ") + p + "".join("\n  " + x for x in probs))
        return 1 if bad else 0

    failed, lat = 0, []
    with ThreadPoolExecutor(max(1, a.parallel)) as ex:
        futs = [ex.submit(run_night, a.url, p, n, a.stagger_ms) for p, n in nights]
        for f in futs:
            name, lines, l = f.result()
            lat += l
            failed += bool(lines)
            print(("FAIL " if lines else "PASS ") + name + "".join("\n" + x for x in lines), flush=True)
    print(f"{len(nights) - failed}/{len(nights)} nights passed; /decide p50 {pct(lat, .5):.0f} ms, "
          f"p99 {pct(lat, .99):.0f} ms, max {max(lat, default=0):.0f} ms over {len(lat)} requests (gap waits excluded)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
