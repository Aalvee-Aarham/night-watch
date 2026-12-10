"""Fire many unique rule texts concurrently at /debug/compile; report success, accuracy, latency."""
import json, sys, time, random, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.stdout.reconfigure(encoding="utf-8")
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18080"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 42
salt = random.randint(100, 900)
L = lambda f, o, v: {"fact": f, "op": o, "value": v}
T = [
 (lambda n: f"If the amount is {n} Taka or more, hold it for the analysts as mule activity, and keep checking the rest.", lambda n: L("event.amount","gte",n)),
 (lambda n: f"Decline it as an account takeover and don't check any further rules when the customer's SIM was swapped {n} minutes ago or less.", lambda n: L("f.mins_since_sim_swap","lte",n)),
 (lambda n: f"If the account already made more than {n} outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.", lambda n: L("f.out_count_30m","gt",n)),
 (lambda n: f"If what the customer could still spend just before this event is less than {n} Taka, decline it with no fraud reason, and keep checking the rest.", lambda n: L("account.balance","lt",n)),
 (lambda n: f"If the same card made {n} or more card payments of 100 Taka or less in the 10 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.", lambda n: L("f.small_card_10m","gte",n)),
 (lambda n: f"Hold it for the analysts as a dormant reactivation and keep checking the rest if the customer was last active {n} days or more before tonight.", lambda n: L("event.customer.last_active_days","gte",n)),
]
jobs = []
for i in range(N):
    tf, ef = T[i % len(T)]
    n = salt + i
    jobs.append((tf(n), ef(n)))
def go(job):
    t, exp = job
    s = time.time()
    try:
        r = urllib.request.Request(URL + "/debug/compile", json.dumps({"text": t}).encode(), {"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(r, timeout=30).read())
        return out.get("when") == exp, True, time.time() - s
    except Exception as e:
        return False, False, time.time() - s
t0 = time.time()
with ThreadPoolExecutor(N) as ex:
    res = list(ex.map(go, jobs))
lat = sorted(r[2] for r in res)
print(f"{N} concurrent texts: compiled={sum(r[1] for r in res)} correct={sum(r[0] for r in res)} p50={lat[len(lat)//2]:.1f}s max={lat[-1]:.1f}s wall={time.time()-t0:.1f}s")
