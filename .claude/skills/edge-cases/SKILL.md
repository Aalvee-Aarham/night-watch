---
name: edge-cases
description: Derive hidden-test edge cases for the Night Watch API from RULES.md and the problem statement, and write them as checks against tools/replay.py and tools/stress.py. Use whenever a rule changes. Costs no LLM tokens beyond writing the tests.
---

# /edge-cases — Night Watch edge checklist

For EACH rule in `RULES.md` (R1–R25), walk the checklist below and write a check for every
line that applies. This repo has **no Hurl files** — the checks go into `tools/stress.py`
(ordering, validation, ledger) or a new script under `tools/`.

## Checklist

**Envelope (R4, R5)**
- each of `session_id`, `seq`, `type`, `ts`, `received_at`: absent → `MISSING_FIELD`;
  `null` → `MISSING_FIELD`; wrong type → `INVALID_FIELD`; one at a time.
- `seq` as `1.0`, `"1"`, `true`, `0`, `-1`, `2^63`, `2^63-1`.
- `type` as `5`, `null`, `""`, a valid type in the wrong case (`session_start` vs
  `SESSION_START`), a type outside the 15.
- `ts` / `received_at`: `2026-12-10T23:00:00+06:00` · `...Z` · `...+00:00` · missing offset
  · `2026-12-10 23:00:00` (space) · `2026-12-10T23:00:00.500Z` (fractional) · `2026-13-01T00:00:00Z`
  (month 13) · `2026-02-30T00:00:00Z` (impossible day) · `2026-12-10T25:00:00Z` (hour 25) ·
  `2026-12-10T23:60:00Z` (minute 60) · empty string.

**Body shape (R3)**
- not JSON (`{"a":`) · `[]` · `null` · `5` · `"str"` · empty body · 2 MB body.
- unknown extra fields → must be **ignored**, not rejected.
- missing and wrong `Content-Type` → **ignored** (the spec ignores it), still `200`.

**Per-type fields (R6)**
- each required field of each of the 15 event types: absent → `MISSING_FIELD`.
- `amount`: `5.0` · `"5"` · `0` · `-1` · `2^63` · `1.5` → `INVALID_FIELD` when an int ≥ 1
  is required.
- enum fields (`segment`, `age_band`, `rail`, `entry_mode`, `verdict`): a value outside the
  set → `INVALID_FIELD`.
- `memo`: absent is fine, `null` is fine, `""` is fine, a 10k-char string, emoji, RTL,
  Bengali script.
- `counterparty.first_seen`: **key absent** → `MISSING_FIELD`; **value `null`** → fine; an
  invalid date → `INVALID_FIELD`.

**Session and account (R7, R8)**
- a non-`SESSION_START` before the session exists → `UNKNOWN_SESSION`.
- a money event whose `account_id` is not in `config.accounts` → `UNKNOWN_ACCOUNT`.
- an INTERNAL transfer whose counterparty `account_id` is not in `config.accounts` →
  `UNKNOWN_ACCOUNT`.
- a non-money event with an unknown account → **not** `UNKNOWN_ACCOUNT`.

**Ordering and idempotency (R10–R14)**
- seq **ahead** of the window → held, then answered.
- a **gap** that never fills → given up after `gap_timeout_ms` (1500 ms); test 1499 ms vs
  1501 ms vs 2000 ms.
- a **late** copy of a given-up seq → `409 STALE_SEQ`.
- the same seq with the **same** payload (ignoring `received_at`) → the identical stored reply.
- the same seq with a **different** payload → `409 PAYLOAD_MISMATCH`.
- a duplicate of a seq that is **still pending** → same rule as above.
- a repeated `SESSION_START` with the same payload → stored ACK; different payload → `409`.
- an **invalid (400)** event must not take its seq's turn: send a bad event at seq 3, then a
  good one at seq 3 → the good one is processed normally.

**Bank mechanics (R16–R22)**
- money in **into a frozen account** → still credited, `APPROVE ["NONE"]`, no rules, no facts.
- money out on a **frozen** account → `DECLINE ["ACCOUNT_FROZEN"]`.
- money out with available **< amount** → `DECLINE ["INSUFFICIENT_FUNDS"]`; available **==**
  amount → allowed.
- a HOLD reserves the amount; the next money-out sees the reduced available balance.
- hold capacity: `hold_capacity_per_hour` holds in one clock hour → the next HOLD becomes
  `APPROVE ["HOLD_CAPACITY_EXCEEDED"]` with `matched_rules` kept; a HOLD in the **next** hour
  is fine (capacity is per clock hour of `ts`).
- a matched DECLINE rule with freeze → `actions: [{"type":"FREEZE","account_id":…}]`, and the
  freeze applies to the rest of the night.
- ANALYST_VERDICT on an open HOLD: FRAUD → release (the balance is restored); LEGIT → capture
  (the amount is debited, and an INTERNAL transfer credits the payee).
- FRAUD on any processed TRANSFER → the payee is marked `confirmed_fraud`, so a later rule on
  `counterparty.confirmed_fraud` matches.
- `balance_after` is the balance **after** the event, not before.

**Facts, history, features (R23–R25)**
- a fact that does not exist → `null` in `facts`, and the rule leaf is **false**.
- `is_missing` on a missing fact → **true**; every other operator on a missing fact → **false**
  (`neq` and `not_in` included).
- a window boundary: an event exactly `W` minutes earlier is **inside** `[t−W·60, t]`; exactly
  `W+1` minutes earlier is **outside**.
- "current also counts" only for `agents_90m`, `card_max_120m`, `cp_senders_30m`,
  `senders_15m`, `senders_to_cp_60m`, `out_sum_30m_inc` — test one that counts and one that
  does not.
- a non-`event.*` fact that is missing → `null`; an **unknown** fact name → echoed as `null`.
- `contains_any` with different case (`LOTTERY` vs `lottery`) and with NFC variants
  (`"café"` vs `"café"`) → must match.
- `facts` is **absent** (not `null`) when the response never reached the rule engine.

**Rule text (compiler)**
- an empty list of conditions → always true → APPROVE.
- a rule whose outcome is APPROVE with **no fraud reason** → `reason: "NONE"`.
- "don't check any further rules" → `stop: true`; "keep checking the rest" → `stop: false`.
- "freeze the account" → `freeze: true`.
- Bengali text (`"পুরস্কার"`) and quoted strings (`"7000"`) must compile.
- a rule that cannot compile → **skipped**, not a 5xx, and the night still answers.

## Writing a check

Add to `tools/stress.py` (ordering, validation, ledger) or a new `tools/<name>.py`. Follow the
existing style: a `check(label, condition, detail)` helper that prints PASS/FAIL, and
`sys.exit(0 if ok else 1)` at the end so `scripts/check.sh` fails on a regression.

```
check("mismatch -> 409", (st, b) == (409, {"error": "PAYLOAD_MISMATCH"}), b)
```

## Rules

- Every check traces to a `RULES.md` line or a PS/RL line. Quote it in a comment.
- Where the spec is silent, do **not** invent a specific status. Assert only that it is not a
  5xx and that the body is JSON.
- A failing check means either a bug or a wrong check. Read `RULES.md` before changing code.
