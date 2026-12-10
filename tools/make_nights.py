#!/usr/bin/env python3
"""Writes tests/nights/*.json, the hand-checked synthetic nights for tools/nightsim.py (issue #1).

Every expected body below is a literal worked out by hand from the Problem Statement (PS) and Rule Language
(RL); nothing is computed by an engine. Only envelopes (timestamps, customer blocks) are generated.
Each night tests one behaviour and is built so that at most one rule can match any event.
    py -3 tools/make_nights.py && py -3 tools/nightsim.py --lint tests/nights/*.json
"""
import copy
import json
import os
import random
from datetime import datetime, timedelta, timezone

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "nights")
T0 = datetime(2026, 12, 10, 22, 0, tzinfo=timezone(timedelta(hours=6)))
ABSENT = object()

# ---- rule texts: very simple English in the desk's conventions (RL §1.7) ----
BIG50 = "If the amount is 50000 Taka or more, decline it as an account takeover, and don't check any further rules."
NEW_HOLD = ("If it's a transfer to a payee the customer has never paid before, hold it for the analysts as a "
            "social engineering scam, and keep checking the rest.")
ALL_MULE = "If the amount is 1 Taka or more, decline it as mule activity, and don't check any further rules."
SIM60 = ("If the customer's SIM was swapped 60 minutes ago or less, decline it as an account takeover, and don't "
         "check any further rules.")
FRAUD_PAYEE = ("If the bank's analysts have confirmed the payee as a fraudster, decline it as mule activity, and "
               "don't check any further rules.")
DEC70 = "If the amount is 70000 Taka or more, decline it as an account takeover, and don't check any further rules."
FRZ20 = ("If the amount is 20000 Taka or more, decline it as an account takeover, freeze the account, and don't "
         "check any further rules.")


def hold_from(n, reason="a social engineering scam"):
    return f"If the amount is {n} Taka or more, hold it for the analysts as {reason}, and keep checking the rest."


def ts(m, s=0):
    return (T0 + timedelta(minutes=m, seconds=s)).isoformat()


def cust(cid):
    return {"id": cid, "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
            "home_geo": "Rajshahi", "account_age_days": 1460, "last_active_days": 1}


def ev(sid, seq, m, type_, s=0, **f):
    return {"session_id": sid, "seq": seq, "received_at": ts(m, s + 2), "ts": ts(m, s), "type": type_, **f}


def ruleset(version, *rules):
    return {"version": version, "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{"id": i, "priority": p, "enabled": True, "text": t} for i, p, t in rules]}


def start(sid, accounts, rules, cap=5, gap=1500):
    return ev(sid, 1, 0, "SESSION_START", config={
        "night_start": ts(0), "night_end": "2026-12-11T04:00:00+06:00", "hold_capacity_per_hour": cap,
        "gap_timeout_ms": gap,
        "accounts": [{"account_id": a, "customer_id": "C-" + a[2:], "balance": b} for a, b in accounts],
        "rules": rules})


def transfer(sid, seq, m, acct, amount, payee="X-100", first_seen="2026-01-05", rail="NPSB", memo="rent", s=0):
    e = ev(sid, seq, m, "TRANSFER", s, customer=cust("C-" + acct[2:]), account_id=acct, amount=amount, rail=rail,
           device_id="D-" + acct[2:], geo="Rajshahi",
           counterparty={"account_id": payee, "bank": "Byte City Bank" if payee.startswith("A-") else "Eastern Bank",
                         "name": "Payee " + payee, "first_seen": first_seen})
    if memo is not ABSENT:
        e["memo"] = memo
    return e


def money(type_, sid, seq, m, acct, amount):
    extra = {"MFS_CASHOUT": {"agent_id": "AG-7", "geo": "Rajshahi", "memo": "cash"},
             "CARD_TXN": {"card_id": "CARD-" + acct[2:], "entry_mode": "POS",
                          "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"}},
             "BILL_PAY": {"biller_category": "ELECTRICITY"},
             "SALARY_CREDIT": {"source": "Acme Ltd"},
             "REMITTANCE_IN": {"source_country": "AE"}}[type_]
    return ev(sid, seq, m, type_, customer=cust("C-" + acct[2:]), account_id=acct, amount=amount, **extra)


def login(sid, seq, m, acct, success=True):
    return ev(sid, seq, m, "LOGIN", customer=cust("C-" + acct[2:]), device_id="D-" + acct[2:], geo="Rajshahi",
              success=success)


def sim_swap(sid, seq, m, acct):
    return ev(sid, seq, m, "SIM_SWAP", customer=cust("C-" + acct[2:]))


def verdict(sid, seq, m, ref, v):
    return ev(sid, seq, m, "ANALYST_VERDICT", ref_seq=ref, verdict=v)


def update(sid, seq, m, rules):
    return ev(sid, seq, m, "RULES_UPDATE", rules=rules)


def end(sid, seq, m):
    return ev(sid, seq, m, "SESSION_END")


# ---- expected bodies ----
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def res(decision, reason, bal, matched=(), facts=None, freeze=None):
    b = {"decision": decision, "reason_codes": [reason], "matched_rules": list(matched),
         "actions": [{"type": "FREEZE", "account_id": freeze}] if freeze else [], "balance_after": bal}
    if facts is not None:
        b["facts"] = facts
    return b


def ok(bal, facts=None):  # no rule matched, default APPROVE/NONE; also money coming in (PS §10.2 step 1)
    return res("APPROVE", "NONE", bal, facts=facts)


class Night:
    def __init__(self, name):
        self.name, self.deliveries, self.waves = name, [], []

    def add(self, event, body, why, status=200, block=None, **extra):
        d = {"raw": event} if isinstance(event, str) else {"event": event}
        d.update(wave="seq" if block is None else "ooo", status=status, body=body, why=why, **extra)
        if block is not None:
            d["block"] = block
        self.deliveries.append(d)

    def err(self, event, code, why, **kw):
        self.add(event, {"error": code}, why, 409 if code in ("PAYLOAD_MISMATCH", "STALE_SEQ") else 400, **kw)

    def block(self, order=None):
        self.waves.append({"kind": "ooo", **({"order": order} if order else {})})
        return len(self.waves) - 1

    def save(self, fname):
        with open(os.path.join(OUT, fname), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"night": self.name, "path": "synthetic", "waves": self.waves, "deliveries": self.deliveries},
                      f, indent=1, ensure_ascii=False)
            f.write("\n")


def n01_duplicates():
    S, n = "S-DUP", Night("N01-duplicates")
    n.add(start(S, [("A-201", 100000)], ruleset("R-1", ("R-BIG", 10, BIG50), ("R-NEW", 20, NEW_HOLD))), ACK,
          "PS §8.2: SESSION_START gets the plain ACK")
    t2 = transfer(S, 2, 5, "A-201", 60000)
    t3 = transfer(S, 3, 10, "A-201", 10000, payee="X-900", first_seen=None)
    r2 = res("DECLINE", "ACCOUNT_TAKEOVER", 100000, ["R-BIG"], {"counterparty.is_new": False})
    r3 = res("HOLD", "SOCIAL_ENGINEERING_SCAM", 90000, ["R-NEW"], {"counterparty.is_new": True})
    n.add(t2, r2, "R-BIG matches 60000>=50000 and stops; DECLINE changes nothing (PS §10.1); facts carry "
                  "is_new because an enabled rule reads it even though R-BIG stopped first (PS §8.2)")
    n.add(t3, r3, "new payee: R-NEW matches; HOLD reserves 10000 -> 90000 (PS §10.1)")
    n.add(t2, r2, "PS §6: duplicate repeats the first answer")
    n.add(update(S, 4, 15, ruleset("R-2", ("R-ALL", 10, ALL_MULE))), ACK, "RL §1.8: compiled ruleset gets ACK")
    n.add(t3, r3, "PS §6: duplicate after a RULES_UPDATE still gets the first answer (old rules, old balance)")
    n.add(t3, r3, "PS §6: third copy, same answer")
    n.add(t2, r2, "PS §6: third copy of seq 2")
    n.add(transfer(S, 5, 20, "A-201", 5000), res("DECLINE", "MULE_ACTIVITY", 90000, ["R-ALL"], {}),
          "new rules apply to new events; duplicates above changed no money (balance still 90000)")
    n.add(start(S, [("A-201", 100000)], ruleset("R-1", ("R-BIG", 10, BIG50), ("R-NEW", 20, NEW_HOLD))), ACK,
          "PS §6: duplicate SESSION_START is answered like the first and resets nothing")
    n.add(transfer(S, 6, 25, "A-201", 1000), res("DECLINE", "MULE_ACTIVITY", 90000, ["R-ALL"], {}),
          "the duplicate SESSION_START did not restore R-1 or the opening balance")
    n.add(end(S, 7, 30), ACK, "PS §8.2")
    n.add(end(S, 7, 30), ACK, "PS §6: duplicate SESSION_END")
    n.save("01_duplicates.json")


def n02_payload_mismatch():
    S, n = "S-PM", Night("N02-payload-mismatch")
    n.add(start(S, [("A-202", 50000)], ruleset("R-1")), ACK, "PS §8.2; empty ruleset -> default APPROVE/NONE")
    t2 = transfer(S, 2, 5, "A-202", 1000)
    n.add(t2, ok(49000), "no rules: default APPROVE debits 1000 (PS §10.1)")
    bad = copy.deepcopy(t2)
    bad["amount"] = 2000
    n.err(bad, "PAYLOAD_MISMATCH", "PS §8.4: a seq we already have with a different payload")
    n.add(t2, ok(49000), "PS §6: the original payload still gets its stored answer")
    l3 = login(S, 3, 10, "A-202", True)
    n.add(l3, ACK, "PS §8.2")
    bad = copy.deepcopy(l3)
    bad["success"] = False
    n.err(bad, "PAYLOAD_MISMATCH", "PS §8.4: non-money events can mismatch too")
    n.add(transfer(S, 4, 15, "A-202", 1000), ok(48000), "the mismatched copy of seq 2 debited nothing")
    n.add(end(S, 5, 20), ACK, "PS §8.2")
    n.save("02_payload_mismatch.json")


def n03_out_of_order():
    S, n = "S-OOO", Night("N03-out-of-order")
    n.add(start(S, [("A-203", 80000)], ruleset("R-1", ("R-SIM", 10, SIM60))), ACK, "PS §8.2")
    n.add(login(S, 2, 10, "A-203"), ACK, "PS §8.2")
    b = n.block([4, 3])
    n.add(sim_swap(S, 3, 20, "A-203"), ACK, "sent after seq 4 in the same wave; must be applied first (PS §2)",
          block=b)
    n.add(transfer(S, 4, 35, "A-203", 25000),
          res("DECLINE", "ACCOUNT_TAKEOVER", 80000, ["R-SIM"], {"f.mins_since_sim_swap": 15}),
          "processed after seq 3: SIM swap 22:20 -> transfer 22:35 = 15 min <= 60 (RL §1.6 item 4)", block=b)
    b = n.block([7, 6, 5])
    n.add(transfer(S, 5, 90, "A-203", 1000), ok(79000, {"f.mins_since_sim_swap": 70}),
          "arrives last but is processed first: 90-20 = 70 min > 60, approve", block=b)
    n.add(sim_swap(S, 6, 91, "A-203"), ACK, "PS §8.2", block=b)
    n.add(transfer(S, 7, 100, "A-203", 2000),
          res("DECLINE", "ACCOUNT_TAKEOVER", 79000, ["R-SIM"], {"f.mins_since_sim_swap": 9}),
          "after seq 5's debit and seq 6's swap: 100-91 = 9 min", block=b)
    n.add(end(S, 8, 110), ACK, "PS §8.2")
    n.save("03_out_of_order.json")


def n04_gap_timeout():
    S, n = "S-GAP", Night("N04-drop-gap-timeout")
    n.add(start(S, [("A-204", 50000)], ruleset("R-1", ("R-SIM", 10, SIM60)), gap=1500), ACK, "PS §8.2")
    n.add(login(S, 2, 5, "A-204"), ACK, "PS §8.2")
    n.add(transfer(S, 4, 20, "A-204", 3000), ok(47000, {"f.mins_since_sim_swap": None}),
          "seq 3 is dropped: after gap_timeout_ms (1500) seq 4 is processed without it, so no SIM swap in "
          "history -> missing -> null, rule false (PS §6.2, RL §1.4, RL §1.6 item 1)",
          min_latency_ms=1200, max_latency_ms=8000)
    n.add(sim_swap(S, 3, 10, "A-204"), {"error": "STALE_SEQ"},
          "late copy >4 s after its slot was given up (PS §6.2, §8.4)", status=409, delay_ms=4500)
    n.add(transfer(S, 5, 30, "A-204", 1000), ok(46000, {"f.mins_since_sim_swap": None}),
          "the stale SIM swap was not stored (PS §8.4)")
    n.add(end(S, 6, 40), ACK, "PS §8.2")
    n.save("04_gap_timeout.json")


def n05_validation():
    S, n = "S-VAL", Night("N05-validation")
    n.add(start(S, [("A-205", 50000), ("A-206", 10000)], ruleset("R-1")), ACK, "PS §8.2")
    base = transfer(S, 2, 5, "A-205", 1000, memo=ABSENT)

    def bad(why, code, **changes):
        e = copy.deepcopy(base)
        for k, v in changes.items():
            if v is ABSENT:
                e.pop(k)
            else:
                e[k] = v
        n.err(e, code, why)

    n.err('{"session_id": "S-VAL", "seq": 2, "type": "TRANSFER"', "MALFORMED_JSON", "PS §8.4: not valid JSON")
    n.err("[" + json.dumps(base) + "]", "MALFORMED_JSON", "PS §8.4: valid JSON but not an object")
    bad("PS §8.4: required field absent", "MISSING_FIELD", amount=ABSENT)
    bad("PS §8.4: present with the value null", "MISSING_FIELD", amount=None)
    e = copy.deepcopy(base)
    del e["counterparty"]["first_seen"]
    n.err(e, "MISSING_FIELD", "PS §7.6: the first_seen key itself is required")
    bad("PS §8.4: non-positive amount", "INVALID_FIELD", amount=0)
    bad("PS §8.4: non-positive amount", "INVALID_FIELD", amount=-5)
    bad("PS §8.4: non-integer amount", "INVALID_FIELD", amount=5.5)
    bad("PS §8.4: wrong type (string)", "INVALID_FIELD", amount="500")
    bad("RL §1.4: booleans are not numbers", "INVALID_FIELD", amount=True)
    bad("PS §8.4: unknown rail", "INVALID_FIELD", rail="SWIFT")
    bad("PS §8.4: malformed timestamp", "INVALID_FIELD", ts="yesterday")
    e = login(S, 2, 5, "A-205")
    e["success"] = "true"
    n.err(e, "INVALID_FIELD", "PS §7.4: success is a boolean, not a string")
    bad("PS §8.4: type is not an event type", "UNKNOWN_TYPE", type="WIRE")
    bad("PS §8.4: session never had a SESSION_START", "UNKNOWN_SESSION", session_id="S-GHOST")
    bad("PS §8.4: account_id not in config.accounts", "UNKNOWN_ACCOUNT", account_id="A-999")
    n.err(transfer(S, 2, 5, "A-205", 1000, payee="A-998", rail="INTERNAL", memo=ABSENT), "UNKNOWN_ACCOUNT",
          "PS §8.4: INTERNAL counterparty not in config.accounts")
    n.add(base, ok(49000), "PS §8.4: invalid events took no turn and changed no state; memo absent is valid (§7.3)")
    n.add(transfer(S, 3, 10, "A-205", 1000, memo=None), ok(48000), "PS §7.3: memo null is valid")
    n.add(transfer(S, 4, 15, "A-205", 1000, first_seen=None), ok(47000), "PS §7.6: first_seen null is valid")
    t5 = transfer(S, 5, 20, "A-205", 2000, payee="A-206", rail="INTERNAL")
    e = copy.deepcopy(t5)
    e["amount"] = -1
    n.err(e, "INVALID_FIELD", "PS §8.4: invalid seq 5 does not take seq 5's turn")
    n.add(t5, ok(45000), "valid seq 5 processed normally; approved INTERNAL debits 2000")
    n.add(money("SALARY_CREDIT", S, 6, 25, "A-206", 1000), ok(13000),
          "PS §10.1: A-206 got the 2000 INTERNAL credit at once: 10000+2000+1000")
    n.add(end(S, 7, 30), ACK, "PS §8.2")
    n.save("05_validation.json")


def n06_ledger():
    S, n = "S-LED", Night("N06-ledger")
    n.add(start(S, [("A-210", 100000), ("A-211", 20000)],
                ruleset("R-1", ("R-DEC", 10, DEC70), ("R-HOLD", 20, hold_from(30000)))), ACK, "PS §8.2")
    n.add(transfer(S, 2, 5, "A-210", 75000), res("DECLINE", "ACCOUNT_TAKEOVER", 100000, ["R-DEC"], {}),
          "PS §10.1: DECLINE changes nothing")
    n.add(transfer(S, 3, 10, "A-210", 10000), ok(90000, {}), "PS §10.1: APPROVE debits")
    n.add(transfer(S, 4, 15, "A-210", 30000), res("HOLD", "SOCIAL_ENGINEERING_SCAM", 60000, ["R-HOLD"], {}),
          "PS §10.1: HOLD reserves, lowering the available balance")
    n.add(money("SALARY_CREDIT", S, 5, 20, "A-210", 5000), ok(65000), "PS §10.2 step 1: credit, no rules")
    n.add(money("REMITTANCE_IN", S, 6, 25, "A-210", 2500), ok(67500), "PS §10.2 step 1")
    n.add(money("MFS_CASHOUT", S, 7, 30, "A-210", 7500), ok(60000, {}), "PS §10.1: every other money type debits")
    n.add(money("BILL_PAY", S, 8, 35, "A-210", 1000), ok(59000, {}), "PS §10.1")
    n.add(money("CARD_TXN", S, 9, 40, "A-210", 500), ok(58500, {}), "PS §10.1")
    n.add(transfer(S, 10, 45, "A-210", 8500, payee="A-211", rail="INTERNAL"), ok(50000, {}),
          "PS §10.1: approved INTERNAL transfer")
    n.add(money("SALARY_CREDIT", S, 11, 50, "A-211", 1000), ok(29500),
          "PS §10.1: the receiver was credited at once: 20000+8500+1000")
    n.add(end(S, 12, 55), ACK, "PS §8.2")
    n.save("06_ledger.json")


def n07_insufficient_funds():
    S, n = "S-NSF", Night("N07-insufficient-funds")
    n.add(start(S, [("A-220", 10000)], ruleset("R-1", ("R-ANY", 10, hold_from(1, "mule activity")))), ACK, "PS §8.2")
    n.add(transfer(S, 2, 5, "A-220", 10001), res("DECLINE", "INSUFFICIENT_FUNDS", 10000),
          "PS §10.2 step 3: before the rules, so matched_rules [] and no facts")
    n.add(money("MFS_CASHOUT", S, 3, 10, "A-220", 15000), res("DECLINE", "INSUFFICIENT_FUNDS", 10000), "PS §10.2")
    n.add(transfer(S, 4, 15, "A-220", 10000), res("HOLD", "MULE_ACTIVITY", 0, ["R-ANY"], {}),
          "amount equal to the balance is not 'lower than': reaches rules, HOLD reserves all of it")
    n.add(money("CARD_TXN", S, 5, 20, "A-220", 1), res("DECLINE", "INSUFFICIENT_FUNDS", 0),
          "the hold lowered the available balance to 0 (PS §10.1)")
    n.add(end(S, 6, 25), ACK, "PS §8.2")
    n.save("07_insufficient_funds.json")


def n08_hold_capacity():
    S, n = "S-CAP", Night("N08-hold-capacity")
    n.add(start(S, [("A-230", 100000)], ruleset("R-1", ("R-HOLD", 10, hold_from(1000))), cap=2), ACK, "PS §8.2")
    hold = lambda bal: res("HOLD", "SOCIAL_ENGINEERING_SCAM", bal, ["R-HOLD"], {})
    over = lambda bal: res("APPROVE", "HOLD_CAPACITY_EXCEEDED", bal, ["R-HOLD"], {})
    n.add(transfer(S, 2, 5, "A-230", 1000), hold(99000), "hold 1 of 2 in the 22:00 hour")
    n.add(transfer(S, 3, 20, "A-230", 1000), hold(98000), "hold 2 of 2")
    n.add(transfer(S, 4, 40, "A-230", 2000), over(96000),
          "PS §10.2 step 5: capacity used -> APPROVE, matched_rules kept, amount debited")
    n.add(verdict(S, 5, 45, 2, "FRAUD"), ACK, "PS §10.4: releases seq 2's 1000 -> 97000")
    n.add(transfer(S, 6, 50, "A-230", 1000), over(96000), "PS §10.3: a resolved hold gives no capacity back")
    n.add(transfer(S, 7, 60, "A-230", 1000), hold(95000), "23:00:00 is a new Dhaka clock hour (PS §10.3)")
    n.add(transfer(S, 8, 70, "A-230", 1000), hold(94000), "hold 2 of 2 in the 23:00 hour")
    n.add(transfer(S, 9, 80, "A-230", 1000), over(93000), "PS §10.2 step 5")
    n.add(end(S, 10, 90), ACK, "PS §8.2")
    n.save("08_hold_capacity.json")


def n09_verdicts():
    S, n = "S-VER", Night("N09-analyst-verdicts")
    n.add(start(S, [("A-240", 100000), ("A-241", 5000)],
                ruleset("R-1", ("R-FRAUD", 5, FRAUD_PAYEE), ("R-HOLD", 10, hold_from(10000)))), ACK, "PS §8.2")
    hold = lambda bal: res("HOLD", "SOCIAL_ENGINEERING_SCAM", bal, ["R-HOLD"], {"counterparty.confirmed_fraud": False})
    mule = res("DECLINE", "MULE_ACTIVITY", 69500, ["R-FRAUD"], {"counterparty.confirmed_fraud": True})
    n.add(transfer(S, 2, 5, "A-240", 10000, payee="X-500"), hold(90000), "R-HOLD; confirmed_fraud false (RL §2)")
    n.add(verdict(S, 3, 10, 2, "FRAUD"), ACK, "PS §10.4: FRAUD on an open HOLD releases it -> 100000; X-500 flagged")
    n.add(verdict(S, 4, 12, 2, "LEGIT"), ACK, "PS §10.4: already resolved, no effect")
    n.add(transfer(S, 5, 15, "A-240", 10000, payee="X-600"), hold(90000), "second verdict did not debit: 100000-10000")
    n.add(verdict(S, 6, 20, 5, "LEGIT"), ACK, "PS §10.4: LEGIT captures; available stays 90000")
    n.add(transfer(S, 7, 25, "A-240", 20000, payee="A-241", rail="INTERNAL"), hold(70000), "held INTERNAL")
    n.add(money("SALARY_CREDIT", S, 8, 27, "A-241", 100), ok(5100), "PS §10.1: held INTERNAL not credited yet")
    n.add(verdict(S, 9, 30, 7, "LEGIT"), ACK, "PS §10.4: LEGIT on INTERNAL credits the receiver")
    n.add(money("SALARY_CREDIT", S, 10, 32, "A-241", 100), ok(25200), "5100+20000+100")
    n.add(transfer(S, 11, 35, "A-240", 500, payee="X-700"), ok(69500, {"counterparty.confirmed_fraud": False}),
          "below 10000: no rule matches")
    n.add(verdict(S, 12, 37, 11, "FRAUD"), ACK, "PS §10.4: no money effect on an APPROVE, but X-700 is now flagged")
    n.add(verdict(S, 13, 40, 14, "FRAUD"), ACK, "PS §10.4: verdict on a future seq has no effect")
    n.add(transfer(S, 14, 42, "A-240", 1000, payee="X-500"), mule, "PS §10.4: X-500 flagged by the verdict at seq 3")
    n.add(transfer(S, 15, 45, "A-240", 1000, payee="X-700"), mule, "PS §10.4: flagged whatever we decided")
    n.add(verdict(S, 16, 47, 14, "FRAUD"), ACK, "PS §10.4: verdict on a DECLINE, no money effect")
    n.add(money("MFS_CASHOUT", S, 17, 50, "A-240", 1000), ok(68500, {"counterparty.confirmed_fraud": None}),
          "RL §2: confirmed_fraud is TRANSFER only -> missing -> null")
    n.add(end(S, 18, 55), ACK, "PS §8.2")
    n.save("09_verdicts.json")


def n10_freeze():
    S, n = "S-FRZ", Night("N10-freeze")
    n.add(start(S, [("A-250", 100000)], ruleset("R-1", ("R-FRZ", 10, FRZ20))), ACK, "PS §8.2")
    frozen = lambda bal: res("DECLINE", "ACCOUNT_FROZEN", bal)
    n.add(transfer(S, 2, 5, "A-250", 5000), ok(95000, {}), "below 20000")
    n.add(transfer(S, 3, 10, "A-250", 25000), res("DECLINE", "ACCOUNT_TAKEOVER", 95000, ["R-FRZ"], {}, "A-250"),
          "PS §10.2 step 6: matched DECLINE rule with freeze -> FREEZE action")
    n.add(transfer(S, 4, 15, "A-250", 100), frozen(95000), "PS §10.5: declined at step 2")
    n.add(money("SALARY_CREDIT", S, 5, 20, "A-250", 3000), ok(98000), "PS §10.1: credited even when frozen")
    n.add(money("MFS_CASHOUT", S, 6, 25, "A-250", 200000), frozen(98000),
          "PS §10.2: step 2 (frozen) comes before step 3 (funds)")
    n.add(money("REMITTANCE_IN", S, 7, 30, "A-250", 2000), ok(100000), "PS §10.5")
    n.add(update(S, 8, 35, ruleset("R-2")), ACK, "RL §1.8")
    n.add(money("CARD_TXN", S, 9, 40, "A-250", 100), frozen(100000), "PS §10.5: a freeze cannot be undone")
    n.add(end(S, 10, 45), ACK, "PS §8.2")
    n.save("10_freeze.json")


def n11_isolation():
    A, B, n = "S-ISO-A", "S-ISO-B", Night("N11-isolation")
    n.add(start(A, [("A-260", 50000)], ruleset("R-1")), ACK, "PS §6: nights are fully isolated")
    n.add(start(B, [("A-260", 70000)], ruleset("R-1")), ACK, "same account id, different session and balance")
    b = n.block()
    n.add(transfer(A, 2, 5, "A-260", 10000), ok(40000), "session A only", block=b)
    n.add(transfer(B, 2, 5, "A-260", 10000), ok(60000), "session B only", block=b)
    n.add(transfer(A, 3, 6, "A-260", 5000), ok(35000), "session A only", block=b)
    n.add(transfer(B, 3, 6, "A-260", 20000), ok(40000), "session B only", block=b)
    b = n.block()
    n.add(transfer(A, 4, 7, "A-260", 35000), ok(0), "A spends exactly its balance", block=b)
    n.add(transfer(B, 4, 7, "A-260", 40001), res("DECLINE", "INSUFFICIENT_FUNDS", 40000), "B has 40000", block=b)
    n.add(end(A, 5, 10), ACK, "PS §8.2")
    n.add(end(B, 5, 10), ACK, "PS §8.2")
    n.save("11_isolation.json")


def n12_rush():
    S, n = "S-RUSH", Night("N12-concurrency-rush")
    n.add(start(S, [("A-270", 100000)], ruleset("R-1")), ACK, "PS §8.2")
    order = list(range(2, 32))
    random.Random(12).shuffle(order)
    b = n.block(order)
    for s in range(2, 32):  # floor(100000/7000) = 14 approvals: seqs 2..15, then 2000 left
        body = ok(100000 - 7000 * (s - 1), {}) if s <= 15 else res("DECLINE", "INSUFFICIENT_FUNDS", 2000)
        n.add(transfer(S, s, 10, "A-270", 7000, s=s), body,
              "PS §3 + §10.2: 30 concurrent same-account transfers equal sequential processing in seq order",
              block=b)
    n.add(end(S, 32, 20), ACK, "PS §8.2")
    n.save("12_concurrency_rush.json")


def n13_concurrent_duplicates():
    S, n = "S-CDUP", Night("N13-concurrent-duplicates")
    n.add(start(S, [("A-280", 30000)], ruleset("R-1")), ACK, "PS §8.2")
    b = n.block([3, 2])
    t2, t3 = transfer(S, 2, 5, "A-280", 20000), transfer(S, 3, 6, "A-280", 20000)
    for e, body in ((t2, ok(10000, {})), (t2, ok(10000, {})),
                    (t3, res("DECLINE", "INSUFFICIENT_FUNDS", 10000)), (t3, res("DECLINE", "INSUFFICIENT_FUNDS", 10000))):
        n.add(e, body, "PS §6: copies racing in one wave get one identical answer and one money effect", block=b)
    n.add(end(S, 4, 10), ACK, "PS §8.2")
    n.save("13_concurrent_duplicates.json")


def leaf(fact, op, value):
    return {"fact": fact, "op": op, "value": value}


def write_compiled_cache():
    """tests/compiled_rules.jsonl: every rule text of the nights, compiled by hand (RL §1). Start the server with
    RULES_CACHE pointing at it to test the engine without an LLM: nights then fail only on engine bugs."""
    amt = lambda n: leaf("event.amount", "gte", n)
    out = lambda when, d, r, stop, freeze=False: {"when": when, "decision": d, "reason": r, "freeze": freeze,
                                                   "stop": stop}
    sim60 = leaf("f.mins_since_sim_swap", "lte", 60)
    is_new = leaf("counterparty.is_new", "eq", True)
    rules = {
        BIG50: out(amt(50000), "DECLINE", "ACCOUNT_TAKEOVER", True),
        NEW_HOLD: out(is_new, "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
        ALL_MULE: out(amt(1), "DECLINE", "MULE_ACTIVITY", True),
        SIM60: out(sim60, "DECLINE", "ACCOUNT_TAKEOVER", True),
        FRAUD_PAYEE: out(leaf("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY", True),
        DEC70: out(amt(70000), "DECLINE", "ACCOUNT_TAKEOVER", True),
        FRZ20: out(amt(20000), "DECLINE", "ACCOUNT_TAKEOVER", True, freeze=True),
        hold_from(30000): out(amt(30000), "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
        hold_from(1, "mule activity"): out(amt(1), "HOLD", "MULE_ACTIVITY", False),
        hold_from(1000): out(amt(1000), "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
        hold_from(10000): out(amt(10000), "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
    }
    # Night 0 (P-03): both texts of R-ATO-02 and R-ATO-03 compile to RL §1.7's published answer
    ato02 = out({"all": [sim60, is_new, {"any": [amt(50000), leaf("f.out_count_10m", "gte", 1)]}]},
                "DECLINE", "ACCOUNT_TAKEOVER", True, freeze=True)
    ato03 = out({"all": [leaf("f.failed_logins_45m", "gte", 2), sim60]}, "HOLD", "ACCOUNT_TAKEOVER", False)
    # tests/nights/t01_ledger.json (teammate's night), by rule id
    t01 = {"R1": out(amt(50000), "DECLINE", "ACCOUNT_TAKEOVER", True, freeze=True),
           "R2": out(amt(20000), "HOLD", "MULE_ACTIVITY", False),
           "R3": out(leaf("event.memo", "contains_any", ["gift"]), "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
           "R4": out(leaf("f.out_count_10m", "gte", 2), "HOLD", "MULE_ACTIVITY", False),
           "R5": out(amt(1), "DECLINE", "CARD_TESTING", True)}
    by_id = {"R-ATO-02": ato02, "R-ATO-03": ato03, **t01}
    root = os.path.join(OUT, "..", "..")
    for f in ("problem_set/Night_Watch_Night_0.json", "tests/nights/t01_ledger.json"):
        with open(os.path.join(root, f), encoding="utf-8") as fh:
            for d in json.load(fh)["deliveries"]:
                e = d.get("event", {})
                rs = e.get("rules") or e.get("config", {}).get("rules")
                for r in (rs or {}).get("rules", []):
                    rules[r["text"]] = by_id[r["id"]]
    # The server ignores cache lines whose "p" is not the hash of its prompt (api/src/compiler.rs prompt_hash,
    # FNV-1a 64 over prompt.txt), so stamp the current one. Re-run this after any prompt change.
    h = 0xcbf29ce484222325
    with open(os.path.join(root, "api", "src", "prompt.txt"), "rb") as fh:
        for b in fh.read():
            h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    with open(os.path.join(OUT, "..", "compiled_rules.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for text, rule in rules.items():
            fh.write(json.dumps({"text": text, "p": f"{h:016x}", "rule": rule}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for fn in (n01_duplicates, n02_payload_mismatch, n03_out_of_order, n04_gap_timeout, n05_validation, n06_ledger,
               n07_insufficient_funds, n08_hold_capacity, n09_verdicts, n10_freeze, n11_isolation, n12_rush,
               n13_concurrent_duplicates):
        fn()
    write_compiled_cache()
    print("wrote", OUT)
