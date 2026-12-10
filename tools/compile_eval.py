#!/usr/bin/env python3
"""Night Watch compile-accuracy harness (issue #2). Standard library only.

  python3 tools/compile_eval.py --url http://127.0.0.1:18080 tests/rules_corpus.jsonl
  python3 tools/compile_eval.py --lint tests/rules_corpus.jsonl      # corpus only, no HTTP
  python3 tools/compile_eval.py --selftest tests/rules_corpus.jsonl  # harness checks itself
  python3 tools/compile_eval.py --sample 40 --seed 1 --sleep 25 tests/rules_corpus.jsonl  # quota-aware

Each corpus text is POSTed to /debug/compile {"text": ...}, which answers {"when","then","stop"}.
Two scores:
  strict    exact canonical JSON (sorted keys): did the compiler follow the spoken grouping?
  semantic  strict after flattening all-in-all / any-in-any, unwrapping one-child groups and sorting
            group children. This is what scores marks: group order has no effect on a decision.
Never normalized (they change results): not vs neq, not_in vs not(in), gt vs gte, 1 vs true vs 1.0.
Facts outside the keyword table are all "UNKNOWN" (they read as missing), except an unlisted event.*
path, which stays a mismatch: unlisted event fields may really be present on an event.
"""
import argparse
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---- Keyword table (Rule Language §2) -> value type ------------------------------------------
FEATURES = {f: "int" for f in """
f.agents_90m f.bills_20m f.card_30m f.card_cnt_5m f.card_count_10m f.card_max_120m f.card_max_30m
f.card_txn_15m f.cash_count_60m f.cash_max_45m f.cashouts_10m f.cp_senders_30m f.cust_amt_60m
f.dev_big_60m f.dev_fail_30m f.dev_people_60m f.devices_60m f.failed_25m
f.failed_logins_20m f.failed_logins_30m f.failed_logins_45m f.failed_logins_60m
f.mins_since_device_change f.mins_since_fail f.mins_since_login f.mins_since_out
f.mins_since_reset f.mins_since_sim_swap f.out_cnt_60m
f.out_count_10m f.out_count_15m f.out_count_20m f.out_count_25m f.out_count_30m
f.out_new_sum_90m f.out_sum_30m_inc f.out_sum_15m f.out_sum_30m f.out_sum_60m f.out_sum_90m
f.payers_60m f.senders_15m f.senders_to_cp_60m f.small_card_10m f.tr_max_60m""".split()}
FEATURES.update({f: "str" for f in "f.last_memo f.last_out_memo f.last_reset_method f.new_device".split()})

BUILTINS = {
    "account.balance": "int", "txn.hour": "int", "txn.geo_is_home": "bool",
    "txn.amount_pct_of_monthly_avg": "int", "counterparty.is_new": "bool",
    "counterparty.first_seen_days": "int", "counterparty.confirmed_fraud": "bool",
    "counterparty.mins_since_beneficiary_add": "int",
}

EVENT_FIELDS = {f: "str" for f in """
event.type event.account_id event.customer.id event.customer.segment event.customer.age_band
event.customer.home_geo event.geo event.device_id event.rail event.memo
event.counterparty.account_id event.counterparty.bank event.counterparty.name
event.counterparty.first_seen event.agent_id event.card_id event.merchant.id
event.merchant.category event.merchant.country event.entry_mode event.biller_category
event.source event.source_country event.old_device_id event.new_device_id event.method
event.beneficiary.account_id event.beneficiary.bank event.beneficiary.name event.verdict
event.session_id event.ts event.received_at""".split()}
EVENT_FIELDS.update({f: "int" for f in """event.amount event.customer.account_age_days
event.customer.last_active_days event.customer.avg_monthly_out event.ref_seq event.seq""".split()})
EVENT_FIELDS["event.success"] = "bool"

KEYWORDS = {**FEATURES, **BUILTINS, **EVENT_FIELDS}
OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE"}
# Event fields the issue names explicitly: these need >= 3 mentions like features and built-ins.
EVENT_REQUIRED = ["event.amount", "event.rail", "event.memo", "event.customer.segment",
                  "event.customer.age_band", "event.merchant.country", "event.entry_mode", "event.type"]
TAGS_REQUIRED = ["official", "nested", "depth2", "depth3", "depth4", "depth5", "not", "neq",
                 "neq_vs_not", "in", "not_in", "contains_any", "is_missing", "bangla", "empty_in",
                 "empty_all", "type_named", "negative", "bignum", "unknown", "outcome_first",
                 "outcome_last", "two_sentences", "stop_phrase", "default", "freeze", "enum"]
MAX_DEPTH = 5


def dumps(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def jtype(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    return "null" if v is None else type(v).__name__


# ---- Tree walking ---------------------------------------------------------------------------
def leaves(c):
    if isinstance(c, dict):
        if "fact" in c:
            yield c
        elif "not" in c:
            yield from leaves(c["not"])
        else:
            for k in ("all", "any"):
                for x in c.get(k) or []:
                    yield from leaves(x)


def depth(c):
    """Levels including the leaf: a leaf is 1, all[leaf] is 2."""
    if not isinstance(c, dict) or "fact" in c:
        return 1
    if "not" in c:
        return 1 + depth(c["not"])
    kids = c.get("all", c.get("any")) or []
    return 1 + max((depth(x) for x in kids), default=0)


def groups(c):
    if isinstance(c, dict) and "fact" not in c:
        yield c
        for x in ([c["not"]] if "not" in c else c.get("all", c.get("any")) or []):
            yield from groups(x)


# ---- Canonical form -------------------------------------------------------------------------
def norm_cond(c, semantic):
    if not isinstance(c, dict):
        return c
    if "fact" in c:
        out = dict(c)
        f = out.get("fact")
        if not (isinstance(f, str) and (f in KEYWORDS or f.startswith("event."))):
            out["fact"] = "UNKNOWN"
        if out.get("op") == "is_missing":
            out.pop("value", None)
        return out
    if set(c) == {"not"}:
        return {"not": norm_cond(c["not"], semantic)}
    for k in ("all", "any"):
        if set(c) == {k} and isinstance(c[k], list):
            kids = [norm_cond(x, semantic) for x in c[k]]
            if semantic:
                flat = []
                for x in kids:
                    flat.extend(x[k] if isinstance(x, dict) and set(x) == {k} else [x])
                if len(flat) == 1:
                    return flat[0]
                kids = sorted(flat, key=dumps)
            return {k: kids}
    return c  # unknown shape: compared raw, so it shows up as a mismatch


def norm_rule(r, semantic):
    if not isinstance(r, dict):
        return r
    out = {k: v for k, v in r.items() if k != "id"}
    out["when"] = norm_cond(r.get("when"), semantic)
    then = r.get("then")
    if isinstance(then, dict):
        then = dict(then)
        then.setdefault("freeze", False)
        out["then"] = then
    return out


def first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: {dumps(a)} vs {dumps(b)}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k}: {'missing in expected' if k not in a else 'missing in got'}"
            d = first_diff(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} items vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    return None if a == b else f"{path}: {dumps(a)} vs {dumps(b)}"


# ---- Corpus loading and lint ----------------------------------------------------------------
def load(path):
    rows, errors = [], []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"line {n}: bad JSON: {e}")
                continue
            row["_line"] = n
            rows.append(row)
    return rows, errors


def lint_cond(c, tags, where, errs):
    if not isinstance(c, dict):
        return errs.append(f"{where}: condition is not an object")
    if "fact" in c:
        if set(c) != {"fact", "op", "value"}:
            errs.append(f"{where}: leaf keys {sorted(c)}")
        f, op, v = c.get("fact"), c.get("op"), c.get("value")
        if op not in OPS:
            return errs.append(f"{where}: unknown op {op!r}")
        if f not in KEYWORDS:
            if not str(f).startswith("unknown."):
                errs.append(f"{where}: fact {f!r} is not a keyword (use unknown.* for undefined things)")
            if "unknown" not in tags:
                errs.append(f"{where}: unknown fact but no 'unknown' tag")
        ft = KEYWORDS.get(f)
        typed_ok = "type_named" in tags
        if op == "is_missing":
            if v is not None:
                errs.append(f"{where}: is_missing value must be null")
        elif op in ("gt", "gte", "lt", "lte"):
            if jtype(v) != "int":
                errs.append(f"{where}: {op} needs an integer, got {dumps(v)}")
            if ft and ft != "int":
                errs.append(f"{where}: {op} on non-numeric fact {f}")
        elif op in ("eq", "neq"):
            if jtype(v) not in ("int", "str", "bool", "null"):
                errs.append(f"{where}: {op} value {dumps(v)}")
            elif ft and jtype(v) != ft and not typed_ok:
                errs.append(f"{where}: {f} is {ft} but value {dumps(v)} (tag type_named if on purpose)")
        elif op in ("in", "not_in"):
            if not isinstance(v, list):
                errs.append(f"{where}: {op} needs a list")
            elif ft and any(jtype(x) != ft for x in v) and not typed_ok:
                errs.append(f"{where}: {op} list has elements that are not {ft}")
        elif op == "contains_any":
            if not isinstance(v, list) or any(jtype(x) != "str" for x in v):
                errs.append(f"{where}: contains_any needs a list of strings")
            if ft and ft != "str":
                errs.append(f"{where}: contains_any on non-string fact {f}")
        if jtype(v) == "float" or (isinstance(v, list) and any(jtype(x) == "float" for x in v)):
            errs.append(f"{where}: float value (every number is whole)")
        return
    if set(c) == {"not"}:
        return lint_cond(c["not"], tags, where + ".not", errs)
    for k in ("all", "any"):
        if set(c) == {k} and isinstance(c[k], list):
            for i, x in enumerate(c[k]):
                lint_cond(x, tags, f"{where}.{k}[{i}]", errs)
            return
    errs.append(f"{where}: not a condition: {dumps(c)[:80]}")


def lint(rows):
    errs = []
    seen = {}
    for r in rows:
        w = f"line {r['_line']}"
        if set(r) - {"_line"} != {"text", "expected", "tags"}:
            errs.append(f"{w}: keys must be text, expected, tags")
            continue
        if not isinstance(r["text"], str) or not r["text"].strip():
            errs.append(f"{w}: empty text")
        if r["text"] in seen:
            errs.append(f"{w}: duplicate text (line {seen[r['text']]})")
        seen[r["text"]] = r["_line"]
        tags = r["tags"] if isinstance(r["tags"], list) else []
        e = r["expected"]
        if not isinstance(e, dict) or set(e) != {"when", "then", "stop"}:
            errs.append(f"{w}: expected must have exactly when, then, stop")
            continue
        lint_cond(e["when"], tags, f"{w} when", errs)
        if depth(e["when"]) > MAX_DEPTH:
            errs.append(f"{w}: nesting {depth(e['when'])} > {MAX_DEPTH}")
        t = e["then"]
        if not isinstance(t, dict) or set(t) != {"decision", "reason", "freeze"}:
            errs.append(f"{w}: then must have exactly decision, reason, freeze")
            continue
        if t["decision"] not in DECISIONS or t["reason"] not in REASONS:
            errs.append(f"{w}: bad decision/reason {t['decision']}/{t['reason']}")
        if not isinstance(t["freeze"], bool) or (t["freeze"] and t["decision"] != "DECLINE"):
            errs.append(f"{w}: freeze must be a boolean and true only on DECLINE")
        if not isinstance(e["stop"], bool):
            errs.append(f"{w}: stop must be a boolean")
    return errs


def coverage(rows):
    facts, ops, tags = Counter(), Counter(), Counter()
    for r in rows:
        for lf in leaves(r["expected"]["when"]):
            facts[lf["fact"]] += 1
            ops[lf["op"]] += 1
        tags.update(r["tags"])
    gaps = []
    for k in list(FEATURES) + list(BUILTINS) + EVENT_REQUIRED:
        if facts[k] < 3:
            gaps.append(f"keyword {k}: {facts[k]}")
    for op in sorted(OPS):
        if ops[op] < 3:
            gaps.append(f"op {op}: {ops[op]}")
    for t in TAGS_REQUIRED:
        if tags[t] < 3:
            gaps.append(f"tag {t}: {tags[t]}")
    unused = sorted(k for k in EVENT_FIELDS if facts[k] == 0)
    return facts, ops, tags, gaps, unused


# ---- Quota-aware sampling (issue #5) --------------------------------------------------------
PRIORITY_TAGS = ["include_flag", "window_collision", "unknown", "not", "neq", "neq_vs_not", "empty_in",
                 "empty_all", "empty_any", "empty_not_in", "empty_contains", "type_named", "nested"]


def template_key(t):
    """Mirrors compiler.rs: texts with the same key reuse one LLM compilation."""
    return re.sub(r"-?\d+", "#", re.sub(r'"[^"]*"', '"$S"', t))


def sample(rows, n, seed, prompt=""):
    """n rows: every tag once, 3 per priority tag, holdout first, no prompt examples or template twins."""
    pool = list(rows)
    random.Random(seed).shuffle(pool)
    pool.sort(key=lambda r: "holdout" not in r["tags"])
    seen = {template_key(r["text"]) for r in rows if r["text"] in prompt}
    uniq = []
    for r in pool:
        k = template_key(r["text"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    picked = []
    count = Counter(t for r in rows for t in r["tags"])
    wants = [(t, 3) for t in PRIORITY_TAGS] + [(t, 1) for t in sorted(count, key=lambda t: (count[t], t))]
    for tag, k in wants:
        for r in uniq:
            if len(picked) >= n or sum(tag in p["tags"] for p in picked) >= k:
                break
            if tag in r["tags"] and r not in picked:
                picked.append(r)
    picked += [r for r in uniq if r not in picked][:max(0, n - len(picked))]
    return picked


# ---- Running against the server -------------------------------------------------------------
def post(url, text, timeout):
    req = urllib.request.Request(url.rstrip("/") + "/debug/compile",
                                 data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # timeout, refused, reset
        return None, f"{type(e).__name__}: {e}", time.perf_counter() - t0
    dt = time.perf_counter() - t0
    try:
        return status, json.loads(raw), dt
    except ValueError:
        return status, raw.decode("utf-8", "replace")[:300], dt


def evaluate(rows, url, timeout, check=None, sleep=0.0):
    results = []
    for i, r in enumerate(rows, 1):
        if sleep and i > 1:
            time.sleep(sleep)
        status, got, dt = post(url, r["text"], timeout)
        exp = r["expected"]
        ok_http = status == 200 and isinstance(got, dict)
        strict = ok_http and dumps(norm_rule(exp, False)) == dumps(norm_rule(got, False))
        semantic = ok_http and dumps(norm_rule(exp, True)) == dumps(norm_rule(got, True))
        res = {"row": r, "status": status, "got": got, "latency": dt,
               "strict": strict, "semantic": semantic}
        if not semantic:
            res["diff"] = (first_diff(norm_rule(exp, True), norm_rule(got, True))
                           if ok_http else f"HTTP {status}")
            if check and ok_http:
                res["flags"] = check(r["text"], got)
        results.append(res)
        print(f"{i}/{len(rows)} line {r.get('_line')} {'ok' if semantic else 'MISS'} {status} {dt:.1f}s",
              file=sys.stderr, flush=True)
    return results


def pct(a, n):
    return f"{100 * a / n:.1f}%" if n else "-"


def report(results, url):
    n = len(results)
    lat = sorted(r["latency"] for r in results)
    q = lambda p: lat[min(n - 1, int(p * n))] if n else 0  # noqa: E731
    gate = [r for r in results if "ambiguous" not in r["row"]["tags"]]
    out = [
        "## Compile accuracy report", "",
        f"Server `{url}` · {n} rules · {time.strftime('%Y-%m-%d %H:%M %z')}", "",
        "| | strict | semantic |", "|---|---|---|",
        f"| all lines | {pct(sum(r['strict'] for r in results), n)} | "
        f"{pct(sum(r['semantic'] for r in results), n)} |",
        f"| excluding `ambiguous` (gate) | {pct(sum(r['strict'] for r in gate), len(gate))} | "
        f"{pct(sum(r['semantic'] for r in gate), len(gate))} |", "",
        f"Latency: p50 {q(0.5):.2f}s · p95 {q(0.95):.2f}s · max {lat[-1] if lat else 0:.2f}s "
        f"(limit 8 s per request, compile included). "
        f"HTTP errors: {sum(1 for r in results if r['status'] != 200)}.", "",
        "### Per tag", "", "| tag | n | strict | semantic |", "|---|---|---|---|",
    ]
    by = defaultdict(list)
    for r in results:
        for t in r["row"]["tags"]:
            by[t].append(r)
    for t in sorted(by, key=lambda t: (sum(x["semantic"] for x in by[t]) / len(by[t]), t)):
        rs = by[t]
        out.append(f"| {t} | {len(rs)} | {pct(sum(x['strict'] for x in rs), len(rs))} | "
                   f"{pct(sum(x['semantic'] for x in rs), len(rs))} |")
    bad = [r for r in results if not r["semantic"]]
    out += ["", f"### Mismatches ({len(bad)})", ""]
    for r in bad:
        row = r["row"]
        out += [f"**line {row['_line']}** `{' '.join(row['tags'])}`", "",
                f"> {row['text']}", "",
                f"- first difference (semantic form): `{r['diff']}`",
                f"- checker flags: {'; '.join(r.get('flags') or []) or 'none'}",
                "", "```json", "expected: " + dumps(row["expected"]),
                "got:      " + (dumps(r["got"]) if not isinstance(r["got"], str) else r["got"]),
                "```", ""]
    strict_only = [r for r in results if r["semantic"] and not r["strict"]]
    if strict_only:
        out += [f"### Same meaning, different grouping ({len(strict_only)}, not marks)", ""]
        out += [f"- line {r['row']['_line']}" for r in strict_only]
    return "\n".join(out) + "\n"


# ---- Self-test: a stub server answering from the corpus, with planted faults ----------------
def selftest(rows):
    answers = {r["text"]: json.loads(json.dumps(r["expected"])) for r in rows}
    texts = [r["text"] for r in rows]
    wrong_op = texts[0]
    answers[wrong_op]["when"] = json.loads(dumps(answers[wrong_op]["when"]).replace('"lte"', '"lt"', 1))
    no_freeze = next(r["text"] for r in rows if not r["expected"]["then"]["freeze"])
    answers[no_freeze]["then"].pop("freeze")
    answers[no_freeze]["id"] = "R-X"
    regroup = next(r["text"] for r in rows if r["text"] not in (wrong_op, no_freeze)
                   and "all" in r["expected"]["when"])
    answers[regroup]["when"] = {"all": [answers[regroup]["when"]]}
    answers[regroup]["when"]["all"][0]["all"].reverse()
    float_txt = next(r["text"] for r in rows if r["text"] not in (wrong_op, no_freeze, regroup)
                     and '"value": 1' in json.dumps(r["expected"]))
    answers[float_txt] = json.loads(json.dumps(answers[float_txt]).replace('"value": 1', '"value": 1.0', 1))
    unknown = next(r for r in rows if "unknown" in r["tags"])
    answers[unknown["text"]] = json.loads(dumps(unknown["expected"]).replace('"unknown.', '"unknown.other_', 1))
    missing = texts[-1]
    del answers[missing]

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            ans = answers.get(body.get("text"))
            data = dumps(ans if ans is not None else {"error": "COMPILATION_FAILED"}).encode()
            self.send_response(200 if ans is not None else 422)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        from compile_check import check
    except ImportError:
        check = None
    res = evaluate(rows, f"http://127.0.0.1:{srv.server_port}", 5, check)
    srv.shutdown()
    by = {r["row"]["text"]: r for r in res}
    expect = {wrong_op: (False, False), no_freeze: (True, True), regroup: (False, True),
              float_txt: (False, False), unknown["text"]: (True, True), missing: (False, False)}
    fails = [f"{t[:60]}…: got strict/semantic {by[t]['strict']}/{by[t]['semantic']}, want {w}"
             for t, w in expect.items() if (by[t]["strict"], by[t]["semantic"]) != w]
    others = [r for r in res if r["row"]["text"] not in expect and not r["strict"]]
    fails += [f"untouched line {r['row']['_line']} failed: {r.get('diff')}" for r in others]
    rep = report(res, "selftest")
    assert "### Mismatches (3)" in rep, "report should list exactly 3 mismatches"
    for f in fails:
        print("SELFTEST FAIL:", f)
    print("selftest:", "OK" if not fails else f"{len(fails)} failures",
          f"({len(rows)} lines, 6 planted cases)")
    return not fails


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpus")
    ap.add_argument("--url", default="http://127.0.0.1:18080")
    ap.add_argument("--lint", action="store_true", help="validate the corpus and coverage only")
    ap.add_argument("--selftest", action="store_true", help="run against a built-in stub server")
    ap.add_argument("--tag", action="append", help="only lines with this tag (repeatable)")
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--sample", type=int, help="stratified sample of N lines (spares the LLM quota)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--lines", help="only these corpus line numbers, e.g. 4,17,90")
    ap.add_argument("--sleep", type=float, default=0.0, help="seconds between requests (rate limits)")
    ap.add_argument("--out", help="also write the markdown report here")
    a = ap.parse_args()

    rows, errs = load(a.corpus)
    errs += lint(rows)
    for e in errs:
        print("LINT:", e)
    if a.lint:
        facts, ops, tags, gaps, unused = coverage(rows)
        print(f"{len(rows)} lines · {sum(facts.values())} leaves · {len(facts)} distinct facts")
        print("ops:", ", ".join(f"{k} {v}" for k, v in sorted(ops.items())))
        print("tags:", ", ".join(f"{k} {v}" for k, v in sorted(tags.items())))
        for g in gaps:
            print("GAP (<3):", g)
        if unused:
            print("info, event fields never used:", " ".join(unused))
        print("lint:", "OK" if not errs and not gaps else f"{len(errs)} errors, {len(gaps)} gaps")
        return 1 if errs or gaps else 0
    if errs:
        return 2
    if a.selftest:
        return 0 if selftest(rows) else 1
    if a.tag:
        rows = [r for r in rows if set(a.tag) & set(r["tags"])]
    if a.lines:
        want = {int(x) for x in a.lines.split(",")}
        rows = [r for r in rows if r["_line"] in want]
    if a.sample:
        prompt = os.path.join(os.path.dirname(__file__), "..", "api", "src", "prompt.txt")
        with open(prompt, encoding="utf-8") as fh:
            rows = sample(rows, a.sample, a.seed, fh.read())
        print("sample lines:", ",".join(str(r["_line"]) for r in rows), file=sys.stderr, flush=True)
    try:
        from compile_check import check
    except ImportError:
        check = None
    res = evaluate(rows, a.url, a.timeout, check, a.sleep)
    rep = report(res, a.url)
    print(rep)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(rep)
    return 0 if all(r["semantic"] for r in res if "ambiguous" not in r["row"]["tags"]) else 1


if __name__ == "__main__":
    # Windows consoles default to cp1252, which cannot print the Bangla in rule texts.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, os.path.dirname(__file__))
    sys.exit(main())
