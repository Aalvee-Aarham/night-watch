# Ordering, idempotency, gap timeout, concurrency and ledger: edge cases for Night Watch

Notation used below. `Sk` = send the valid event with seq k. `[5,4]` = an out-of-order wave sent concurrently in that order, stagger at most 100 ms. `dup k` = resend seq k with the same payload. `k'` = seq k with a different payload. `x2`/`x30` = that many copies sent in parallel. Baseline night B for the ledger cases: `A-1` balance 10000, `A-2` balance 5000, `hold_capacity_per_hour: 1`, `gap_timeout_ms: 1500`. The rules include one that HOLDs at amount ≥ 7000 and one that DECLINEs with freeze at amount ≥ 9500. Default APPROVE. Rule texts are written in English per Rule Language §1.7.

"Spec" means `_spec_problem_statement.txt` in this folder. "RL" means `_spec_rule_language.txt` in this folder. Section numbers below are the spec's own.

## Q1. What failure modes do resequencers and idempotency layers commonly have, and which concrete ordering, idempotency and gap tests follow from them?

### Takeaway
Resequencer libraries define a gap timeout but leave the hard parts unspecified: when the timer starts, what happens with several gaps, and how duplicates and late arrivals are handled. Our spec settles most of these. The edge cases worth testing are the ones where a generic design differs from the spec:
- storing 400s as idempotent results;
- restarting the gap clock on every arrival;
- timing several gaps one after another until the 8 s HTTP timeout is hit;
- processing in arrival order instead of seq order;
- treating a pending or invalid copy wrongly.

### Cited Findings
**Resequencers**
- Apache Camel's stream resequencer holds message 5 "until message 4 arrives (or a timeout occurs)". When the timeout fires it "disregards the current expected sequence number, and moves to the next expected number". It sends messages "as soon as possible when a message with the next expected sequence number arrived" — [Apache Camel Resequence EIP](https://camel.apache.org/components/latest/eips/resequence-eip.html)
- Camel's docs do NOT say when the gap timer starts, whether it is per message or per gap, or how it behaves across several gaps. This is the classic ambiguity. — [Apache Camel Resequence EIP](https://camel.apache.org/components/latest/eips/resequence-eip.html)
- In Camel, a late message is only rejected when `rejectOld` is enabled: "will throw a MessageRejectedException when an incoming Exchange is older" than the last delivered one. By default the behaviour for a late message is undocumented. This is the analogue of our `409 STALE_SEQ`. — [Apache Camel Resequence EIP](https://camel.apache.org/components/latest/eips/resequence-eip.html)
- Camel needs every message to have "a unique sequence number for which a predecessor and a successor are known". A timeout that is short relative to the real delays raises "the probability for out-of-sequence messages delivered". Batch-mode defaults keep only the last message when the sequence expression is the same, so duplicates are silently collapsed. — [Apache Camel Resequence EIP](https://camel.apache.org/components/latest/eips/resequence-eip.html)
- Camel's backlog capacity defaults to 1000 and exists "to prevent the Resequencer from running out of memory". — [Apache Camel Resequence EIP](https://camel.apache.org/components/latest/eips/resequence-eip.html)
- In the EIP pattern, the resequencer "contains in internal buffer to store out-of-sequence messages until a complete sequence is obtained". The output channel must be order-preserving. — [EIP Resequencer](https://www.enterpriseintegrationpatterns.com/patterns/messaging/Resequencer.html)

**Idempotency layers**
- Stripe (API v1) saves "the status code and body of the first request … after endpoint execution begins". Retries "return the saved response, including 500 errors". — [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- Stripe does NOT save a result "if incoming parameters fail validation, or the request conflicts with another request that's executing concurrently", so those can be retried. This matches our spec's rule that a 400 is not stored. — [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- Stripe "compares incoming parameters to those of the original request and errors if they're not the same". Stripe also prunes keys after 24 h. Our spec has no expiry within a night. — [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)
- Brandur (Stripe-style keys in Postgres): "If the key was already locked, return a `409 Conflict`". When two requests race to create a key, "One goes through, and the other gets a `409 Conflict`". Stored results let the server "short circuit and return the stored results". — [brandur.org/idempotency-keys](https://brandur.org/idempotency-keys)
- IETF Idempotency-Key draft (-09):
  - A request that arrives while the original is still processing "SHOULD reply with an HTTP 409".
  - A reused key with a different payload "SHOULD reply with an HTTP 422".
  - Payload fingerprinting is optional ("MAY").
  - A retry only needs a response "consistent with" the original, not identical.
  - Our spec is stricter on all of these: the duplicate gets the exact first response, the mismatch gets 409 `PAYLOAD_MISMATCH`, and a duplicate of a pending event waits instead of getting a 409. — [IETF draft-ietf-httpapi-idempotency-key-header](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header)

**Our spec**
- "The same event may reach you more than once (same seq, same payload). Answer a duplicate with exactly the response you gave that seq the first time, even if the rules have changed since." — Spec §6
- Timing: gap timeout 1500 ms, stagger within an out-of-order wave at most 100 ms, "A late copy of a dropped event arrives at least 4 s after its slot was given up", rush hour of about 30 requests, 8 s HTTP timeout. — Spec §6.2, §5.1
- "Each /decide call is answered within 8 s, including events you hold back." This confirms the design: a held-back request is answered in its own HTTP response once its turn comes. — Spec §12
- `409 PAYLOAD_MISMATCH` = "A seq you already have arrives with a different payload". `409 STALE_SEQ` = "An event arrives after the night has already moved past its seq without it". — Spec §8.4
- "An invalid event (400) changes no state, is not stored, and does not take its seq's turn: the grader later sends a valid event with that seq, or never does. A 422 is different: it does take its seq's turn." — Spec §8.4; RL §1.8 adds that "a duplicate of it gets the same 422".
- `received_at`: "No rule and no pipeline step uses it". `ts` is strictly increasing with seq. — Spec §7.2
- History is "every valid, non-duplicate event already processed in this night, in seq order … Events you never processed (lost, invalid, duplicates) are not in it". — RL §1 (feature computation, item 1)
- Night 0 (P-03) has one out-of-order wave `{"kind":"ooo","order":[4,3]}`: seq 4 is sent before seq 3, and both expect 200 with seq-ordered results. — `problem_set/Night_Watch_Night_0.json`

### Inferences
**Edge cases: ordering and gap timeout** (expected outcome follows the spec section given)

| # | Send | Expected | Spec |
|---|------|----------|------|
| O1 | S1, S2, `[4,3]` | 3 is processed first, then 4. The response to 4 is held until 3 is done. Both 200. | §6, §2 item 1, Night 0 |
| O2 | Gap at seq 2: S1, then S3 only. After ≥4 s, late S2. | 3 answered after about 1500 ms (≥1500, <8000) as if 2 never existed. Late 2 → `409 STALE_SEQ`. 2 never enters history, so counts and sums ignore it. | §6.2, §8.4, RL §1 |
| O3 | SESSION_END missing: S1…S(N-1), N dropped | Nothing waits, so nothing is given up. If a copy of N arrives later, nothing has "moved past" it, so it should get the ACK, not `STALE_SEQ`. **Spec silent; see Q4.** | §8.4 wording |
| O4 | Seq N-1 dropped: …, S(N) | SESSION_END answered ACK after about 1500 ms. Late N-1 → `STALE_SEQ`. | §6.2 |
| O5 | Two gaps in one wave: S1–S4, then `[8,6]` with 5 and 7 dropped | 6 and 8 are both answered about 1500 ms after the first of them arrived, 6 then 8. Late 5 and 7 → `STALE_SEQ`. | §6.2 |
| O6 | Gap chain (timeout trap): seqs 6, 8, 10, 12, 14, 16 sent together, the odd seqs dropped | Every response arrives in under 8 s. A design that starts each gap's 1.5 s timer only when the previous gap resolves needs 6 × 1.5 = 9 s, so the event times out and has no money effect. | §5.1, §6.2 |
| O7 | Timer from the wrong arrival: S1–S3, idle 5 s, then `[5,4]` with 4 arriving 100 ms after 5 | 4 is processed normally. A timer started at the last processed event, or at SESSION_START, would give 4 up at once and wrongly answer `STALE_SEQ`. | §6.2 |
| O8 | Timer reset by traffic: S3 with 2 missing, then dup 3, then S4, S5 every 400 ms | 2 is given up 1500 ms after 3 first arrived. Duplicates and later arrivals must not restart the clock, otherwise the head starves and requests pass 8 s. | §6.2 |
| O9 | Invalid at the head: S1, then 2 with `amount:"abc"`, then S3, then valid S2 within 1 s | Invalid 2 → `400 INVALID_FIELD` at once, not held back. 3 waits. Valid 2 is processed, then 3. No `STALE_SEQ`, and the invalid 2 is not counted in history. | §8.4 |
| O10 | Invalid and never resent: as O9 but valid 2 never comes | 3 answered after about 1500 ms. Slot 2 given up. | §8.4 ("or never does") |
| O11 | Invalid far ahead: seq 9 invalid while the night is at seq 4 | 400 answered immediately. Every 400 code (`MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT`) can be decided without the night's order, so it is never held back. | §8.4 (timing is inference) |
| O12 | 422 takes its turn: seq k RULES_UPDATE fails to compile, then `dup k`, then k+1 | k → `422 COMPILATION_FAILED`. `dup k` → the same 422. k+1 does not wait for k (no gap). The previous ruleset stays in force. | RL §1.8 |
| O13 | Arrival order vs seq order on money: balance 10000, seq 5 withdraws 8000, seq 6 withdraws 5000, wave `[6,5]` | 5 APPROVE with `balance_after` 2000. 6 DECLINE `["INSUFFICIENT_FUNDS"]`. Processing in arrival order would invert this. | §6, §10.2 |
| O14 | `received_at` reversed against seq inside a wave | No effect. Order by seq only. | §7.2 |

**Edge cases: idempotency**

| # | Send | Expected | Spec |
|---|------|----------|------|
| I1 | Duplicate after rules change: S6 TRANSFER (rules say HOLD), S7 RULES_UPDATE removing that rule, `dup 6` | Byte-identical first response: HOLD, the same `matched_rules`, the same `facts`, and the *old* `balance_after`. Never recomputed. | §6 |
| I2 | Duplicate of a held-back event: S3 (2 missing), `dup 3`, then S2 | Both copies of 3 get the identical response after 2 is processed. The amount is debited once. | §6 |
| I3 | Concurrent duplicates: `S5 x2` inside a rush | One processing, two identical responses. | §6 |
| I4 | Duplicate with only `received_at` changed | Still a duplicate (RULES.md A3). | §7.2, A3 |
| I5 | `S5`, then `5'` (amount changed) | `409 PAYLOAD_MISMATCH`. A later true `dup 5` still replays the original. | §8.4 |
| I6 | `5'` arriving while the first 5 is still pending (held back) | `409 PAYLOAD_MISMATCH`. The first-arrived copy keeps the slot. **Spec silent on whether a pending copy counts as "a seq you already have" (see Q4).** | §8.4 |
| I7 | `PAYLOAD_MISMATCH` vs `STALE_SEQ` | They never overlap. A processed seq with a different payload → `PAYLOAD_MISMATCH`. A given-up seq with any payload → `STALE_SEQ`. A processed seq with the same payload → replay, however late (no expiry, unlike Stripe's 24 h). | §8.4 |
| I8 | Duplicate after `STALE_SEQ`: a second late copy of the given-up seq | `409 STALE_SEQ` again. Never processed, never stored as a decision. | §8.4 |
| I9 | Duplicate of an invalid event: invalid 2 → 400, the same invalid 2 again, then valid 2 | 400 with the same code, then the valid 2 is processed normally. A store-everything idempotency layer would wrongly answer the valid 2 with `PAYLOAD_MISMATCH`. | §8.4; same as Stripe |
| I10 | `dup 1` (SESSION_START) mid-night, including several in parallel | The stored ACK. It must NOT reset balances, rules, holds or freezes. | §6 |
| I11 | Duplicate of a step-2 or step-3 decline (`ACCOUNT_FROZEN` / `INSUFFICIENT_FUNDS`) after funds arrived or the state changed | The stored decline. Steps 2 and 3 responses "are stored like any other response". | §10.2 |
| I12 | Duplicate ANALYST_VERDICT (same seq) | ACK replay. No second release or capture. | §6, §10.4 |
| I13 | Duplicate with keys reordered, different whitespace, or `\u` escapes | A duplicate: compare parsed JSON, not raw bytes. **Memo `null` vs absent, and differing unlisted extra fields: spec silent.** | §7.2, §7.3 |
| I14 | The same seq number in two sessions | Not a duplicate. Nights are isolated. | §6, §7.2 |

**What each design choice must get right (from the library failure modes)**
- The resequencer must hold the HTTP request open, not answer early. Camel-style "deliver when ready" maps to "respond when processed".
- Give up all missing seqs below the earliest waiting successor at once. That successor's wait starts when it arrives.
- Never store 400s. Store 422s and every 200.
- Store each response under its seq at processing time (§10.2 step 7), so replays never re-run the pipeline.

### Gaps
- None of the library docs fetched (Camel, EIP) say when the gap timer starts or how several gaps interact. The O5–O8 behaviour is inferred from our spec's timing constants, not from library documentation.
- I found no public post-mortem listing concrete resequencer bugs (for example Camel JIRA issues). Time-boxed out.
- Kafka and Flink watermark and allowed-lateness docs were not consulted (time-box). They are not needed, because the spec fixes the semantics.

## Q2. Ledger edge cases: exact balance, INTERNAL credit, HOLD vs DECLINE, verdicts, freezes, hold capacity

### Takeaway
The pipeline order is fixed: money in → frozen → funds → rules → capacity → freeze → apply. Most ledger bugs are a wrong step order, a wrong balance (total instead of available), or a verdict applied to something that isn't an open HOLD. Every case below has an exact expected answer in Spec §10. A few points are silent:
- verdicts on a frozen account's holds;
- FRAUD after LEGIT, and the payee mark;
- FRAUD on a transfer that was never processed.

### Cited Findings
- "The available balance is what is left after every approved debit, every reserved hold and every credit so far. APPROVE on a money-out event debits the amount. HOLD reserves it … DECLINE changes nothing. Money coming in is always credited, even into a frozen account. An approved INTERNAL transfer credits the receiving A- account immediately. A held one credits it only if an analyst later says LEGIT." — Spec §10.1
- Only SALARY_CREDIT and REMITTANCE_IN are money in. Every other event type with an amount is money out. — Spec §10.1
- Pipeline:
  1. money in → APPROVE `["NONE"]`, no rules;
  2. frozen → DECLINE `["ACCOUNT_FROZEN"]`;
  3. "Available balance lower than amount" → DECLINE `["INSUFFICIENT_FUNDS"]`;
  4. rules;
  5. HOLD with capacity used up → APPROVE `["HOLD_CAPACITY_EXCEEDED"]`, `matched_rules` unchanged;
  6. final DECLINE plus a matched DECLINE rule with freeze → FREEZE action;
  7. apply and store.

  Steps 2 and 3 return `matched_rules: []` and `actions: []`. — Spec §10.2
- Capacity: "at most hold_capacity_per_hour holds in each hour, by the Dhaka clock, in which the held events happened. Only final HOLDs use capacity … Capacity never comes back during that hour, not even when an analyst resolves a hold." — Spec §10.3
- Verdicts: on an open HOLD, "FRAUD returns the reserved amount to the sender (released); LEGIT turns the reservation into a final debit (captured), and on an INTERNAL transfer credits the receiving account." In every other case there is no money effect: "not a HOLD, was already resolved, was never processed, was given up, is still in the future, or is not a money event". A FRAUD on a TRANSFER marks `counterparty.account_id` as `confirmed_fraud` "whatever you decided about that transfer … A repeated verdict changes nothing more." — Spec §10.4
- Freeze: "Every later money-out event from a frozen account is declined at step 2. Money coming in is not affected. A freeze lasts for the rest of the night and cannot be undone." — Spec §10.5
- `UNKNOWN_ACCOUNT` covers "A money event's account_id, or the counterparty.account_id of an INTERNAL transfer, is not in config.accounts". — Spec §8.4
- `balance_after` = "Available balance of account_id after this event. Money events only". — Spec §8.2
- Rinha de Backend 2024-Q1 (balance/limit contest): "Uma transação de débito nunca pode deixar o saldo do cliente menor que seu limite disponível". Its load test has a "teste de lógica de saldo/limite que extrapola o que é comumente feito em testes de performance". — [Rinha de Backend 2024-Q1](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)

### Inferences
**Edge cases: ledger** (night B: A-1 = 10000, A-2 = 5000, capacity 1/hour)

| # | Send | Expected | Spec |
|---|------|----------|------|
| L1 | Exact balance: A-1 withdraws 10000 (rules APPROVE at <7000 only; use a night whose rule thresholds are above 10000) | Passes funds (not "lower than"). APPROVE with `balance_after` 0. Then 1 Taka → `INSUFFICIENT_FUNDS`, `balance_after` 0, `matched_rules` [], `actions` []. | §10.2 step 3 |
| L2 | Off by one: amount = balance + 1 | DECLINE `["INSUFFICIENT_FUNDS"]`. Rules are not evaluated, so `facts` may be `{}` or omitted. `balance_after` is unchanged. | §10.2, §8.2 |
| L3 | Available, not total: A-1 8000 → HOLD (`balance_after` 2000), then A-1 3000 | DECLINE `INSUFFICIENT_FUNDS` (2000 < 3000). | §10.1 |
| L4 | FRAUD releases: L3, then VERDICT FRAUD on the hold seq, then A-1 3000 | Verdict → ACK. Available is back to 10000, so the 3000 passes funds. | §10.4 |
| L5 | LEGIT captures: L3, then VERDICT LEGIT, then A-1 3000 | Available stays 2000 → `INSUFFICIENT_FUNDS`. | §10.4 |
| L6 | INTERNAL approve credits the payee: A-1 → A-2 INTERNAL 3000 APPROVE, then A-2 withdraws 8000 | A-1 `balance_after` 7000. A-2's 8000 passes funds (5000 + 3000, exact). | §10.1 |
| L7 | INTERNAL hold doesn't credit: A-1 → A-2 INTERNAL 8000 HOLD, then A-2 withdraws 5001, then LEGIT, then A-2 withdraws 5001 | The first 5001 → `INSUFFICIENT_FUNDS`. After LEGIT, A-2 = 13000, so the second passes. | §10.1, §10.4 |
| L8 | INTERNAL FRAUD: as L7 but FRAUD | A-1 refunded 8000. A-2 never credited. A-2 (an A- payee) becomes `confirmed_fraud` for later transfers to A-2. | §10.4 |
| L9 | Capacity-converted APPROVE on INTERNAL: capacity used up, an INTERNAL transfer whose rules say HOLD | APPROVE `["HOLD_CAPACITY_EXCEEDED"]`, `matched_rules` kept, sender debited and payee credited immediately. A later verdict on it has no money effect (not a HOLD). | §10.2 step 5, §10.4 |
| L10 | Verdict on non-HOLDs, on APPROVE / DECLINE / non-money events (LOGIN) | ACK, no balance change. | §10.4 |
| L11 | Verdict on a seq that was given up, or 400 and never resent | ACK, no effect. | §10.4 |
| L12 | Future verdict: verdict at seq 8 with `ref_seq` 12 (12 later HOLDs) | ACK, no effect. The hold at 12 stays open; the verdict is not applied retroactively. `ref_seq` in the future is NOT a 400 (§10.4 names it as a valid no-effect case). `ref_seq` ≤ 0 or `ref_seq` = own seq: own seq counts as "future/no effect"; ≤ 0 is unclear (Q4). | §10.4 |
| L13 | Repeated verdicts: LEGIT then LEGIT, or FRAUD then FRAUD | The second has no money effect. FRAUD then FRAUD: the payee was already marked. | §10.4 |
| L14 | FRAUD on a declined TRANSFER (for example `INSUFFICIENT_FUNDS`) to X-9 | No money effect, but X-9 is `confirmed_fraud` from then on, for every sender. FRAUD on a CARD_TXN or MFS_CASHOUT marks no payee. | §10.4 |
| L15 | Freeze and step order: A-1 9600 → DECLINE + FREEZE, then A-1 20000 (more than its balance) | `ACCOUNT_FROZEN`, not `INSUFFICIENT_FUNDS` (step 2 before step 3). `actions` [] on the second. | §10.2, §10.5 |
| L16 | Freeze vs money in: frozen A-1 gets SALARY_CREDIT 500, and A-2 → A-1 INTERNAL 1000 APPROVE | Both credited. `balance_after` rises on the salary event. | §10.1, §10.5 |
| L17 | Freeze vs INTERNAL out: frozen A-1 → A-2 INTERNAL | `ACCOUNT_FROZEN`. A-2 not credited. | §10.5 |
| L18 | Open hold on a frozen account, then a verdict | Apply the verdict normally (release or capture). **Spec silent; §10.5 only blocks money-out events.** | §10.4–10.5 |
| L19 | HOLD + freeze flag / capacity conversion | A capacity-converted APPROVE never freezes. Freeze only when the final decision is DECLINE. | §10.2 step 6 |
| L20 | Capacity in the same hour (cap 1): two HOLD-triggering events at 23:10 and 23:50 | The first HOLD. The second APPROVE `["HOLD_CAPACITY_EXCEEDED"]`. A FRAUD verdict on the first does not restore capacity. | §10.3 |
| L21 | Hour rollover: a third at 00:00:00 (next day) | HOLD again (new Dhaka hour). Use the date and hour of `ts`, not hour-of-day alone, and not processing time or `received_at`. | §10.3 |
| L22 | Capacity in seq order: wave `[9,8]`, both HOLD-triggering, same hour, cap 1 | 8 HOLD, 9 converted, whatever the arrival order. | §6, §10.3 |
| L23 | cap 0 | Every rules-HOLD → APPROVE `["HOLD_CAPACITY_EXCEEDED"]`. | §10.3 |
| L24 | No capacity used by steps 2 and 3: a funds decline where the rules would have said HOLD | Capacity untouched. Rules never run. | §10.2 |
| L25 | Unknown accounts: money in to A-999; INTERNAL to A-999; INTERNAL to an X- account | `400 UNKNOWN_ACCOUNT` (no state change, slot not taken). | §8.4 |
| L26 | Non-INTERNAL rail to an A- payee (NPSB to A-2) | Debit the sender only. A-2 is not credited (only INTERNAL credits). | §10.1 |
| L27 | Rush on one account: 30 withdrawals of 1000 from A-1 (10000), shuffled | Exactly seqs 1–10 of the burst APPROVE; the rest `INSUFFICIENT_FUNDS`. Final balance 0, never negative. | §3 "Money is real", §10.2 |

**Invariants to assert after every night** (from §10.1):
- available(acct) = opening + credits − approved debits − open holds − captured holds;
- the sum over all A- accounts changes only by external flows;
- no available balance is ever below 0;
- final HOLDs per Dhaka hour ≤ capacity;
- no money-out APPROVE or HOLD on an account after its FREEZE seq.

### Gaps
- No public write-up gives the exact Rinha Gatling consistency assertions. The README only says the test includes balance/limit logic checks. The repo's `load-test` simulation was not opened (time-box).
- I found no public source on hold, capture and release semantics comparable to §10.4. Those rows rest on our spec alone.

## Q3. Concurrency testing techniques usable in under an hour

### Takeaway
The highest-value checks, all cheap:
1. **Differential / metamorphic replay.** The same night delivered in order, then shuffled within waves, then with duplicates, must give identical responses per seq. The spec guarantees "Given the same night, a correct service always produces the same responses."
2. **A pure single-threaded reference model** compared field-by-field, including error codes (Jepsen's TigerBeetle approach).
3. **Invariant checks** on money.
4. **Hammering one account** with about 30 parallel requests, while other nights run alongside.

### Cited Findings
- Jepsen's TigerBeetle analysis built "a single-threaded, pure-functional model of the state machine" (1600+ lines). It stepped through operations in timestamp order and compared results exactly, "including error codes". That model is what exposed a query bug the project's own fuzzers missed. — [Jepsen: TigerBeetle 0.16.11](https://jepsen.io/analyses/tigerbeetle-0.16.11)
- Jepsen's generator used Zipfian-distributed IDs so operations collide on hot keys. It added faults: process kill (SIGKILL), pause (SIGSTOP), partitions and clock jumps. Its idempotence workload checks that "duplicate attempts to write the same data never succeed". — [Jepsen: TigerBeetle 0.16.11](https://jepsen.io/analyses/tigerbeetle-0.16.11)
- Jepsen notes that retry-forever designs turn definite errors into indefinite ones. This is relevant because an HTTP timeout leaves an event's effect unknown to the client. In our spec, a timed-out event "has no effect on your money". — [Jepsen: TigerBeetle 0.16.11](https://jepsen.io/analyses/tigerbeetle-0.16.11); Spec §5.1
- The Rinha 2024-Q1 theme is concurrency control, with the test designed "Para haver ênfase em concorrência". — [Rinha de Backend 2024-Q1](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- The spec's determinism and grading rules: "There is exactly one correct response to every event. Given the same night, a correct service always produces the same responses." A wrong answer is graded against "what a correct service would answer given your earlier answers". — Spec §2, §11

### Inferences
Techniques, ordered by value per minute:
1. **Metamorphic replay (about 10 min).** For each test night, run three delivery modes against a local server:
   - (a) strictly sequential;
   - (b) every wave shuffled, with 0–100 ms stagger;
   - (c) (b) plus random duplicates, including parallel ones.

   Assert that every seq's (status, body) is identical across modes, ignoring `explanation`. Any difference is an ordering or idempotency bug. Drops need their own expected outputs: give-up changes history.
2. **Model check (exists in repo).** `tools/nightsim.py` and `tools/replay.py` act as the oracle, in Jepsen's style: compare exact fields and error codes.
3. **Invariant checker.** After each night, rebuild balances from the responses (`balance_after` of money events plus verdict effects). Assert the Q2 invariants. This catches double-applied duplicates, holds that are never released, and missing INTERNAL credits.
4. **Hot-key hammer.** 30 parallel withdrawals on one account (L27). 30 parallel `S5` duplicates (I3). 10 parallel `dup 1`. Run 3–5 nights at once, one of them with a slow RULES_UPDATE and one with a gap. Assert no cross-night slowdown above about 1.5 s and p100 under 8 s (`oha` or `tools/stress.py`).
5. **Fault injection.** Kill and restart the process mid-night (`tools/restart_test.sh`), then send duplicates of pre-crash seqs. They must replay the pre-crash responses, and the night must not reset.
6. **Timing probes.** Measure how long a held-back request takes in O2, O5 and O6: it should be about 1500 ms, never more than 8 s. Also O7: no instant give-up after an idle period.

**Code observations** (from reading `api/src/routes.rs` and `api/src/night.rs`; flagged risks only, nothing was run)
- `drain()` gives up every missing seq below the smallest pending seq (`BTreeMap`) once the *oldest* pending arrival is ≥ gap old. That handles O5 and O6 in one pass. Duplicates attach to the existing pending entry and do not reset its clock, so O8 is OK.
- `routes.rs:117` caps only the wait *after* the night lock is acquired (7800 ms). Lock wait during a long RULES_UPDATE compile (LLM) is unbounded, so total latency can pass the 8 s grader timeout. Consider a deadline measured from request arrival.
- RULES_UPDATE compile resets every pending entry's `at`. A truly missing seq after a slow compile then waits compile time + 1.5 s. Fine while compile time stays well under about 6 s.
- Duplicate comparison uses `serde_json::Value` equality without `received_at`. Key order is insensitive (default BTreeMap map), but memo `null` vs absent, or differing unknown extra fields, would give `PAYLOAD_MISMATCH` (I13).
- Validation and `UNKNOWN_ACCOUNT` run before the duplicate lookup, so a malformed resend of a processed seq gets 400, not `PAYLOAD_MISMATCH`. This matches "400 first" and the spec's "exactly one problem" rule.
- `verdict()` marks a payee only when the referenced TRANSFER is in history. A FRAUD on a given-up transfer marks nothing (Q4).
- Existing test nights `tests/nights/01–13` cover duplicates, mismatch, a basic out-of-order wave, one drop, validation, ledger, funds, capacity, verdicts, freeze, isolation, a rush, and concurrent duplicates. **Not obviously covered** (only names and codes were scanned): O3, O5–O12, I6, I8–I11, L9, L12, L18, L21–L22, L26, and cross-night latency under a slow compile.

### Gaps
- Elle and Knossos linearizability checkers were not evaluated for use here. Because the spec defines a single deterministic answer per seq, a direct model comparison is simpler and stronger than a linearizability search. That is my inference, not sourced.
- Jepsen's generic "bank" workload (total-balance conservation) was not fetched. The conservation invariant above is derived from Spec §10.1.

## Q4. Where does our spec settle each case, and where is it silent?

### Takeaway
§6, §6.2, §8.4, §10.1–10.5 and RL §1.8 settle nearly every case. Eight points are silent or ambiguous. Log each as an Assumption in RULES.md with the reading chosen below. Each choice follows the spec's own wording or the Night 0 example.

### Cited Findings
- Settled cases and their sections:
  - duplicates replay the first response (§6);
  - mismatch vs stale definitions (§8.4);
  - 400 not stored and not taking a turn (§8.4);
  - 422 takes its turn and duplicates replay the 422 (RL §1.8);
  - timing constants (§6.2);
  - available balance, INTERNAL credit, freeze, verdict and capacity semantics (§10.1–10.5);
  - steps 2 and 3 stored like any response (§10.2);
  - history excludes lost, invalid and duplicate events (RL §1).
- "Each invalid test event has exactly one problem." — Spec §8.4
- "Fields that are not listed in this document may appear on any event. Ignore them." — Spec §7.2
- "Every listed field is required, except memo, which may be absent or null." — Spec §7.3

### Inferences
Silent or ambiguous points, each with the recommended reading:

1. **When the gap timer starts.** §6.2 says only "how long to wait for a missing event". Recommendation: start from the arrival of the earliest successor that waits behind the gap, and give up every missing seq below that successor together. The constants support this: a 100 ms stagger against a 1500 ms gap, late copies at ≥4 s, an 8 s timeout. Serial per-gap timers can exceed 8 s (O6).
2. **A late copy of SESSION_END (seq N) when nothing came after it.** The night never "moved past" N, so process it (ACK). The grader's "late copy … after its slot was given up" implies the slot was given up, which needs a waiting successor (O3).
3. **A different payload while the first copy is still pending.** Treat the pending copy as "a seq you already have": answer `PAYLOAD_MISMATCH` and keep the first arrival (I6). If two different payloads arrive concurrently, the winner depends on arrival.
4. **A malformed or unknown-account resend of an already-processed seq.** Answer 400, following validation order. The alternative reading is `PAYLOAD_MISMATCH`. "Exactly one problem" suggests the grader won't combine these.
5. **What counts as "same payload".** Compare parsed JSON without `received_at` (RULES.md A3). Memo `null` vs absent, and differing unknown extra fields, are not specified. A lenient comparison could normalise memo null to absent and drop unlisted fields, but that risks missing a deliberate mismatch test. Pick one reading and log it.
6. **A verdict on an open HOLD of a frozen account.** Apply it: §10.5 blocks only money-out events (L18).
7. **FRAUD after LEGIT on a TRANSFER.** No money effect (already resolved), but the payee is still marked `confirmed_fraud` ("whatever you decided"). "A repeated verdict changes nothing more" is most naturally read as the same verdict repeated. A FRAUD whose `ref_seq` is a given-up transfer cannot mark a payee, because the payload is unknown.
8. **`ref_seq` ≤ 0, or not an earlier seq.** A future `ref_seq` is explicitly a valid no-effect case (§10.4), so it must NOT be a 400. `ref_seq` ≤ 0 may be "an impossible value" → `400 INVALID_FIELD` (§8.4 examples), but this is unspecified.

### Gaps
- No organiser FAQ or clarification was available offline. All eight readings above are inferences from the spec text and should be logged in RULES.md as Assumptions.
