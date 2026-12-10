"""Gap timeout, STALE_SEQ, duplicate-of-pending, 30-way rush, parallel sessions."""
import json, sys, threading, time, uuid, urllib.request, urllib.error
sys.stdout.reconfigure(encoding="utf-8")
URL = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18080").replace("localhost", "127.0.0.1")
def post(ev):
    req = urllib.request.Request(URL + "/decide", json.dumps(ev).encode(), {"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.loads(r.read()), time.time() - t
    except urllib.error.HTTPError as e:
        b = e.read()
        try: return e.code, json.loads(b), time.time() - t
        except ValueError: return e.code, {"_raw": b.decode(errors="replace")[:200]}, time.time() - t  # proxy error pages
cust = lambda c: {"id": c, "segment": "SALARIED", "age_band": "26-35", "account_age_days": 900, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
T = lambda m: f"2026-12-10T23:{m:02d}:00+06:00"
def start(sid, bal=100000):
    rules = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}
    cfg = {"night_start": T(0), "night_end": T(59), "hold_capacity_per_hour": 3, "gap_timeout_ms": 1500,
           "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": bal}], "rules": rules}
    return post({"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": T(0), "received_at": T(0), "config": cfg})
def tr(sid, seq, amt, m=None):
    m = seq if m is None else m
    return {"session_id": sid, "seq": seq, "type": "TRANSFER", "ts": T(m), "received_at": T(m), "customer": cust("C-1"),
            "account_id": "A-1", "amount": amt, "rail": "NPSB", "device_id": "D", "geo": "Dhaka",
            "counterparty": {"account_id": "X-1", "bank": "b", "name": "n", "first_seen": None}}
ok = True
def check(name, cond, info=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name, "" if cond else info); ok &= bool(cond)
# 1 gap timeout + stale + duplicate
s = "G-" + uuid.uuid4().hex[:6]; start(s)
st, b, dt = post(tr(s, 3, 100))
check("gap: seq3 answered after gap timeout", st == 200 and 1.3 < dt < 3, (st, b, dt))
check("gap: balance ignores lost seq2", b.get("balance_after") == 99900, b)
st, b2, _ = post(tr(s, 2, 100)); check("late copy -> 409 STALE_SEQ", (st, b2) == (409, {"error": "STALE_SEQ"}), (st, b2))
st, b3, _ = post(tr(s, 3, 100)); check("duplicate returns same body", st == 200 and b3 == b, b3)
st, b4, _ = post(tr(s, 3, 999)); check("mismatch -> 409", (st, b4) == (409, {"error": "PAYLOAD_MISMATCH"}), b4)
# 2 rush: 30 concurrent transfers, balance for 10
s = "R-" + uuid.uuid4().hex[:6]; start(s, 10000)
res = {}
ths = [threading.Thread(target=lambda i=i: res.__setitem__(i, post(tr(s, i, 1000, m=i)))) for i in range(2, 32)]
[t.start() for t in ths]; [t.join() for t in ths]
appr = sum(1 for i in res if res[i][1].get("decision") == "APPROVE")
seq_ok = all((res[i][1].get("decision") == "APPROVE") == (i <= 11) for i in res)
check("rush: exactly 10 approvals, in seq order", appr == 10 and seq_ok, appr)
check("rush: max latency < 3s", max(r[2] for r in res.values()) < 3, max(r[2] for r in res.values()))
# 3 parallel sessions isolation
out = {}
def night(k):
    sid = f"P{k}-" + uuid.uuid4().hex[:6]; start(sid, 5000)
    out[k] = [post(tr(sid, i, 1000))[1].get("balance_after") for i in range(2, 8)]
ths = [threading.Thread(target=night, args=(k,)) for k in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
check("isolation: 8 parallel nights identical", all(v == [4000, 3000, 2000, 1000, 0, 0] for v in out.values()), out)
# 4 unknown session / account
st, b, _ = post(tr("NOPE-" + uuid.uuid4().hex[:4], 2, 1)); check("unknown session", (st, b) == (400, {"error": "UNKNOWN_SESSION"}), b)
s = "U-" + uuid.uuid4().hex[:6]; start(s); e = tr(s, 2, 5); e["account_id"] = "A-404"
st, b, _ = post(e); check("unknown account", (st, b) == (400, {"error": "UNKNOWN_ACCOUNT"}), b)
e = tr(s, 2, 5); e["rail"] = "INTERNAL"; e["counterparty"]["account_id"] = "A-404"
st, b, _ = post(e); check("unknown internal payee", (st, b) == (400, {"error": "UNKNOWN_ACCOUNT"}), b)
sys.exit(0 if ok else 1)
