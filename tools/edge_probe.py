"""Edge-case probe for /decide (PS §5.1, §6, §7, §8.4): ~73 checks on parsing, envelope, field types,
duplicates, invalid-then-valid, parallel duplicates, out-of-order and the gap timeout.
Prints only deviations. INFO lines are spec-silent behaviours, not failures.
Usage: python3 tools/edge_probe.py http://127.0.0.1:PORT   (needs no LLM: uses Night 0's cached ruleset)
"""
import json, sys, copy, time, urllib.request, threading

BASE = sys.argv[1]
N0 = json.load(open("problem_set/Night_Watch_Night_0.json"))
EVS = [d["event"] for d in N0["deliveries"]]
START = next(e for e in EVS if e["type"] == "SESSION_START")
XFER = next(e for e in EVS if e["type"] == "TRANSFER")
LOGIN = next(e for e in EVS if e["type"] == "LOGIN")
fails = []
n = 0


def send(body, path="/decide", method="POST", ctype="application/json", raw=None):
    data = raw if raw is not None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data if method != "GET" else None, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, got, status, code=None):
    global n
    n += 1
    st, b = got
    try:
        j = json.loads(b)
    except Exception:
        j = None
    ok = st == status and (code is None or (isinstance(j, dict) and j.get("error") == code))
    if status == 200 and ok:
        ok = isinstance(j, dict) and "decision" in j
    if not ok:
        fails.append(f"FAIL {name}: want {status} {code or ''} got {st} {b[:160]!r}")


SID = [0]


def night():
    SID[0] += 1
    s = copy.deepcopy(START)
    s["session_id"] = f"EDGE-{int(time.time())}-{SID[0]}"
    check("start", send(s), 200)
    return s["session_id"], s


def ev(base, sid, seq, **kw):
    e = copy.deepcopy(base)
    e["session_id"], e["seq"] = sid, seq
    e.update(kw)
    return e


# ---------- transport / parse ----------
check("malformed json", send(None, raw=b"{not json"), 400, "MALFORMED_JSON")
check("json array", send(None, raw=b"[1,2]"), 400, "MALFORMED_JSON")
check("json string", send(None, raw=b'"x"'), 400, "MALFORMED_JSON")
check("json null", send(None, raw=b"null"), 400, "MALFORMED_JSON")
check("empty body", send(None, raw=b""), 400, "MALFORMED_JSON")
check("trailing garbage", send(None, raw=b'{"a":1} x'), 400, "MALFORMED_JSON")
check("no content-type", send(None, raw=b"{bad", ctype=None), 400, "MALFORMED_JSON")
check("text/plain valid obj", send(None, raw=json.dumps(LOGIN).encode(), ctype="text/plain"), 400)
check("BOM prefixed", send(None, raw=b"\xef\xbb\xbf" + json.dumps({"x": 1}).encode()), 400)
st, b = send(None, path="/nope", method="GET")
check("unknown route json", (st, b), 404)
st, b = send(None, path="/decide", method="GET")
check("GET /decide", (st, b), 405)
st, b = send(None, path="/health", method="GET")
if st != 200:
    fails.append(f"FAIL health {st}")

sid, s = night()
# ---------- envelope ----------
check("unknown session", send(ev(LOGIN, "NOPE-xyz", 2)), 400, "UNKNOWN_SESSION")
check("unknown type", send(ev(LOGIN, sid, 2, type="FOO")), 400, "UNKNOWN_TYPE")
check("type lowercase", send(ev(LOGIN, sid, 2, type="login")), 400, "UNKNOWN_TYPE")
check("type null", send(ev(LOGIN, sid, 2, type=None)), 400, "MISSING_FIELD")
check("type number", send(ev(LOGIN, sid, 2, type=5)), 400, "INVALID_FIELD")
check("seq string", send(ev(LOGIN, sid, "2")), 400, "INVALID_FIELD")
check("seq float 2.0", send(ev(LOGIN, sid, 2.0)), 400, "INVALID_FIELD")
check("seq 0", send(ev(LOGIN, sid, 0)), 400, "INVALID_FIELD")
check("seq negative", send(ev(LOGIN, sid, -1)), 400, "INVALID_FIELD")
check("seq bool", send(ev(LOGIN, sid, True)), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); del e["seq"]
check("seq missing", send(e), 400, "MISSING_FIELD")
e = ev(LOGIN, sid, 2); del e["session_id"]
check("session missing", send(e), 400, "MISSING_FIELD")
check("session number", send(ev(LOGIN, 5, 2)), 400, "INVALID_FIELD")
check("ts bad format", send(ev(LOGIN, sid, 2, ts="2026-12-10 22:40:00")), 400, "INVALID_FIELD")
zs, _ = night()  # own night: if accepted, it takes seq 2 there, not here
r = send(ev(LOGIN, zs, 2, ts="2026-12-10T16:40:00Z"))
fails.append(f"INFO ts with Z offset (RULES A7) -> {r[0]} {r[1][:60]!r}")
check("ts impossible date", send(ev(LOGIN, sid, 2, ts="2026-02-30T22:40:00+06:00")), 400, "INVALID_FIELD")
check("ts hour 24", send(ev(LOGIN, sid, 2, ts="2026-12-10T24:00:00+06:00")), 400, "INVALID_FIELD")
check("ts fractional", send(ev(LOGIN, sid, 2, ts="2026-12-10T22:40:00.5+06:00")), 400, "INVALID_FIELD")
check("received_at bad", send(ev(LOGIN, sid, 2, received_at="yesterday")), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); del e["received_at"]
check("received_at missing", send(e), 400, "MISSING_FIELD")
# ---------- type fields ----------
check("login success string", send(ev(LOGIN, sid, 2, success="false")), 400, "INVALID_FIELD")
check("login success null", send(ev(LOGIN, sid, 2, success=None)), 400, "MISSING_FIELD")
e = ev(LOGIN, sid, 2); del e["customer"]
check("customer missing", send(e), 400, "MISSING_FIELD")
check("customer not object", send(ev(LOGIN, sid, 2, customer="C-113")), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); e["customer"]["segment"] = "ALIEN"
check("segment bad enum", send(e), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); e["customer"]["age_band"] = "99+"
check("age_band bad enum", send(e), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); e["customer"]["account_age_days"] = "1460"
check("account_age_days string", send(e), 400, "INVALID_FIELD")
e = ev(LOGIN, sid, 2); del e["customer"]["home_geo"]
check("home_geo missing", send(e), 400, "MISSING_FIELD")
e = ev(LOGIN, sid, 2); e["extra_field"] = {"x": 1}
check("unknown extra field ok", send(e), 200)  # takes seq 2
# money
x = 3
check("amount 0", send(ev(XFER, sid, x, amount=0)), 400, "INVALID_FIELD")
check("amount negative", send(ev(XFER, sid, x, amount=-5)), 400, "INVALID_FIELD")
check("amount float", send(ev(XFER, sid, x, amount=10.5)), 400, "INVALID_FIELD")
check("amount 100.0", send(ev(XFER, sid, x, amount=100.0)), 400, "INVALID_FIELD")
check("amount string", send(ev(XFER, sid, x, amount="100")), 400, "INVALID_FIELD")
check("amount huge", send(ev(XFER, sid, x, amount=10**20)), 400, "INVALID_FIELD")
check("rail bad", send(ev(XFER, sid, x, rail="SWIFT")), 400, "INVALID_FIELD")
check("rail lowercase", send(ev(XFER, sid, x, rail="npsb")), 400, "INVALID_FIELD")
check("unknown account", send(ev(XFER, sid, x, account_id="A-999")), 400, "UNKNOWN_ACCOUNT")
e = ev(XFER, sid, x); e["counterparty"]["first_seen"] = "2026-13-01"
check("first_seen bad date", send(e), 400, "INVALID_FIELD")
e = ev(XFER, sid, x); del e["counterparty"]["first_seen"]
check("first_seen key missing", send(e), 400, "MISSING_FIELD")
e = ev(XFER, sid, x, rail="INTERNAL"); e["counterparty"]["account_id"] = "A-404"
check("internal to unknown A-", send(e), 400, "UNKNOWN_ACCOUNT")
e = ev(XFER, sid, x); e["memo"] = None
check("memo null ok", send(e), 200)  # takes seq 3
e = ev(XFER, sid, 4); e.pop("memo", None)
check("memo absent ok", send(e), 200)
e = ev(XFER, sid, 5); e["memo"] = 5
check("memo number", send(e), 400, "INVALID_FIELD")
# ---------- duplicates / ordering ----------
e = ev(XFER, sid, 4); e.pop("memo", None)
a = send(e); e2 = copy.deepcopy(e); e2["received_at"] = "2026-12-11T03:00:00+06:00"
b2 = send(e2)
if a != b2:
    fails.append(f"FAIL dup with different received_at differs: {a[1][:80]!r} vs {b2[1][:80]!r}")
e3 = copy.deepcopy(e); e3["amount"] = e["amount"] + 1
check("dup different payload", send(e3), 409, "PAYLOAD_MISMATCH")
e4 = copy.deepcopy(e); e4["extra"] = 1
r4 = send(e4)
fails.append(f"INFO dup + unknown extra field -> {r4[0]} {r4[1][:80]!r}")
check("seq 1 duplicate START", send(s), 200)
s2 = copy.deepcopy(s); s2["config"]["gap_timeout_ms"] = 999
check("START different payload", send(s2), 409, "PAYLOAD_MISMATCH")
# invalid event must not take the seq
check("invalid then valid same seq", send(ev(XFER, sid, 5, amount=0)), 400, "INVALID_FIELD")
e = ev(XFER, sid, 5); e.pop("memo", None)
check("valid after invalid same seq", send(e), 200)
# analyst verdict
check("verdict bad enum", send({"session_id": sid, "seq": 6, "type": "ANALYST_VERDICT", "ts": "2026-12-11T01:00:00+06:00",
                                "received_at": "2026-12-11T01:00:00+06:00", "ref_seq": 4, "verdict": "MAYBE"}), 400, "INVALID_FIELD")
check("verdict ref_seq string", send({"session_id": sid, "seq": 6, "type": "ANALYST_VERDICT", "ts": "2026-12-11T01:00:00+06:00",
                                     "received_at": "2026-12-11T01:00:00+06:00", "ref_seq": "4", "verdict": "FRAUD"}), 400, "INVALID_FIELD")
# session_end with no extra fields
check("SESSION_START config missing", send({"session_id": "EDGE-noconf", "seq": 1, "type": "SESSION_START",
                                           "ts": "2026-12-10T22:30:00+06:00", "received_at": "2026-12-10T22:30:00+06:00"}), 400, "MISSING_FIELD")
bad = copy.deepcopy(START); bad["session_id"] = "EDGE-badgap"; bad["config"]["gap_timeout_ms"] = "1500"
check("config gap string", send(bad), 400, "INVALID_FIELD")
bad = copy.deepcopy(START); bad["session_id"] = "EDGE-badacc"; bad["config"]["accounts"] = "A-1"
check("config accounts not array", send(bad), 400, "INVALID_FIELD")
bad = copy.deepcopy(START); bad["session_id"] = "EDGE-badbal"; bad["config"]["accounts"][0]["balance"] = -1
r = send(bad); fails.append(f"INFO negative opening balance -> {r[0]} {r[1][:80]!r}")
bad = copy.deepcopy(START); bad["session_id"] = "EDGE-seq2start"; bad["seq"] = 2
r = send(bad); fails.append(f"INFO SESSION_START with seq 2 -> {r[0]} {r[1][:80]!r}")

# ---------- concurrency: same seq hammered in parallel ----------
sid2, _ = night()
res = []
e = ev(XFER, sid2, 2); e.pop("memo", None)
ts = [threading.Thread(target=lambda: res.append(send(e))) for _ in range(20)]
[t.start() for t in ts]; [t.join() for t in ts]
if len({r[1] for r in res}) != 1 or any(r[0] != 200 for r in res):
    fails.append(f"FAIL parallel duplicates differ: {set((r[0], r[1][:60]) for r in res)}")

# ---------- out of order: 3 before 2 ----------
sid3, _ = night()
out = {}
e3 = ev(XFER, sid3, 3); e3.pop("memo", None); e3["ts"] = "2026-12-10T23:30:00+06:00"
t = threading.Thread(target=lambda: out.setdefault(3, send(e3))); t.start()
time.sleep(0.2)
e2 = ev(LOGIN, sid3, 2)
out[2] = send(e2); t.join()
check("ooo seq2", out[2], 200); check("ooo seq3", out[3], 200)
# gap: seq 5 with 4 missing -> 5 waits ~1.5s then is processed; late 4 -> STALE_SEQ
e5 = ev(LOGIN, sid3, 5); e5["ts"] = "2026-12-10T23:50:00+06:00"
t0 = time.time(); r5 = send(e5); dt = time.time() - t0
check("gap seq5", r5, 200)
if not (1.3 < dt < 3.0):
    fails.append(f"FAIL gap wait {dt:.2f}s (expect ~1.5s)")
e4 = ev(LOGIN, sid3, 4); e4["ts"] = "2026-12-10T23:45:00+06:00"
check("late seq4 after gap", send(e4), 409, "STALE_SEQ")

print(f"probes={n}")
print("\n".join(fails) if fails else "ALL OK")
