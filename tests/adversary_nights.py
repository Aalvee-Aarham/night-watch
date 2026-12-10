#!/usr/bin/env python3
"""Adversarial Night Watch checks (stdlib only). Prints only failed checks.

Spec references: PS = Night_Watch_Problem_Statement.pdf, RL = Night_Watch_Rule_Language.pdf.
Every expectation is quoted from the spec next to its check.
Run: py -3 tests/adversary_nights.py [--url https://host]   (default 127.0.0.1:18080)
"""
import argparse
import copy
import json
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

_ap = argparse.ArgumentParser(description="Adversarial Night Watch checks")
_ap.add_argument("--url", default="http://127.0.0.1:18080", help="base URL of the service")
URL = _ap.parse_args().url.rstrip("/").replace("localhost", "127.0.0.1") + "/decide"
NS = "2026-12-10T22:30:00+06:00"  # night_start
TS = "2026-12-10T23:00:00+06:00"
NEXT_DAY = "2026-12-11T00:00:00+06:00"
FAILS = []
COUNT = [0]

ACK = dict(decision="ACK", reason_codes=["NONE"], matched_rules=[], actions=[], balance_after=None)

# PS §7.3 / §8.4 / RL §1.2 rule texts, in the desk style of RL §1.7
MULE = "If the amount is 20000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."
CARD = "If the amount is 5000 Taka or more, decline it as card testing, and keep checking the rest."
OK = "If the amount is 1 Taka or more, approve it with no fraud reason, and keep checking the rest."
FREEZE = ("If the amount is 20000 Taka or more, decline it as an account takeover, freeze the account, "
          "and don't check any further rules.")
SE = ("If it is true that the analysts have confirmed the payee as a fraudster, decline it as a social "
      "engineering scam, and don't check any further rules.")


def post(obj=None, raw=None):
    data = raw if raw is not None else json.dumps(obj).encode()
    req = urllib.request.Request(URL, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            st, txt = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, txt = e.code, e.read()
    except Exception as e:  # server down / timeout
        return None, {"exception": repr(e)}, time.time() - t
    try:
        body = json.loads(txt)
    except Exception:
        body = {"_raw": txt.decode("utf-8", "replace")[:200]}
    return st, body, time.time() - t


def check(label, spec, res, status, **want):
    st, body, _ = res
    COUNT[0] += 1
    bad = []
    if st != status:
        bad.append(f"status expected {status} got {st}")
    for k, v in want.items():
        got = body.get(k) if isinstance(body, dict) else None
        if json.dumps(got, sort_keys=True) != json.dumps(v, sort_keys=True):
            bad.append(f"{k} expected {json.dumps(v)} got {json.dumps(got)}")
    if bad:
        FAILS.append((label, spec, bad, body))


def fact_check(label, spec, res, name, value):
    COUNT[0] += 1
    facts = res[1].get("facts") if isinstance(res[1], dict) else None
    got = facts.get(name) if isinstance(facts, dict) else None
    if json.dumps(got) != json.dumps(value):
        FAILS.append((label, spec, [f"facts[{name}] expected {json.dumps(value)} got {json.dumps(got)}"], res[1]))


def ev(sid, seq, typ, ts=TS, **f):
    e = {"session_id": sid, "seq": seq, "type": typ, "ts": ts, "received_at": ts}
    e.update(f)
    return e


def mod(e, path, value=None, delete=False):
    e = copy.deepcopy(e)
    d = e
    for k in path[:-1]:
        d = d[k]
    if delete:
        d.pop(path[-1])
    else:
        d[path[-1]] = value
    return e


def cust(cid="C-113"):
    # PS §7.5 customer block
    return {"id": cid, "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1460,
            "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Rajshahi"}


def xfer(sid, seq, amount, ts=TS, acct="A-113", cid="C-113", cp="X-771", rail="NPSB"):
    # PS §7.3 TRANSFER, §7.8 example
    return ev(sid, seq, "TRANSFER", ts, customer=cust(cid), account_id=acct, amount=amount, rail=rail,
              device_id="D-ff02", geo="Dhaka",
              counterparty={"account_id": cp, "bank": "Eastern Bank", "name": "Rakib Traders", "first_seen": None},
              memo="invest bonus")


def salary(sid, seq, amount, ts=TS, acct="A-113", cid="C-113"):
    return ev(sid, seq, "SALARY_CREDIT", ts, customer=cust(cid), account_id=acct, amount=amount, source="Employer Ltd")


def verdict(sid, seq, ref, v, ts=TS):
    return ev(sid, seq, "ANALYST_VERDICT", ts, ref_seq=ref, verdict=v)


def full(sid, seq, typ, ts=TS):
    """A fully valid event of each type (PS §7.3 field lists)."""
    if typ == "TRANSFER":
        return xfer(sid, seq, 100, ts)
    c = cust()
    body = {
        "LOGIN": dict(customer=c, device_id="D-ff02", geo="Dhaka", success=True),
        "SIM_SWAP": dict(customer=c),
        "DEVICE_CHANGE": dict(customer=c, old_device_id="D-1", new_device_id="D-2"),
        "PASSWORD_RESET": dict(customer=c, device_id="D-ff02", method="SMS_OTP"),
        "BENEFICIARY_ADD": dict(customer=c, beneficiary={"account_id": "A-114", "bank": "Sonali Bank", "name": "Karim"}),
        "BILL_PAY": dict(customer=c, account_id="A-113", amount=1200, biller_category="ELECTRICITY"),
        "CARD_TXN": dict(customer=c, account_id="A-113", amount=900, card_id="CARD-1", entry_mode="ONLINE",
                         merchant={"id": "M-1", "category": "GROCERY", "country": "BD"}),
        "MFS_CASHOUT": dict(customer=c, account_id="A-113", amount=500, agent_id="AG-7", geo="Rajshahi", memo="cash"),
        "REMITTANCE_IN": dict(customer=c, account_id="A-113", amount=700, source_country="UAE"),
        "SALARY_CREDIT": dict(customer=c, account_id="A-113", amount=25000, source="Employer Ltd"),
        "ANALYST_VERDICT": dict(ref_seq=2, verdict="FRAUD"),
        "SESSION_END": {},
    }[typ]
    return ev(sid, seq, typ, ts, **body)


def ruleset(*rules):
    """rules: dicts from R(). Default APPROVE/NONE (PS §10.2 step 4, RL §1.2)."""
    return {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": list(rules)}


def R(rid, prio, text, enabled=True):
    return {"id": rid, "priority": prio, "enabled": enabled, "text": text}


ACC1 = [{"account_id": "A-113", "customer_id": "C-113", "balance": 80000}]
ACC2 = ACC1 + [{"account_id": "A-114", "customer_id": "C-114", "balance": 5000}]


def start(sid, rs=None, accounts=None, cap=5):
    # PS §7.7 session configuration
    cfg = {"night_start": NS, "night_end": "2026-12-11T04:00:00+06:00", "hold_capacity_per_hour": cap,
           "gap_timeout_ms": 1500, "accounts": accounts or ACC1, "rules": rs or ruleset()}
    return post(ev(sid, 1, "SESSION_START", NS, config=cfg))


def fresh(rs=None, accounts=None, cap=5):
    sid = str(uuid.uuid4())
    res = start(sid, rs, accounts, cap)
    if res[0] != 200:
        FAILS.append(("SESSION_START setup", "PS §7.7/§8.1", [f"status {res[0]} {res[1]}"], res[1]))
    return sid


def gather(fn, items):
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(fn, items))


# ---------- 1. Envelope and per-type validation (PS §8.4, §7.2-7.6) ----------
# PS §8.4: 400 MALFORMED_JSON "The body is not valid JSON, or not a JSON object."
for label, raw in [("empty body", b""), ("broken JSON", b"{not json"), ("JSON array", b"[]"),
                   ("JSON string", b'"TRANSFER"')]:
    check(f"raw body: {label}", "PS §8.4 MALFORMED_JSON", post(raw=raw), 400, error="MALFORMED_JSON")

sid = fresh()
e = full(sid, 2, "TRANSFER")
envelope_cases = [
    ("session_id absent", mod(e, ["session_id"], delete=True), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("session_id null", mod(e, ["session_id"], None), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("session_id integer", mod(e, ["session_id"], 123), "INVALID_FIELD", "PS §7.2 session_id is a string"),
    ("seq absent", mod(e, ["seq"], delete=True), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("seq null", mod(e, ["seq"], None), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("seq string '2'", mod(e, ["seq"], "2"), "INVALID_FIELD", "PS §7.2 seq is an integer"),
    ("seq 0", mod(e, ["seq"], 0), "INVALID_FIELD", "PS §6 seq = 1...N"),
    ("seq -3", mod(e, ["seq"], -3), "INVALID_FIELD", "PS §6 seq = 1...N"),
    ("type unknown 'TRANSFERR'", mod(e, ["type"], "TRANSFERR"), "UNKNOWN_TYPE", "PS §8.4 UNKNOWN_TYPE"),
    ("type absent", mod(e, ["type"], delete=True), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("type null", mod(e, ["type"], None), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("ts absent", mod(e, ["ts"], delete=True), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("ts with space separator", mod(e, ["ts"], "2026-12-10 23:00:00+06:00"), "INVALID_FIELD",
     "PS §8.4 'a malformed timestamp'"),
    ("ts impossible date 02-30", mod(e, ["ts"], "2026-02-30T10:00:00+06:00"), "INVALID_FIELD",
     "PS §8.4 'an impossible value'"),
    ("ts as integer", mod(e, ["ts"], 1765000000), "INVALID_FIELD", "PS §7.2 timestamp type"),
    ("ts without offset (ASSUMPTION: PS §7.2 says always +06:00)", mod(e, ["ts"], "2026-12-10T23:00:00"),
     "INVALID_FIELD", "ASSUMPTION"),
    ("received_at absent", mod(e, ["received_at"], delete=True), "MISSING_FIELD", "PS §7.2 envelope field"),
    ("received_at null", mod(e, ["received_at"], None), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("amount absent", mod(e, ["amount"], delete=True), "MISSING_FIELD", "PS §7.3 every listed field required"),
    ("amount null", mod(e, ["amount"], None), "MISSING_FIELD", "PS §8.4 MISSING_FIELD"),
    ("amount 0", mod(e, ["amount"], 0), "INVALID_FIELD", "PS §7.4 'Positive whole Taka'"),
    ("amount -5", mod(e, ["amount"], -5), "INVALID_FIELD", "PS §7.4 'Positive whole Taka'"),
    ("amount 5.0", mod(e, ["amount"], 5.0), "INVALID_FIELD", "PS §8.4 'non-integer amount'"),
    ("amount '5000'", mod(e, ["amount"], "5000"), "INVALID_FIELD", "PS §8.4 'wrong type'"),
    ("amount true", mod(e, ["amount"], True), "INVALID_FIELD", "PS §8.4 'wrong type'"),
    ("rail SWIFT", mod(e, ["rail"], "SWIFT"), "INVALID_FIELD", "PS §8.4 'unknown rail'"),
    ("rail lower-case 'npsb'", mod(e, ["rail"], "npsb"), "INVALID_FIELD", "PS §8.2 'Enum values must match exactly'"),
    ("rail absent", mod(e, ["rail"], delete=True), "MISSING_FIELD", "PS §7.3 every listed field required"),
    ("account_id A-999 unknown", mod(e, ["account_id"], "A-999"), "UNKNOWN_ACCOUNT",
     "PS §8.4 UNKNOWN_ACCOUNT"),
    ("account_id absent", mod(e, ["account_id"], delete=True), "MISSING_FIELD", "PS §7.3"),
    ("customer absent", mod(e, ["customer"], delete=True), "MISSING_FIELD", "PS §7.3"),
    ("customer.segment 'VIP'", mod(e, ["customer", "segment"], "VIP"), "INVALID_FIELD", "PS §7.4 enum"),
    ("counterparty.first_seen key absent", mod(e, ["counterparty", "first_seen"], delete=True), "MISSING_FIELD",
     "PS §7.6 'The key itself is required'"),
    ("counterparty.first_seen '2026-02-30'", mod(e, ["counterparty", "first_seen"], "2026-02-30"),
     "INVALID_FIELD", "PS §7.6 date YYYY-MM-DD, PS §8.4 impossible value"),
    ("counterparty as string", mod(e, ["counterparty"], "X-771"), "INVALID_FIELD", "PS §8.4 wrong type"),
    ("memo integer", mod(e, ["memo"], 5), "INVALID_FIELD", "PS §7.4 memo is a string"),
    ("geo absent", mod(e, ["geo"], delete=True), "MISSING_FIELD", "PS §7.3 every listed field required"),
    ("device_id absent", mod(e, ["device_id"], delete=True), "MISSING_FIELD", "PS §7.3"),
]
for label, bad_event, code, spec in envelope_cases:
    s = fresh()
    check(f"TRANSFER {label}", spec, post(bad_event), 400, error=code)

# Each listed field of each type: absent or null -> MISSING_FIELD (PS §7.3, §8.4)
TYPE_KEYS = {
    "LOGIN": ["device_id", "geo", "success", "customer"],
    "SIM_SWAP": ["customer"],
    "DEVICE_CHANGE": ["old_device_id", "new_device_id"],
    "PASSWORD_RESET": ["device_id", "method"],
    "BENEFICIARY_ADD": ["beneficiary"],
    "BILL_PAY": ["account_id", "amount", "biller_category"],
    "CARD_TXN": ["account_id", "amount", "card_id", "merchant", "entry_mode"],
    "MFS_CASHOUT": ["account_id", "amount", "agent_id", "geo"],
    "REMITTANCE_IN": ["account_id", "amount", "source_country"],
    "SALARY_CREDIT": ["account_id", "amount", "source"],
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "TRANSFER": ["rail", "device_id", "geo", "counterparty"],
}
SPEC_REQ = "PS §7.3 'Every listed field is required'; PS §8.4 MISSING_FIELD"
for typ, keys in TYPE_KEYS.items():
    for k in keys:
        s = fresh()
        check(f"{typ} without {k}", SPEC_REQ, post(mod(full(s, 2, typ), [k], delete=True)), 400,
              error="MISSING_FIELD")
        s = fresh()
        check(f"{typ} {k}=null", SPEC_REQ, post(mod(full(s, 2, typ), [k], None)), 400, error="MISSING_FIELD")

# Enum / type checks on other event types
ENUM_CASES = [
    ("LOGIN", ["success"], "yes", "INVALID_FIELD", "PS §8.4 wrong type (boolean)"),
    ("CARD_TXN", ["entry_mode"], "CHIP", "INVALID_FIELD", "PS §7.4 enum ONLINE, POS"),
    ("CARD_TXN", ["amount"], 12.5, "INVALID_FIELD", "PS §8.4 non-integer amount"),
    ("ANALYST_VERDICT", ["verdict"], "MAYBE", "INVALID_FIELD", "PS §7.4 enum FRAUD, LEGIT"),
    ("ANALYST_VERDICT", ["verdict"], "fraud", "INVALID_FIELD", "PS §8.2 enum upper case"),
    ("ANALYST_VERDICT", ["ref_seq"], "3", "INVALID_FIELD", "PS §7.4 ref_seq integer"),
    ("BILL_PAY", ["amount"], 0, "INVALID_FIELD", "PS §7.4 'Positive whole Taka'"),
    ("SALARY_CREDIT", ["amount"], 0, "INVALID_FIELD", "PS §7.4 'Positive whole Taka'"),
    ("MFS_CASHOUT", ["amount"], "100", "INVALID_FIELD", "PS §8.4 wrong type"),
    ("TRANSFER", ["counterparty", "account_id"], None, "MISSING_FIELD", "PS §8.4 null is missing"),
    ("TRANSFER", ["memo"], 5, "INVALID_FIELD", "PS §7.4 memo is a string"),
    ("SALARY_CREDIT", ["account_id"], "A-999", "UNKNOWN_ACCOUNT", "PS §8.4 UNKNOWN_ACCOUNT"),
    ("MFS_CASHOUT", ["account_id"], "A-999", "UNKNOWN_ACCOUNT", "PS §8.4 UNKNOWN_ACCOUNT"),
    ("REMITTANCE_IN", ["account_id"], "A-999", "UNKNOWN_ACCOUNT", "PS §8.4 UNKNOWN_ACCOUNT"),
]
for typ, path, val, code, spec in ENUM_CASES:
    s = fresh()
    check(f"{typ} {'.'.join(path)}={val!r}", spec, post(mod(full(s, 2, typ), path, val)), 400, error=code)

# A rejected event takes no state and does not take its seq (PS §8.4, §8.4 note)
s = fresh()
check("invalid amount 0 first", "PS §8.4 invalid event changes no state", post(mod(xfer(s, 2, 100), ["amount"], 0)),
      400, error="INVALID_FIELD")
check("valid seq 2 after invalid", "PS §8.4 invalid event does not take its seq's turn; PS §10.1 no debit from invalid",
      post(xfer(s, 2, 100)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], actions=[],
      balance_after=79900)

# UNKNOWN_SESSION (PS §8.4) and SESSION_START validation
check("TRANSFER before any SESSION_START", "PS §8.4 UNKNOWN_SESSION: 'The session_id has had no SESSION_START.'",
      post(xfer(str(uuid.uuid4()), 1, 100)), 400, error="UNKNOWN_SESSION")
check("LOGIN before any SESSION_START", "PS §8.4 UNKNOWN_SESSION",
      post(full(str(uuid.uuid4()), 1, "LOGIN")), 400, error="UNKNOWN_SESSION")
check("SESSION_START without config", "PS §7.7/§7.3 config required; PS §8.4 MISSING_FIELD",
      post(ev(str(uuid.uuid4()), 1, "SESSION_START", NS)), 400, error="MISSING_FIELD")

# ---------- 2. Non-money events are ACK (PS §8.1, §8.2) ----------
s = fresh()
for seq, ev_obj, label in [
    (2, full(s, 2, "LOGIN"), "LOGIN"), (3, full(s, 3, "SIM_SWAP"), "SIM_SWAP"),
    (4, full(s, 4, "DEVICE_CHANGE"), "DEVICE_CHANGE"), (5, full(s, 5, "PASSWORD_RESET"), "PASSWORD_RESET"),
    (6, full(s, 6, "BENEFICIARY_ADD"), "BENEFICIARY_ADD"), (7, verdict(s, 7, 2, "FRAUD"), "verdict on non-money"),
    (8, ev(s, 8, "SESSION_END", TS), "SESSION_END"),
]:
    check(f"{label} seq {seq} is ACK", "PS §8.2 'For every non-money event, the correct response is ACK ... NONE'",
          post(ev_obj), 200, **ACK)

# ---------- 3. Duplicates, PAYLOAD_MISMATCH, rules change (PS §6, §8.4) ----------
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
hold = xfer(s, 2, 25000)
check("hold seq 2 first delivery", "PS §10.2 MULE rule applies to 25000", post(hold), 200,
      decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-MULE"], actions=[], balance_after=55000)
check("duplicate seq 2 same payload", "PS §6 'Answer a duplicate with exactly the response you gave that seq the first time'",
      post(hold), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-MULE"], actions=[],
      balance_after=55000)
check("seq 2 different amount", "PS §8.4 PAYLOAD_MISMATCH 'A seq you already have arrives with a different payload.'",
      post(xfer(s, 2, 26000)), 409, error="PAYLOAD_MISMATCH")

# Concurrency: 8 identical duplicates at once must all get the stored answer
s = fresh()
post(ev(s, 2, "LOGIN", TS, customer=cust(), device_id="D-ff02", geo="Dhaka", success=True))
dups = gather(lambda _: post(full(s, 2, "LOGIN")), range(8))
for i, d in enumerate(dups):
    check(f"concurrent duplicate #{i}", "PS §6 duplicate must repeat the first answer",
          d, 200, **ACK)

# Concurrency: two different payloads for the same new seq; exactly one wins
s = fresh()
pair = gather(lambda dev: post(ev(s, 2, "LOGIN", TS, customer=cust(), device_id=dev, geo="Dhaka", success=True)),
              ["D-AAA", "D-BBB"])
statuses = sorted(p[0] for p in pair)
COUNT[0] += 1
if statuses != [200, 409]:
    FAILS.append(("concurrent different payloads, same seq", "PS §8.4 PAYLOAD_MISMATCH",
                  [f"statuses expected [200, 409] got {statuses}"], [p[1] for p in pair]))
else:
    loser = [p for p in pair if p[0] == 409][0]
    check("concurrent loser error code", "PS §8.4 PAYLOAD_MISMATCH", loser, 409, error="PAYLOAD_MISMATCH")

# Duplicate of a processed seq after a RULES_UPDATE keeps the old answer (PS §6)
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
hold2 = xfer(s, 2, 25000)
post(hold2)
check("RULES_UPDATE removes the rule", "PS §9 RULES_UPDATE is a complete replacement; PS §8.2 ACK",
      post(ev(s, 3, "RULES_UPDATE", TS, rules=ruleset())), 200, **ACK)
check("duplicate after rules change", "PS §6 'even if the rules have changed since'",
      post(hold2), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-MULE"],
      balance_after=55000)
check("new event after rules change uses new rules", "PS §9 ruleset in force from the latest RULES_UPDATE",
      post(xfer(s, 4, 25000)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=30000)

# SESSION_START duplicates (PS §6, §8.4)
s = str(uuid.uuid4())
start(s)
check("SESSION_START duplicate, same payload", "PS §6 duplicate repeats stored answer", start(s), 200, **ACK)
check("SESSION_START duplicate, different payload",
      "PS §8.4 PAYLOAD_MISMATCH", start(s, accounts=[{"account_id": "A-113", "customer_id": "C-113", "balance": 1}]),
      409, error="PAYLOAD_MISMATCH")

# ---------- 4. Ordering and gap timeout (PS §6, §6.2, §8.4) ----------
# Out of order: seq 3 arrives before seq 2. Seq 2 must be processed first.
s = fresh()
out = {}


def send_ooo(which):
    if which == 3:
        out[3] = post(xfer(s, 3, 60000))
    else:
        time.sleep(0.5)
        out[2] = post(xfer(s, 2, 30000))


gather(send_ooo, [3, 2])
check("out-of-order seq 2 processed first", "PS §6 'Each night processes events strictly in seq order'",
      out[2], 200, decision="APPROVE", reason_codes=["NONE"], balance_after=50000)
check("out-of-order seq 3 after seq 2", "PS §10.2 step 3: 60000 > 50000 available",
      out[3], 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], balance_after=50000)

# Gap timeout: seq 2 never arrives. Seq 3 is answered after ~1500 ms; seq 2 later is STALE_SEQ.
s = fresh()
g = post(xfer(s, 3, 30000))
check("gap: seq 3 answered after gap timeout", "PS §6.2 gap timeout 1500 ms; PS §12 answered within 8 s",
      g, 200, decision="APPROVE", reason_codes=["NONE"], balance_after=50000)
COUNT[0] += 1
if not (1.4 <= g[2] < 7.9):
    FAILS.append(("gap: elapsed for held seq 3", "PS §6.2 gap timeout 1500 ms (tolerance ASSUMPTION)",
                  [f"elapsed expected 1.4..7.9 s got {g[2]:.2f} s"], None))
time.sleep(4.2)  # PS §6.2: a late copy arrives at least 4 s after its slot was given up
check("late seq 2 after give-up", "PS §8.4 STALE_SEQ: 'An event arrives after the night has already moved past its seq without it.'",
      post(xfer(s, 2, 10000)), 409, error="STALE_SEQ")
check("duplicate seq 1 after move-on", "PS §6 duplicate repeats stored ACK",
      start(s), 200, **ACK)  # same SESSION_START payload as the first call -> stored ACK

# ---------- 5. Rule engine (RL §1.2, §1.7; PS §10.2 step 4) ----------
# Tie-break by id in codepoint order: "B-1" (0x42) before "a-1" (0x61); stop ends evaluation.
s = fresh(rs=ruleset(R("a-1", 1, OK), R("B-1", 1, "If the amount is 1 Taka or more, decline it as card testing, and don't check any further rules."),
                     R("Q-1", 2, "If the amount is 1 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.")))
check("tie-break by codepoint + stop", "RL §1.2 ties broken by id in ascending codepoint order; RL §1.7 stop",
      post(xfer(s, 2, 1000)), 200, decision="DECLINE", reason_codes=["CARD_TESTING"], matched_rules=["B-1"],
      actions=[], balance_after=80000)

# Priority wins over id: priority 1 before priority 2 even if the id sorts later.
s = fresh(rs=ruleset(R("Q-1", 2, "If the amount is 1 Taka or more, decline it as mule activity, and keep checking the rest."),
                     R("Z-9", 1, "If the amount is 1 Taka or more, approve it with no fraud reason, and don't check any further rules.")))
check("priority asc before id", "RL §1.2 'Lower is evaluated first'",
      post(xfer(s, 2, 1000)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=["Z-9"], balance_after=79000)

# Disabled rule is skipped completely (RL §1.2)
s = fresh(rs=ruleset(R("D-1", 1, CARD.replace("5000", "1"), enabled=False)))
check("disabled rule not matched", "RL §1.2 'false: the rule is skipped completely'",
      post(xfer(s, 2, 1000)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=79000)

# Approve with no reason: reason_codes becomes ["NONE"] but matched rule is listed (PS §8.2)
s = fresh(rs=ruleset(R("R-OK", 1, OK)))
check("approve rule with NONE reason", "PS §8.2 reason_codes ['NONE'] when nothing to report; matched_rules lists the rule",
      post(xfer(s, 2, 1000)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=["R-OK"], balance_after=79000)

# Boundary: "20000 Taka or more" includes 20000 and excludes 19999
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
b_hit = post(xfer(s, 2, 20000))
check("amount == 20000 matches 'or more'", "RL §1.7 'gte: X or more'",
      b_hit, 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-MULE"], balance_after=60000)
fact_check("HOLD response facts must not echo event.amount", "PS §8.2 'Do not echo event.* fields'",
           b_hit, "event.amount", None)
check("amount == 19999 does not match", "RL §1.7 'gte: X or more'",
      post(xfer(s, 3, 19999)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=40001)

# Decline without freeze: actions must be [] and the account is not frozen (PS §8.2 step 6, RL §1.7 'Otherwise nothing is said')
s = fresh(rs=ruleset(R("R-CRD", 10, CARD)))
check("decline without freeze", "PS §10.2 step 6: actions [] unless freeze true",
      post(xfer(s, 2, 6000)), 200, decision="DECLINE", reason_codes=["CARD_TESTING"], matched_rules=["R-CRD"],
      actions=[], balance_after=80000)
check("not frozen after non-freeze decline", "PS §10.5 freeze only when freeze is true",
      post(xfer(s, 3, 100)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=79900)

# Freeze sequence (PS §10.2 step 2 & 6, §10.5)
s = fresh(rs=ruleset(R("R-FRZ", 10, FREEZE)))
check("freeze decline", "PS §10.2 step 6: DECLINE with freeze -> FREEZE action",
      post(xfer(s, 2, 20000)), 200, decision="DECLINE", reason_codes=["ACCOUNT_TAKEOVER"], matched_rules=["R-FRZ"],
      actions=[{"type": "FREEZE", "account_id": "A-113"}], balance_after=80000)
check("frozen: money out declined, step 2 wins over funds",
      "PS §10.2 step 2 ACCOUNT_FROZEN; PS §10.5 declined at step 2",
      post(xfer(s, 3, 100)), 200, decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], matched_rules=[], actions=[],
      balance_after=80000)
check("frozen + amount above balance", "PS §10.2 step 2 before step 3",
      post(xfer(s, 4, 999999)), 200, decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], matched_rules=[], actions=[],
      balance_after=80000)
check("freeze: salary credited", "PS §10.1 'Money coming in is always credited, even into a frozen account'",
      post(salary(s, 5, 500)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=80500)
check("freeze: remittance credited", "PS §10.2 step 1",
      post(ev(s, 6, "REMITTANCE_IN", TS, customer=cust(), account_id="A-113", amount=700, source_country="UAE")),
      200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=81200)
check("freeze lasts the night", "PS §10.5 'A freeze lasts for the rest of the night'",
      post(xfer(s, 7, 100)), 200, decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"], matched_rules=[], actions=[],
      balance_after=81200)

# ---------- 6. Ledger and funds (PS §10.1, §10.2 step 3) ----------
# Insufficient funds boundary: equal amount approved, one more declined; rules are not evaluated (step 3 before 4)
s = fresh(rs=ruleset(R("R-MULE", 10, MULE), R("R-OK", 20, OK)), accounts=ACC2)
check("equal to balance approved", "PS §10.2 step 3 'lower than amount'; RL §1.7 gte",
      post(xfer(s, 2, 5000, acct="A-114", cid="C-114")), 200, decision="APPROVE", reason_codes=["NONE"],
      matched_rules=["R-OK"], balance_after=0)
check("one above balance declined", "PS §10.2 step 3 INSUFFICIENT_FUNDS",
      post(xfer(s, 3, 1, acct="A-114", cid="C-114")), 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"],
      matched_rules=[], actions=[], balance_after=0)
check("funds checked before rules", "PS §10.2 step 3 before step 4; matched_rules [] for step-3 responses",
      post(xfer(s, 4, 20000, acct="A-114", cid="C-114")), 200, decision="DECLINE",
      reason_codes=["INSUFFICIENT_FUNDS"], matched_rules=[], actions=[], balance_after=0)

# Hold reserves: available balance drops; a hold never frees money (PS §10.1)
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
check("hold reserves 20000", "PS §10.1 HOLD reserves the amount", post(xfer(s, 2, 20000)), 200,
      decision="HOLD", balance_after=60000)
check("above available after hold declined", "PS §10.2 step 3 uses available balance (after holds)",
      post(xfer(s, 3, 60001)), 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], matched_rules=[],
      balance_after=60000)
check("equal to available after hold: HOLD", "PS §10.2 step 3 equal allowed; step 4 rule HOLD",
      post(xfer(s, 4, 60000)), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"], matched_rules=["R-MULE"],
      balance_after=0)

# Isolation between sessions (PS §6 'nights are fully isolated')
s1, s2 = fresh(), fresh()
check("isolation: session 1 spends everything", "PS §6 isolation", post(xfer(s1, 2, 80000)), 200,
      decision="APPROVE", balance_after=0)
check("isolation: session 2 untouched", "PS §6 nights are fully isolated",
      post(xfer(s2, 2, 1)), 200, decision="APPROVE", balance_after=79999)

# Money in (PS §10.1, §10.2 step 1): no rules evaluated
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
check("salary 25000 not evaluated by rules", "PS §10.2 step 1 'Credit the amount; respond APPROVE with [\"NONE\"]. No rules.'",
      post(salary(s, 2, 25000)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], actions=[],
      balance_after=105000)

# ---------- 7. Capacity and hours (PS §10.3, §10.2 step 5) ----------
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)), cap=1)
check("cap1: small transfer, no hold", "PS §10.3 only final HOLDs use capacity",
      post(xfer(s, 2, 100, ts="2026-12-10T23:00:00+06:00")), 200, decision="APPROVE", balance_after=79900)
check("cap1: first hold in hour 23", "PS §10.3 'at most hold_capacity_per_hour holds in each hour'",
      post(xfer(s, 3, 20000, ts="2026-12-10T23:10:00+06:00")), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"],
      matched_rules=["R-MULE"], balance_after=59900)
check("cap1: second hold same hour -> APPROVE", "PS §10.2 step 5 HOLD_CAPACITY_EXCEEDED, matched_rules kept",
      post(xfer(s, 4, 20000, ts="2026-12-10T23:20:00+06:00")), 200, decision="APPROVE",
      reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=["R-MULE"], actions=[], balance_after=39900)
check("cap1: release by FRAUD", "PS §10.4 FRAUD returns the reserved amount",
      post(verdict(s, 5, 3, "FRAUD", ts="2026-12-10T23:25:00+06:00")), 200, **ACK)
check("cap1: capacity not refunded by analyst", "PS §10.3 'Capacity never comes back during that hour, not even when an analyst resolves a hold.'",
      post(xfer(s, 6, 20000, ts="2026-12-10T23:30:00+06:00")), 200, decision="APPROVE",
      reason_codes=["HOLD_CAPACITY_EXCEEDED"], matched_rules=["R-MULE"], balance_after=39900)

# Hour boundary by Dhaka clock: 23:59:59 and 00:00:00 are different hours
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)), cap=1)
check("hour 23:59:59 hold", "PS §10.3 by hour",
      post(xfer(s, 2, 20000, ts="2026-12-10T23:59:59+06:00")), 200, decision="HOLD", balance_after=60000)
check("hour 00:00:00 next day gets new capacity", "PS §10.3 'in each hour'",
      post(xfer(s, 3, 20000, ts=NEXT_DAY)), 200, decision="HOLD", reason_codes=["MULE_ACTIVITY"],
      matched_rules=["R-MULE"], balance_after=40000)

# Capacity zero (PS §10.3 'at most hold_capacity_per_hour')
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)), cap=0)
check("cap 0: no hold possible", "PS §10.3 at most 0 holds",
      post(xfer(s, 2, 20000)), 200, decision="APPROVE", reason_codes=["HOLD_CAPACITY_EXCEEDED"],
      matched_rules=["R-MULE"], balance_after=60000)

# ---------- 8. Analyst verdicts (PS §10.4) ----------
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)))
check("V seq2 hold 25000", "PS §10.2 step 4", post(xfer(s, 2, 25000)), 200, decision="HOLD", balance_after=55000)
check("V seq3 FRAUD releases", "PS §10.4 FRAUD -> released",
      post(verdict(s, 3, 2, "FRAUD", ts="2026-12-10T23:00:10+06:00")), 200, **ACK)
check("V seq4 repeat FRAUD changes nothing", "PS §10.4 'A repeated verdict changes nothing more'",
      post(verdict(s, 4, 2, "FRAUD", ts="2026-12-10T23:00:30+06:00")), 200, **ACK)
check("V seq5 salary shows balance 80001", "PS §10.4 released exactly once",
      post(salary(s, 5, 1, ts="2026-12-10T23:00:45+06:00")), 200, decision="APPROVE", balance_after=80001)
check("V seq6 hold 20000", "PS §10.2 step 4", post(xfer(s, 6, 20000, ts="2026-12-10T23:10:00+06:00")), 200,
      decision="HOLD", balance_after=60001)
check("V seq7 LEGIT captures", "PS §10.4 LEGIT -> captured (no money effect for a non-INTERNAL)",
      post(verdict(s, 7, 6, "LEGIT", ts="2026-12-10T23:10:10+06:00")), 200, **ACK)
check("V seq8 FRAUD after LEGIT no release", "PS §10.4 'already resolved' -> no money effect",
      post(verdict(s, 8, 6, "FRAUD", ts="2026-12-10T23:10:20+06:00")), 200, **ACK)
check("V seq9 salary balance 60002", "PS §10.4 no money effect from resolved hold",
      post(salary(s, 9, 1, ts="2026-12-10T23:11:00+06:00")), 200, decision="APPROVE", balance_after=60002)
check("V seq10 verdict on SALARY_CREDIT", "PS §10.4 'not a HOLD ... not a money event' -> no effect",
      post(verdict(s, 10, 5, "FRAUD", ts="2026-12-10T23:12:00+06:00")), 200, **ACK)
check("V seq11 verdict on never-seen ref", "PS §10.4 'never processed' -> no effect",
      post(verdict(s, 11, 999, "LEGIT", ts="2026-12-10T23:12:00+06:00")), 200, **ACK)
check("V seq12 verdict on future ref_seq", "PS §10.4 'is still in the future' -> no effect",
      post(verdict(s, 12, 13, "FRAUD", ts="2026-12-10T23:13:00+06:00")), 200, **ACK)
check("V seq13 hold after future verdict stays held", "PS §10.4 verdict on future seq had no effect",
      post(xfer(s, 13, 20000, ts="2026-12-10T23:20:00+06:00")), 200, decision="HOLD", balance_after=40002)

# LEGIT on INTERNAL hold credits the payee; FRAUD does not (PS §10.1, §10.4)
s = fresh(rs=ruleset(R("R-MULE", 10, MULE)), accounts=ACC2)
check("INTERNAL hold 25000", "PS §10.1 held INTERNAL does not credit payee yet",
      post(xfer(s, 2, 25000, cp="A-114", rail="INTERNAL")), 200, decision="HOLD", balance_after=55000)
check("INTERNAL LEGIT captures and credits payee", "PS §10.4 LEGIT on INTERNAL credits receiving account",
      post(verdict(s, 3, 2, "LEGIT")), 200, **ACK)
check("payee A-114 credited (5000+25000-1)", "PS §10.4 LEGIT credits the receiving account",
      post(xfer(s, 4, 1, acct="A-114", cid="C-114")), 200, decision="APPROVE", balance_after=29999)

s = fresh(rs=ruleset(R("R-MULE", 10, MULE)), accounts=ACC2)
post(xfer(s, 2, 25000, cp="A-114", rail="INTERNAL"))
post(verdict(s, 3, 2, "FRAUD", ts="2026-12-10T23:00:10+06:00"))
check("payee not credited after FRAUD on INTERNAL hold", "PS §10.4 FRAUD -> released, no credit",
      post(xfer(s, 4, 1, acct="A-114", cid="C-114")), 200, decision="APPROVE", balance_after=4999)

# Approved INTERNAL credits payee at once (PS §10.1)
s = fresh(accounts=ACC2)
check("approved INTERNAL 10000", "PS §10.1 approved INTERNAL credits receiving account immediately",
      post(xfer(s, 2, 10000, cp="A-114", rail="INTERNAL")), 200, decision="APPROVE", balance_after=70000)
check("payee A-114 credited at once (5000+10000-1)", "PS §10.1",
      post(xfer(s, 3, 1, acct="A-114", cid="C-114")), 200, decision="APPROVE", balance_after=14999)

# INTERNAL to an account not in config.accounts (PS §8.4 UNKNOWN_ACCOUNT)
s = fresh(accounts=ACC2)
check("INTERNAL to A-555", "PS §8.4 UNKNOWN_ACCOUNT: counterparty.account_id of an INTERNAL transfer not in config.accounts",
      post(xfer(s, 2, 100, cp="A-555", rail="INTERNAL")), 400, error="UNKNOWN_ACCOUNT")

# FRAUD on an APPROVED transfer still marks the payee (PS §10.4)
s = fresh(rs=ruleset(R("R-SE", 10, SE)))
check("payee not yet confirmed", "RL §2 counterparty.confirmed_fraud false until a FRAUD verdict",
      post(xfer(s, 2, 100)), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=79900)
check("FRAUD verdict on approved transfer", "PS §10.4 'whatever you decided about that transfer'",
      post(verdict(s, 3, 2, "FRAUD", ts="2026-12-10T23:00:10+06:00")), 200, **ACK)
check("later transfer to confirmed payee declined", "PS §10.4 counterparty.confirmed_fraud true for every transfer to that payee",
      post(xfer(s, 4, 100)), 200, decision="DECLINE", reason_codes=["SOCIAL_ENGINEERING_SCAM"],
      matched_rules=["R-SE"], actions=[], balance_after=79900)
check("other payee unaffected", "PS §10.4 only that payee is confirmed",
      post(xfer(s, 5, 100, cp="X-999")), 200, decision="APPROVE", reason_codes=["NONE"], matched_rules=[], balance_after=79800)

# ---------- 9. Parallel money conflicts (PS §10.2 step 3, §6, §3 Twist 'Money is real') ----------
s = fresh(accounts=[{"account_id": "A-113", "customer_id": "C-113", "balance": 50000}])
events = [xfer(s, k, 10000) for k in range(2, 12)]
replies = dict(zip(range(2, 12), gather(post, events)))
for k in range(2, 7):
    check(f"parallel seq {k} approved in seq order", "PS §6 strict seq order; PS §10.2 step 3",
          replies[k], 200, decision="APPROVE", balance_after=50000 - 10000 * (k - 1))
for k in range(7, 12):
    check(f"parallel seq {k} declined", "PS §10.2 step 3 INSUFFICIENT_FUNDS; no overdraft",
          replies[k], 200, decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"], balance_after=0)

# ---------- report ----------
for label, spec, bad, body in FAILS:
    print(f"FAIL {label} | spec: {spec} | {'; '.join(bad)}")
print(f"checks={COUNT[0]} failed={len(FAILS)}")
