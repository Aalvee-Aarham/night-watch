#!/usr/bin/env python3
"""Mutation fuzzer: take ONE valid request, mutate every field and the body itself, report how the API reacts.
Stdlib only, $0, no LLM. Finds 5xx, non-JSON errors, slow responses, and inconsistent status codes.

  py -3 scripts/fuzz.py --url http://localhost:18080/demo/items --method POST --body '{"name":"pen","qty":3}'
  options: --limit-ms 2000 (flag slower responses)   --show-all (print every case, not just the summary)

Read the summary against SPEC.md: every 'missing'/'wrong type' row should have the spec's validation status.
"""
import argparse
import copy
import json
import sys
import time
import urllib.error
import urllib.request

VALUES = {
    "null": None, "empty_str": "", "space_str": "   ", "num_as_str": "5", "int": 5, "float": 5.5,
    "float_whole": 5.0, "zero": 0, "negative": -1, "max_i64": 2**63 - 1, "over_i64": 2**64, "huge_float": 1e308,
    "true": True, "false": False, "empty_list": [], "list": [1], "empty_obj": {}, "long_str": "A" * 10000,
    "unicode": "😀 مرحبا ‮ é́", "quotes": "\"'<>\\", "newline": "a\nb\tc", "sql": "' OR 1=1--",
}


def paths(obj, pre=()):
    """Yield key paths of top-level and nested object fields."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield pre + (k,)
            if isinstance(v, dict):
                yield from paths(v, pre + (k,))


def mutate(body, path, value, delete=False):
    b = copy.deepcopy(body)
    cur = b
    for k in path[:-1]:
        cur = cur[k]
    if delete:
        del cur[path[-1]]
    else:
        cur[path[-1]] = value
    return b


def send(url, method, raw, ctype="application/json"):
    req = urllib.request.Request(url, data=raw, method=method, headers={"Content-Type": ctype} if raw is not None else {})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, ct, data = r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        status, ct, data = e.code, e.headers.get("Content-Type", ""), e.read()
    except Exception as e:  # connection reset / timeout = the server broke
        return 0, "", f"{type(e).__name__}: {e}".encode(), (time.perf_counter() - t) * 1000
    return status, ct, data, (time.perf_counter() - t) * 1000


def main():
    p = argparse.ArgumentParser()
    # Full endpoint URL in one arg: Git Bash rewrites a bare "/path" argument into "C:/Program Files/Git/path".
    p.add_argument("--url", required=True, help="full endpoint URL, e.g. http://localhost:18080/items")
    p.add_argument("--method", default="POST")
    p.add_argument("--body", required=True, help="a VALID JSON body from the spec")
    p.add_argument("--limit-ms", type=float, default=2000)
    p.add_argument("--show-all", action="store_true")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows console is cp1252
    url, body = a.url.replace("//localhost", "//127.0.0.1"), json.loads(a.body)  # Windows tries ::1 first: +2s

    cases = [("body", "valid", json.dumps(body).encode(), "application/json")]
    for path in paths(body):
        name = ".".join(path)
        cases.append((name, "missing", json.dumps(mutate(body, path, None, delete=True)).encode(), "application/json"))
        for vname, v in VALUES.items():
            cases.append((name, vname, json.dumps(mutate(body, path, v)).encode(), "application/json"))
    cases += [
        ("body", "empty", b"", "application/json"), ("body", "broken_json", b'{"a":', "application/json"),
        ("body", "null", b"null", "application/json"), ("body", "array", b"[]", "application/json"),
        ("body", "empty_obj", b"{}", "application/json"), ("body", "text_plain", json.dumps(body).encode(), "text/plain"),
        ("body", "no_ctype", json.dumps(body).encode(), ""), ("body", "extra_field", json.dumps({**body, "zzz_extra": 1}).encode(), "application/json"),
        ("body", "dup_key", (json.dumps(body)[:-1] + ', "zzz":1, "zzz":2}').encode() if body else b"{}", "application/json"),
        ("body", "2MB", json.dumps({**body, "zzz_pad": "x" * 2_000_000}).encode(), "application/json"),
    ]

    problems, summary = [], {}
    for field, kind, raw, ctype in cases:
        status, ct, data, ms = send(url, a.method, raw, ctype)
        summary.setdefault(field, []).append(f"{kind}={status}")
        bad = []
        if status == 0 or status >= 500:
            bad.append("SERVER ERROR/CRASH")
        if status >= 400 and data and "json" not in ct.lower():
            bad.append(f"non-JSON error ({ct or 'no content-type'})")
        if ms > a.limit_ms:
            bad.append(f"slow {ms:.0f}ms")
        if bad or a.show_all:
            snippet = data[:120].decode("utf-8", "replace").replace("\n", " ")
            (problems if bad else []).append(f"{field}:{kind} -> {status} {', '.join(bad)} | {snippet}")
            if a.show_all and not bad:
                print(f"   {field}:{kind} -> {status} {ms:.0f}ms | {snippet}")

    print(f"== {a.method} {url}: {len(cases)} cases")
    for field, rows in summary.items():
        print(f"  {field}: {' '.join(rows)}")
    print(f"== PROBLEMS ({len(problems)})" if problems else "== no 5xx / non-JSON errors / slow responses")
    for line in problems:
        print("  " + line)
    status, *_ = send(url, a.method, json.dumps(body).encode())
    print(f"== valid request after the barrage -> {status}")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
