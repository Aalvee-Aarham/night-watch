# Night Watch: implemented rules and interpretations

Source of truth: `problem_set/Night_Watch_Problem_Statement.pdf` (PS) and `problem_set/Night_Watch_Rule_Language.pdf` (RL).

## Endpoints
- R1 `GET /health` → `200 {"status":"ok"}`.
- R2 `POST /decide`: one event per request. Non-money events → `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.

## Validation (PS §7, §8.4). Checked in this order; status is always 400 unless noted
- R3 The body isn't JSON or isn't an object → `MALFORMED_JSON`. Content-Type is ignored.
- R4 Envelope fields `session_id`(str), `seq`(int ≥1), `type`(str), `ts`, `received_at`:
  - absent or null → `MISSING_FIELD`;
  - wrong type → `INVALID_FIELD`;
  - a type outside the 15 event types → `UNKNOWN_TYPE`.
- R5 Timestamp format is `YYYY-MM-DDTHH:MM:SS±HH:MM` (or `Z`), with real calendar values. Anything else → `INVALID_FIELD`.
- R6 Per-type required fields, as listed in PS §7.3–7.7:
  - Enums are validated: segment, age_band, rail, entry_mode, verdict.
  - `amount` must be an integer ≥1. `5.0`, `"5"`, 0 and negatives → `INVALID_FIELD`.
  - `memo` may be absent or null.
  - The `counterparty.first_seen` key is required (absent → `MISSING_FIELD`), but its value may be null or a valid date.
- R7 Then: no SESSION_START for this session → `UNKNOWN_SESSION`.
- R8 Then: a money event's `account_id`, or the counterparty of an INTERNAL transfer, isn't in `config.accounts` → `UNKNOWN_ACCOUNT`.
- R9 An invalid (400) event changes nothing and does not take its seq's turn.

## Ordering and idempotency (PS §6)
- R10 Each night processes events strictly in seq order. An early event is held until the gap before it is filled.
- R11 Gap timeout: a missing seq is given up once the oldest held event has waited `gap_timeout_ms` (1500 ms). The held events are then processed and answered.
- R12 A seq already processed with the same payload (compared **without** `received_at`) gets the identical stored response, even after a rules change. With a different payload → `409 PAYLOAD_MISMATCH`. The same rules apply to a seq still waiting in the buffer.
- R13 A seq the night has moved past without processing it → `409 STALE_SEQ`.
- R14 A SESSION_START repeated with the same payload → stored ACK. With a different payload → 409 `PAYLOAD_MISMATCH`.
- R15 We never answer 422. A rule that fails to compile is skipped, retried in the background, and picked up as soon as it compiles. PS §8.4 says 422 is never the expected answer.

## Bank mechanics (PS §10)
- R16 Money in (SALARY_CREDIT, REMITTANCE_IN) is always credited, even into a frozen account → `APPROVE ["NONE"]`, with no rules and no facts.
- R17 Money out goes through: frozen → `DECLINE ["ACCOUNT_FROZEN"]`; available < amount → `DECLINE ["INSUFFICIENT_FUNDS"]` (equal is allowed); then the rules.
- R18 Rules: enabled rules sorted by (priority asc, id asc by codepoint).
  - Each matching rule is appended to `matched_rules`. A matching rule with `stop` ends evaluation.
  - No match → the default decision and `[default.reason]`.
  - **Assumption A1:** with several matches, the most severe decision wins (DECLINE > HOLD > APPROVE). `reason_codes` lists the matched rules' reasons in evaluation order, de-duplicated, with NONE dropped; it is `["NONE"]` if nothing is left.
- R19 Hold capacity: a final HOLD uses one unit of the clock hour of its `ts`. When the hour is used up → `APPROVE ["HOLD_CAPACITY_EXCEEDED"]` and `matched_rules` is kept.
- R20 Freeze: the final decision is DECLINE and a matched DECLINE rule has freeze → `actions:[{"type":"FREEZE","account_id":…}]`. The freeze lasts the rest of the night.
- R21 Ledger effects:
  - APPROVE debits the amount. An INTERNAL transfer also credits the payee immediately.
  - HOLD reserves the amount.
  - DECLINE does nothing.
  - `balance_after` is the account's available balance after the event.
- R22 ANALYST_VERDICT on an open HOLD: FRAUD → release, LEGIT → capture (and credit the payee if INTERNAL). Otherwise there's no money effect. FRAUD on any processed TRANSFER also marks its payee as `confirmed_fraud`.

## Facts and features (RL §1.4–1.6, §2)
- R23 `facts` carries every non-`event.*` fact read by any enabled rule, with null when missing. Unknown names are echoed as null. Responses that didn't reach the rule engine omit `facts`.
- R24 History is every valid, processed, non-duplicate event in seq order, whatever decision it got.
  - Windows are `[t−W·60, t]` with both ends included.
  - "since" values are whole minutes, rounded down.
  - If the current event lacks the key value, the feature is null.
  - "Current also counts" is applied only where the table says so: `agents_90m`, `card_max_120m`, `cp_senders_30m`, `senders_15m`, `senders_to_cp_60m`, `out_sum_30m_inc`.
- R25 Operators are strictly typed. Every operator except `is_missing` is false on a missing or null fact, including `neq` and `not_in`. `contains_any` compares after NFC and lower-casing.

## Assumptions to revisit if Night 0 or new info contradicts them
- A1 (above): how several matched rules combine.
- A2: `type` that isn't a string → `INVALID_FIELD` (rather than `UNKNOWN_TYPE`).
- A3: `received_at` is ignored when comparing duplicates.
- A4: `in` / `not_in` with a value that is not an array -> the leaf is false (both). The spec is silent; json-rules-engine would do a substring test on a string, which we don't. The compiler now rejects such a tree, so this only matters for hand-written rules.
- A5: gt/gte/lt/lte compare integers only (money is integer minor units). A non-integer value is false; the compiler rejects it.
- A6: a fact name that isn't `event.*`, a built-in or a keyword-table `f.*` is missing. The compiler flags an invented `f.*` name, or a keyword whose window the text never says (a nearest-window guess), and asks the model once to fix it. If the fix fails, the fact becomes `unknown.<name>`, which the prompt and RL §1.6 require for a concept with no keyword.
- A7: a timestamp with any valid offset or `Z` is accepted and converted to the instant (PS §7.2 says the grader always sends +06:00). Only garbage or impossible dates are INVALID_FIELD.
- A8: a seq far ahead of the night is not an error; it waits for the gap timeout like any out-of-order event, and the skipped seqs become STALE_SEQ.
- A9: SESSION_START is not checked to be seq 1, and a negative opening balance is accepted (spec silent; the grader always sends seq 1 and real balances).
- A10: a body over 2 MB gets axum's plain-text 413 (not JSON). The grader's events are far smaller.
