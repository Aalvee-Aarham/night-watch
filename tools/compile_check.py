#!/usr/bin/env python3
"""Deterministic sanity checks on one compiled rule (issue #2, part 2). Standard library only.

    check(text, compiled) -> list of warnings ([] = nothing suspicious)

Each check targets an LLM failure seen in practice: dropped or invented numbers, gt/gte mix-ups,
altered quoted strings, a wrong outcome, a lost `not`/`is_missing`/`contains_any`/`not_in`,
non-keyword facts and too-deep nesting. Candidates to port to api/src/compiler.rs.

    python3 tools/compile_check.py tests/rules_corpus.jsonl               # 0 warnings on `expected`
    python3 tools/compile_check.py --mutations tests/rules_corpus.jsonl   # catch rate on planted mistakes
"""
import json
import re
import sys

from compile_eval import KEYWORDS, MAX_DEPTH, OPS, depth, groups, jtype, leaves

# Numbers a keyword's own definition says (Rule Language §2), so the text may say them without a value.
IMPLIED = {"f.small_card_10m": {100}, "f.dev_big_60m": {10000}}
ENUMS = {"LOGIN", "DEVICE_CHANGE", "SIM_SWAP", "PASSWORD_RESET", "BENEFICIARY_ADD", "TRANSFER",
         "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN", "ANALYST_VERDICT",
         "NPSB", "BEFTN", "RTGS", "INTERNAL", "STUDENT", "SALARIED", "BUSINESS", "ELDERLY",
         "EXPAT_FAMILY", "GENERAL", "18-25", "26-35", "36-45", "46-59", "60+", "ONLINE", "POS",
         "FRAUD", "LEGIT"}
DECISION_WORDS = {"approve": "APPROVE", "hold": "HOLD", "decline": "DECLINE"}
REASON_WORDS = {"as an account takeover": "ACCOUNT_TAKEOVER", "as mule activity": "MULE_ACTIVITY",
                "as a social engineering scam": "SOCIAL_ENGINEERING_SCAM", "as card testing": "CARD_TESTING",
                "as a dormant reactivation": "DORMANT_REACTIVATION", "with no fraud reason": "NONE"}
UNIT = r"(?:\s+(?:Taka|minutes?|times?|days?|ago))*"
NUM = r"(?<![\w-])-?\d+(?!\w)"


def op_phrase(op, n):
    n = re.escape(str(n))
    return {"gte": rf"at least {n}(?!\d)|(?<![\w-]){n}{UNIT}\s+or more",
            "lte": rf"no more than {n}(?!\d)|(?<![\w-]){n}{UNIT}\s+or less",
            "gt": rf"(?<!no )more than {n}(?!\d)",
            "lt": rf"less than {n}(?!\d)"}.get(op)


def values(when):
    for lf in leaves(when):
        v = lf.get("value")
        yield from (v if isinstance(v, list) else [v])


def check(text, compiled):
    w = []
    if not isinstance(compiled, dict):
        return ["compiled rule is not an object"]
    t = text.replace("’", "'").replace("“", '"').replace("”", '"')
    when, then, stop = compiled.get("when"), compiled.get("then") or {}, compiled.get("stop")
    lf = list(leaves(when))
    gs = list(groups(when))
    vals = list(values(when))
    ints = {v for v in vals if jtype(v) == "int"}
    strs = [v for v in vals if isinstance(v, str)]

    # 1. Numbers: every number in the text is a value, a window/name number, an implied constant or
    #    part of a string value (age bands); and every numeric value is said in the text.
    quoted = re.findall(r'"([^"]*)"', t)
    bare = re.sub(r'"[^"]*"', " ", t)
    said = {int(x) for x in re.findall(NUM, bare)}
    names = " ".join(str(x.get("fact")) for x in lf)
    implied = set().union(*(IMPLIED.get(x.get("fact"), set()) for x in lf)) if lf else set()
    for n in sorted(said):
        if n in ints or n in implied or re.search(rf"(?<!\d){n}(?!\d)", names):
            continue
        if any(re.search(rf"(?<!\d){n}(?!\d)", s) for s in strs):
            continue
        w.append(f"number {n} in the text is not in the rule")
    for n in sorted(ints - said):
        w.append(f"value {n} is not said in the text")

    # 2. Quoted strings appear exactly; unquoted string values must be published enums.
    for q in quoted:
        if q not in strs:
            w.append(f'quoted "{q}" is not a value in the rule')
    for s in strs:
        if s not in quoted and s not in ENUMS:
            w.append(f'string value "{s}" is neither quoted in the text nor an enum')

    # 3. Comparison words match the operator for each numeric leaf.
    for x in lf:
        pat = op_phrase(x.get("op"), x.get("value"))
        if pat and jtype(x.get("value")) == "int" and not re.search(pat, bare):
            w.append(f"{x.get('fact')} {x.get('op')} {x.get('value')}: the text does not say it that way")

    # 4. Outcome words.
    dec = {DECISION_WORDS[m.lower()] for m in re.findall(r"\b(approve|hold|decline) it\b", t, re.I)}
    if dec != {then.get("decision")}:
        w.append(f"decision {then.get('decision')} but the text says {sorted(dec) or 'none'}")
    rea = {code for phrase, code in REASON_WORDS.items() if phrase in t}
    if rea != {then.get("reason")}:
        w.append(f"reason {then.get('reason')} but the text says {sorted(rea) or 'none'}")
    if ("freeze the account" in t) != bool(then.get("freeze")):
        w.append(f"freeze {then.get('freeze')} does not match the text")
    if then.get("freeze") and then.get("decision") != "DECLINE":
        w.append("freeze on a rule that does not DECLINE")
    st = {True for _ in re.findall(r"don't check any further rules", t, re.I)} | \
         {False for _ in re.findall(r"keep checking the rest", t, re.I)}
    if st != {stop}:
        w.append(f"stop {stop} but the text says {sorted(st) or 'nothing'}")

    # 5. Phrase counts that must equal node counts (Rule Language §1.7 wording is fixed).
    ops = [x.get("op") for x in lf]
    counts = [
        ("it is not the case that", len(re.findall(r"it is not the case that", t, re.I)), sum("not" in g for g in gs), "not"),
        ("is missing or null", t.count("is missing or null"), ops.count("is_missing"), "is_missing"),
        ("ignoring case", t.count("ignoring case"), ops.count("contains_any"), "contains_any"),
        ("none of", len(re.findall(r"\bnone of\b", t)), ops.count("not_in"), "not_in"),
        ("one of these/an empty list", len(re.findall(r"(?<!any )\bone of (?:these|an empty list of values)", t)), ops.count("in"), "in"),
        ("is not equal to / something other than", len(re.findall(r"is not equal to|something other than", t)), ops.count("neq"), "neq"),
        ("empty list", t.count("empty list"),
         sum(1 for x in lf if x.get("value") == [] and x.get("op") in ("in", "not_in", "contains_any"))
         + sum(1 for g in gs if g.get("all") == [] or g.get("any") == []), "empty lists/groups"),
    ]
    for phrase, n_text, n_tree, what in counts:
        if n_text != n_tree:
            w.append(f'"{phrase}" said {n_text}x but the rule has {n_tree} {what}')

    # 6. Shape.
    for x in lf:
        f = x.get("fact")
        if f not in KEYWORDS and not str(f).startswith("unknown."):
            w.append(f"fact {f!r} is not a keyword" + (" (unlisted event fields may really be present)"
                                                        if str(f).startswith("event.") else ""))
        if x.get("op") not in OPS:
            w.append(f"unknown op {x.get('op')!r}")
        if jtype(x.get("value")) == "float":
            w.append(f"float value {x.get('value')} (every number is whole)")
    if depth(when) > MAX_DEPTH:
        w.append(f"nesting {depth(when)} > {MAX_DEPTH}")
    return w


# ---- Mutation self-test: plant typical LLM mistakes into every expected rule ---------------
def _swap(op):
    return {"gte": "gt", "gt": "gte", "lte": "lt", "lt": "lte"}.get(op)


def _first(c, pred):
    for x in leaves(c):
        if pred(x):
            return x
    return None


def _mutants(e):
    """Yield (kind, mutated rule) for each mistake that applies to rule e."""
    import copy
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: _swap(x["op"]) and jtype(x["value"]) == "int")
    if x:
        x["op"] = _swap(x["op"])
        yield "gt/gte or lt/lte swapped", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: jtype(x["value"]) == "int")
    if x:
        x["value"] += 1
        yield "number changed", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: jtype(x["value"]) == "int")
    if x:
        x["value"] = float(x["value"])
        yield "integer sent as float", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: re.search(r"_\d+m", x["fact"]) and x["fact"] in KEYWORDS)
    if x:
        n = int(re.search(r"_(\d+)m", x["fact"]).group(1))
        alt = [k for k in KEYWORDS if k != x["fact"] and re.search(r"_\d+m", k)
               and k.split("_")[0] == x["fact"].split("_")[0]]
        if alt:
            x["fact"] = alt[0]
            yield "wrong window keyword" + (" (same window)" if f"_{n}m" in alt[0] else ""), m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: x["op"] == "neq")
    if x:
        x["op"] = "eq"
        x_copy = dict(x)
        x.clear()
        x["not"] = x_copy
        yield "neq written as not(eq)", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: x["op"] == "not_in")
    if x:
        x["op"] = "in"
        x_copy = dict(x)
        x.clear()
        x["not"] = x_copy
        yield "not_in written as not(in)", m
    m = copy.deepcopy(e)
    g = next((g for g in groups(m["when"]) if "not" in g), None)
    if g:
        child = g.pop("not")
        g.update(child)
        yield "not dropped", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: x["op"] == "is_missing")
    if x:
        x["op"], x["value"] = "eq", None
        yield "is_missing written as eq null", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: isinstance(x["value"], str) and x["value"] not in ENUMS)
    if x:
        x["value"] = x["value"].lower() if x["value"] != x["value"].lower() else x["value"].upper()
        if x["value"] != _first(e["when"], lambda y: isinstance(y["value"], str) and y["value"] not in ENUMS)["value"]:
            yield "quoted string case changed", m
    for kind, field, new in (("decision changed", "decision", None), ("reason changed", "reason", None)):
        m = copy.deepcopy(e)
        cur = m["then"][field]
        pool = list(DECISION_WORDS.values()) if field == "decision" else list(REASON_WORDS.values())
        m["then"][field] = pool[(pool.index(cur) + 1) % len(pool)]
        yield kind, m
    m = copy.deepcopy(e)
    m["then"]["freeze"] = not m["then"]["freeze"]
    yield "freeze flipped", m
    m = copy.deepcopy(e)
    m["stop"] = not m["stop"]
    yield "stop flipped", m
    m = copy.deepcopy(e)
    x = _first(m["when"], lambda x: x["fact"] in KEYWORDS and x["fact"].startswith("f."))
    if x:
        x["fact"] = "event.customer.risk_score"
        yield "unlisted event.* fact invented", m


def mutation_report(path):
    from collections import Counter
    caught, total = Counter(), Counter()
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    for row in rows:
        for kind, m in _mutants(row["expected"]):
            total[kind] += 1
            caught[kind] += bool(check(row["text"], m))
    print("| planted mistake | caught |\n|---|---|")
    for kind in sorted(total, key=lambda k: caught[k] / total[k]):
        print(f"| {kind} | {caught[kind]}/{total[kind]} ({100 * caught[kind] / total[kind]:.0f}%) |")
    print(f"| **all** | {sum(caught.values())}/{sum(total.values())} "
          f"({100 * sum(caught.values()) / sum(total.values()):.0f}%) |")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--mutations":
        mutation_report(sys.argv[2])
        return 0
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    total = 0
    with open(sys.argv[1], encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if line.strip():
                row = json.loads(line)
                for msg in check(row["text"], row["expected"]):
                    total += 1
                    print(f"line {n}: {msg}")
    print(f"{total} warnings")
    return 1 if total else 0


if __name__ == "__main__":
    # Windows consoles default to cp1252, which cannot print the Bangla in rule texts.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
