# Issue #1: Night simulator and hand-checked synthetic nights

Branch: `issue1`. Open problems and spec ambiguities are in [issues.md](issues.md).

## What was added

| File | What it does |
|---|---|
| `tools/nightsim.py` | Replays nights against `POST /decide` and diffs every response field by field, the way the grader does. Python 3, stdlib only. |
| `tests/nights/01..13_*.json` | 13 synthetic nights in the Night 0 format. Each one targets one behaviour, and every delivery has a `why` that cites the spec. |
| `tools/make_nights.py` | Generates `tests/nights/*.json`. Expected answers are hand-written literals; only envelopes (timestamps, customer blocks) are generated. Edit this file, not the JSON. |
| `tools/test_nightsim.py` | Self-test with no real server. An oracle replays the expected answers, so every night must PASS. One corrupted expectation must FAIL, and the lint must catch a duplicate that expects a different answer. |

## How to run

```
py -3 tools/nightsim.py --url http://127.0.0.1:18080 problem_set/Night_Watch_Night_0.json tests/nights/*.json
py -3 tools/nightsim.py --parallel 8 --url ... tests/nights/*.json   # Part C: load, reports p50/p99
py -3 tools/nightsim.py --lint tests/nights/*.json                   # checks the night files only
py -3 tools/test_nightsim.py                                          # self-test of the harness
py -3 tools/make_nights.py                                            # rebuild the nights after editing
```

Output is one PASS/FAIL line per night. Each failure shows `seq`, the delivery index, the field, and expected vs got. The exit code is 1 on any failure.

## nightsim behaviour (Part A and Part C)
- **`seq` waves** are sent one at a time: each waits for its response before the next is sent.
- **`ooo` deliveries that share a `block`** are sent concurrently, spread over at most `--stagger-ms` (100). They go out in the order given by `waves[block].order`. Night 0 lists seq 3 before seq 4 but `waves` says `[4, 3]`, so taking the listed order would never send anything out of order. The self-test asserts that seq 4 is sent first.
- **Compared:** the HTTP status first. For error bodies, `error`. Otherwise `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after` (missing = null), and each expected `facts` key (missing = null).
  - `explanation` is never compared.
  - Values are compared as canonical JSON, so `5` ≠ `5.0` and `true` ≠ `1`.
- **Session ids:** every run maps each original `session_id` to a fresh random one. You can rerun against a live server, and the isolation night's two sessions stay separate.
- **Latency:**
  - A request slower than 2 s fails (Part C).
  - Gap waits (marked `min_latency_ms`), SESSION_START and RULES_UPDATE are allowed up to 8 s instead, since rule compiling counts toward the 8 s limit (RL §1.8). They are left out of p50/p99.
  - The client timeout is 9 s, so a hung server shows up as a failure, not a hang.
- **Extra delivery keys** beyond the Night 0 format:
  - `raw`: a literal body, used for broken JSON.
  - `delay_ms`: wait before sending.
  - `min_latency_ms` / `max_latency_ms`: latency bounds.
  - `why`: the spec citation.
  - nightsim also sends an `X-Nightsim-Delivery` header, which only the self-test oracle uses.
- **`--lint` checks:**
  - A duplicate (same session, seq and payload) must expect the same answer.
  - The same seq with a new payload must expect `PAYLOAD_MISMATCH`.
  - `ts` must strictly increase with seq.
  - `received_at` must be ≥ `ts`.
  - Every delivery must have a `why`.

## Synthetic nights (Part B); the issue's 12 items, plus one more

| # | File | Covers |
|---|---|---|
| 1 | `01_duplicates` | Seq sent 2× and 3×, also after a RULES_UPDATE (old rules and old balance repeated). Duplicate SESSION_START does not reset rules or balance. Duplicate SESSION_END. |
| 2 | `02_payload_mismatch` | Different amount → 409. Original still answers. A mismatch on a LOGIN. The mismatch debits nothing. |
| 3 | `03_out_of_order` | Waves `[4,3]` (SIM swap then transfer, `f.mins_since_sim_swap` = 15) and `[7,6,5]` (debit order plus a fresh swap). |
| 4 | `04_gap_timeout` | Seq 3 dropped: seq 4 is answered after about 1.5 s without it (fact = null). Late seq 3 after 4.5 s → `STALE_SEQ`. The stale event is not stored. |
| 5 | `05_validation` | `MALFORMED_JSON` ×2, `MISSING_FIELD` ×3 (including absent `first_seen`), `INVALID_FIELD` ×8 (0, -5, 5.5, "500", `true`, SWIFT, "yesterday", success "true"), `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT` ×2. An invalid seq does not take the turn. Absent or null memo, null `first_seen`. INTERNAL credit. |
| 6 | `06_ledger` | APPROVE debits, HOLD reserves, DECLINE no change. SALARY/REMITTANCE credit. MFS/BILL/CARD debit. INTERNAL credits the receiver at once. |
| 7 | `07_insufficient_funds` | amount > balance → `INSUFFICIENT_FUNDS`, no rules. amount == balance reaches the rules. A HOLD lowers the available balance to 0. |
| 8 | `08_hold_capacity` | Capacity 2: third HOLD → `APPROVE [HOLD_CAPACITY_EXCEEDED]` (debited, matched_rules kept). FRAUD gives no capacity back. New Dhaka hour at 23:00:00. |
| 9 | `09_verdicts` | FRAUD releases, LEGIT captures, second verdict ignored, LEGIT on INTERNAL credits the receiver. Verdict on an APPROVE, a future seq or a DECLINE has no money effect. FRAUD flags the payee (`counterparty.confirmed_fraud`), and the fact is null on non-transfers. |
| 10 | `10_freeze` | Freeze action, then money-out `ACCOUNT_FROZEN` (before funds), incoming still credits, RULES_UPDATE does not unfreeze. |
| 11 | `11_isolation` | Two sessions with the same account id and different balances, interleaved concurrently. |
| 12 | `12_concurrency_rush` | 30 concurrent transfers of 7000 on 100000, shuffled send order. Seqs 2–15 approve and seqs 16–31 get `INSUFFICIENT_FUNDS`, with 2000 left. |
| 13 | `13_concurrent_duplicates` | Copies of the same seq racing in one wave get one identical answer and one money effect. |

Rule texts use very simple English that follows the conventions in Rule Language §1.7. Each night is built so that at most one rule can match any event.

## Verification done
- **Self-test:** `py -3 tools/test_nightsim.py` passes.
  - The oracle passes every night: Night 0, my 13, and the teammate's `t01_ledger`.
  - The corrupted expectation fails as expected, and the lint catches the bad duplicate.
- **Lint:** `--lint` is clean on all files.
- **Against the real engine:** `origin/main` @ `327da34`, release build, local, port 18080.
  - **Without LLM keys** (no `env` file on this machine), 6/15 pass: 02, 04, 05, 11, 12, 13. Every night with rules fails, because nothing compiles and no rule ever matches. That's expected, not an engine bug.
  - **With the rules compiled by hand,** 15/15 pass, including Night 0. I started the server with `RULES_CACHE` pointing at a copy of `tests/compiled_rules.jsonl`. Night 0's compiled rules are the published RL §1.7 answer.
  - I repeated the run 5× with `--parallel 15`: 15/15 every time, `/decide` p50 about 7 ms and p99 155–190 ms. The p99 comes from out-of-order waves waiting up to 100 ms for the missing seq.
- **No engine fixes were needed.** No night found a bug in ordering, idempotency, ledger, concurrency or validation.
- **Not covered:** live LLM rule compilation. With a real `env`, run nightsim without `RULES_CACHE`; any new failure is then a compile problem (issue #2), not the engine.

To test the engine without an LLM:
```
RULES_CACHE=$PWD/tests/compiled_rules.jsonl PORT=18080 api/target/release/api   # use a copy if you will compile live
py -3 tools/nightsim.py --url http://127.0.0.1:18080 problem_set/Night_Watch_Night_0.json tests/nights/*.json
```
`tests/compiled_rules.jsonl` is written by `tools/make_nights.py`: every rule text of the nights, compiled by hand.
