---
name: verify-api
description: The hidden-test hunt for the Night Watch API. Exhaustively verify against RULES.md and the problem statement before every deploy and before freezing - night replay, ordering and race stress, validation-order matrix, ledger facts, feature windows, compiler accuracy, live URL. Edge cases decide the winner; run this until every gate is green.
---

# /verify-api — prove it, don't assume it

The grader streams simulated nights and grades **every field of every reply**. Hidden tests
are the public night's siblings: same endpoints, nastier deliveries, nastier rule texts.
Every gate below must be GREEN. Record the verdict of each gate in `VERIFY.md` (overwrite
each run) so the state is visible.

## Gate 0 — coverage map (once, then after every rule change)

Build this table in `VERIFY.md`, one row per rule in `RULES.md`:

```
rule id | what it fixes | checked by | status
```

`RULES.md` has R1–R25. A rule with no check is a hole, because the hidden tests are written
from the same source lines. Cover at minimum:

- R1 `/health` · R2 non-money ACK · R3–R6 validation · R7–R9 session/account/no-turn
- R10–R15 ordering, idempotency, stale, mismatch, no-422
- R16–R22 bank mechanics · R23–R25 facts, history, operators

## Gate 1 — night replay, field by field

```
py -3 tools/replay.py --url http://127.0.0.1:18080 problem_set/Night_Watch_Night_0.json tests/nights/*.json
```

`replay.py` takes the URL via `--url`; `stress.py` and `compile_probe.py` take it as the first
positional argument. Mixing them up silently points a tool at a file named like a URL.

This diffs the five graded fields (`decision`, `reason_codes`, `matched_rules`, `actions`,
`balance_after`) against the official expectations, delivery order included. It also fails on
a delivery slower than 7.5 s.

Run it **against the deployed URL** too, before freezing:
`py -3 tools/replay.py --url https://<app>.azurewebsites.net problem_set/Night_Watch_Night_0.json`

The night file exercises out-of-order blocks and duplicates, so this one file covers a lot of
Gate 2. Read the failure text: it names the `seq` and the `type` of the offending delivery.

## Gate 2 — ordering, idempotency, races

```
py -3 tools/stress.py
```

Already written for this service. It proves:

- a seq **ahead** of the window is held until its turn, then answered;
- **gap timeout**: a missing seq is given up after `gap_timeout_ms` (1500 ms) and the held
  events are then answered (R11);
- a **late** copy of a given-up seq → `409 STALE_SEQ` (R13);
- the same seq with a **different payload** → `409 PAYLOAD_MISMATCH` (R12);
- a **duplicate of a still-pending** seq follows the same rule;
- a **30-way rush** on one account resolves exactly as if sequential: exactly the affordable
  number of `APPROVE`s, and in seq order (R10 + R21 concurrency);
- **8 parallel nights** produce identical balances — nights never share state;
- max latency under the rush stays under 3 s.

Extend it when you add behaviour. A new ordering rule needs a new check here.

## Gate 3 — the validation-order matrix (R3–R9)

This is where lazy implementations lose marks. Send **one body with two errors** at a time and
confirm the status and code follow the spec's precedence: JSON parse → required/type → value
rules → session exists → account exists.

| Body | Expected |
|---|---|
| not JSON / not an object (`[]`, `null`, `5`, `{"a":`) | `400 MALFORMED_JSON` |
| valid JSON, `session_id` absent | `400 MISSING_FIELD` |
| valid JSON, `session_id: null` | `400 MISSING_FIELD` |
| valid JSON, `seq: "1"` (string) | `400 INVALID_FIELD` |
| valid JSON, `seq: 0` or `-1` | `400 INVALID_FIELD` |
| valid JSON, `type: "NOT_A_TYPE"` | `400 UNKNOWN_TYPE` |
| valid JSON, `type: 5` (not a string) | `400 INVALID_FIELD` (assumption A2) |
| `ts` not `YYYY-MM-DDTHH:MM:SS±HH:MM`/`Z`, or an impossible date | `400 INVALID_FIELD` |
| `amount: 5.0` / `"5"` / `0` / `-1` | `400 INVALID_FIELD` |
| enum field with a value outside the set | `400 INVALID_FIELD` |
| `counterparty.first_seen` key absent | `400 MISSING_FIELD` (its value may be null) |
| no `SESSION_START` for the session yet | `400 UNKNOWN_SESSION` |
| money event whose `account_id` is not in `config.accounts` | `400 UNKNOWN_ACCOUNT` |
| INTERNAL transfer whose counterparty is not in `config.accounts` | `400 UNKNOWN_ACCOUNT` |
| anything valid | `200`, never `422` |

Also assert: a `400` **changes nothing** and **does not take its seq's turn** (R9). Send a bad
event at seq 3, then a good one at seq 3 — the second must be processed normally, not
rejected as stale.

## Gate 4 — bank mechanics (R16–R22)

Prove each of these with a scripted sequence, not by reading the code:

- money **in** (`SALARY_CREDIT`, `REMITTANCE_IN`) is credited **even into a frozen account**,
  with no rules and no facts (R16);
- money **out** order: frozen → `DECLINE ["ACCOUNT_FROZEN"]`; then available < amount →
  `DECLINE ["INSUFFICIENT_FUNDS"]`; **equal** amount is allowed; then the rules run (R17);
- rules evaluate in `(priority asc, id asc by codepoint)`; a matching rule with `stop` ends
  evaluation; no match → the default decision and `[default.reason]` (R18);
- several matched rules → **the most severe decision wins** (DECLINE > HOLD > APPROVE) and
  `reason_codes` lists reasons in evaluation order, de-duplicated, `NONE` dropped (A1);
- a final HOLD **reserves** the amount; APPROVE debits it; an INTERNAL transfer also credits
  the payee immediately; DECLINE does nothing (R21);
- `balance_after` is the available balance **after** the event (R21);
- hold capacity is per **clock hour of `ts`** (Dhaka); when the hour is used up the result is
  `APPROVE ["HOLD_CAPACITY_EXCEEDED"]` and `matched_rules` is **kept** (R19);
- a final DECLINE from a matched rule with `freeze` → `actions: [{"type":"FREEZE", ...}]` and
  the freeze lasts the rest of the night (R20);
- `ANALYST_VERDICT` on an open HOLD: FRAUD → release, LEGIT → capture (and credit the payee
  if INTERNAL); FRAUD on any processed TRANSFER marks the payee `confirmed_fraud` (R22).

## Gate 5 — facts, history, features (R23–R25)

- `facts` carries **every** non-`event.*` fact read by any enabled rule, with `null` when
  missing; unknown names are echoed as `null`; responses that never reached the rule engine
  omit `facts` entirely (R23).
- History = every valid, processed, non-duplicate event in seq order, whatever it decided (R24).
- Windows are `[t−W·60, t]`, **both ends included** (R24).
- "Current also counts" only for `agents_90m`, `card_max_120m`, `cp_senders_30m`,
  `senders_15m`, `senders_to_cp_60m`, `out_sum_30m_inc` (R24).
- If the current event lacks the key value, the feature is `null` (R24).
- Operators are strictly typed; **every operator except `is_missing` is false on a missing or
  null fact**, `neq` and `not_in` included (R25).
- `contains_any` compares after **NFC and lower-casing** (R25).

## Gate 6 — rule compiler accuracy

```
py -3 tools/compile_probe.py
```

Prints each probe text and its compiled tree. Compare against `tests/rules_corpus.jsonl`
(93 rules with expected trees). To score a whole corpus, compare the **canonicalized** trees:
`all`/`any` flattened, single-child groups unwrapped, children sorted. The same
canonicalization lives in `api/src/compiler.rs` — reuse it, do not invent a second one.

The corpus is the golden set. Add a rule to it whenever you add a phrasing to the prompt:
`tests/rules_corpus.jsonl`, one JSON object per line, `{"text", "expected", "tags"}`.

**A rule that fails to compile is skipped, never a 5xx** (R15). Check that a garbage rule
text yields "skipped" and a valid response, not a crash.

## Gate 7 — live URL

After `/azure-deploy`:

```
bash scripts/smoke.sh https://<app>.azurewebsites.net
```

- `/health` cold: `az webapp restart` **before the deadline only**. It must answer within the
  readiness limit with **empty state**.
- Prod state persists between runs, so expect offsets in balances and seq numbers.
- `LLM_MODE=live` in prod with `llm_cache.jsonl` preloaded. With **all providers failing**
  (`LLM_PROVIDERS=` empty) every response must still be a valid fallback, never a 5xx.

## Gate 8 — final sweep (before freeze)

- `rust-axum` §7 anti-pattern grep over `api/src`.
- `spec-auditor` agent: every MISMATCH fixed or justified in Assumptions.
- `adversary` agent for anything Gate 1–6 does not cover.
- `VERIFY.md` shows all gates GREEN, with the date and the commit.
- `bash scripts/freeze.sh` — after this, **never** deploy, restart or change app settings.

## Rules

- Never change a test to make it pass without quoting the PS/RL line that proves the test wrong.
- A bug found in one rule → grep the same pattern across all rules. Hidden tests hit every
  event type the same way.
- Where PS/RL are silent, take the most literal reading and log it in `RULES.md` Assumptions.
