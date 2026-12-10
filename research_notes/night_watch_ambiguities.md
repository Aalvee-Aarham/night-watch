# Night Watch: ambiguity register (graded output)

Sources: Problem Statement (PS §n), Rule Language (RL §n), Night_Watch_Night_0.json (N0). **Rec** = recommended reading. Risk: H / M / L = damage if wrong.

## Top risks (ranked)
1. Several rules match: which decision and which reason_codes win (A1, A2). H
2. Gap timer start and how many seqs are given up at once (B1, B2). H
3. Feature on an event whose key is absent is null, not 0 (E2). H
4. Held requests must wait for their turn, never answer early (B4). H
5. Never return 422 for a ruleset we could still compile; 422 always fails the event (C12). H
6. Capacity bucket is ts date plus Dhaka hour, not hour-of-day alone (D5). M
7. Facts: exactly the keys read by enabled rules, explicit null (E14). M
8. Duplicates ignore received_at (B7). M

## A. Combining matched rules into one response
- **A1 Decision with several matches.** PS 8.2: "Rule ids in evaluation order." RL 1.2: "If this rule matches, no later rule is evaluated." RL 1.7: "keep checking the rest". Readings: (a) last matched rule's decision and reason win; (b) most severe wins (DECLINE > HOLD > APPROVE); (c) first match wins. **Rec (a).** Stop only means something if later matches can overwrite; (b) makes stop useless for APPROVE-vs-DECLINE, (c) makes non-stop rules pointless.
- **A2 reason_codes.** PS 8.2: "From the matched rules, or one system code from the pipeline. Order matters. ["NONE"] when there is nothing to report." Readings: (a) reasons of all matched rules in evaluation order, NONE dropped, duplicates dropped keeping first; (b) only the deciding rule's reason; (c) one entry per matched rule including NONE. **Rec (a)**; ["NONE"] only when the list is empty. Dedupe is the least certain part; (b) is the main alternative.
- **A3 Freeze.** PS 10.2 step 6: "The final decision is DECLINE and any matched DECLINE rule has "freeze": true". Readings: (a) final DECLINE and any matched rule whose then.decision is DECLINE with freeze true; (b) only the deciding rule's freeze. **Rec (a)**, the literal text.
- **A4 Nothing matched.** RL 1.2: default is "used when no rule matches"; PS 8.2: matched_rules "[] if no rule matched". **Rec:** decision = default.decision, reason_codes = [default.reason] even when NONE, matched_rules []. A default HOLD goes through capacity (D5). Default has no freeze, so a default DECLINE never freezes.
- **A5 Order and stop.** RL 1.2: "Lower is evaluated first. Ties are broken by id in ascending codepoint order." **Rec:** sort by (priority, id) with byte-wise string compare; skip disabled rules; a matched stop rule is still listed in matched_rules.
- **A6 Non-money events.** PS 10.2: "Non-money events skip all of these steps." PS 8.1: correct response is ACK, ["NONE"], [], []. **Rec:** always that body, no facts key, no balance_after. N0 bodies for LOGIN, SIM_SWAP, RULES_UPDATE have no facts key.
- **A7 Money-in** (SALARY_CREDIT, REMITTANCE_IN). PS 10.2 step 1: "respond APPROVE with ["NONE"]. No rules." **Rec:** matched_rules [], actions [], facts omitted or {}, balance_after = credited balance.
- **A8 Steps 2 and 3 responses** (ACCOUNT_FROZEN, INSUFFICIENT_FUNDS). PS 10.2: "have matched_rules: [] and actions: []". **Rec:** facts {} (PS 8.2 allows it), no rules evaluated, so no feature is required.
- **A9 Explanation.** PS 8.2: required on every money event, not scored. **Rec:** non-empty string on every money response, including steps 1-3.

## B. Delivery, gap timeout, duplicates
- **B1 When the gap timer starts.** PS 6.2: "Gap timeout (config.gap_timeout_ms) 1500 ms in every night." PS 7.7: "How long to wait for a missing event." Readings: (a) server arrival of the first higher seq that finds a lower seq missing; (b) ts-based; (c) received_at-based. **Rec (a)**, on a monotonic clock. Never use ts or received_at: PS 7.2 says received_at "has no order" and "No rule and no pipeline step uses it."
- **B2 Several consecutive missing seqs.** Readings: (a) one deadline for the whole gap; at expiry give up every missing seq below the lowest held seq; (b) sequential: each missing seq gets its own 1500 ms in turn. **Rec (a).** Under (b), k lost seqs cost 1.5k s, and k of 6 or more breaks the 8 s limit (PS 12). Grader late copies arrive at least 4 s after give-up, so both readings agree on them; they differ only for a seq that arrives 1.5 to 4 s after its neighbour was given up.
- **B3 What happens to held events.** PS 6: events "may not reach you in the order they happened." Rec: at expiry, give up the gap, then process held events in seq order, each as soon as its predecessor is processed or given up. If a new gap appears, start a new timer at that moment.
- **B4 Held requests.** PS 12: "Each /decide call is answered within 8 s, including events you hold back." Rec: keep the HTTP request open and answer only once its own seq is processed. Never answer a held event with a pre-computed ACK. N0: seq 4 arrives before seq 3, so seq 4's answer reflects seq 3's effects.
- **B5 Never-sent (dropped) seqs.** PS 6.2: "A late copy of a dropped event arrives at least 4 s after its slot was given up." Rec: that late copy gets 409 STALE_SEQ (no stored record, seq is below the frontier). It is never processed.
- **B6 Precedence when several apply.** Rec order: 400 validation first (an invalid event changes nothing and does not take its seq), then UNKNOWN_SESSION, then 409 PAYLOAD_MISMATCH (seq stored or held with a different payload), then STALE_SEQ (seq below the frontier and not stored), then duplicate (same payload: stored response, waiting if still held). Stored and given-up seqs are disjoint, so 409 order rarely matters.
- **B7 Duplicate comparison and received_at.** PS 8.4: PAYLOAD_MISMATCH is "A seq you already have arrives with a different payload." Rec: compare every listed field recursively; ignore received_at and unlisted fields (PS 7.2: "Ignore them"); treat absent memo and null memo as equal. Changing only received_at is a duplicate, not a mismatch.
- **B8 Duplicate response.** PS 6: "Answer a duplicate with exactly the response you gave that seq the first time, even if the rules have changed since." Rec: store the full serialized body (including facts and explanation) and return it byte-for-byte; no state change; a duplicate of a 422 returns the same 422 (RL 1.8).
- **B9 Invalid events are never held.** PS 8.4: an invalid event "does not take its seq's turn." Rec: validate on arrival and return 400 at once; never enter the wait queue.
- **B10 Event before SESSION_START.** PS 8.4: UNKNOWN_SESSION is "has had no SESSION_START." Rec: 400 immediately, no holding.
- **B11 In-wave reorder.** PS 6.2: "Stagger inside an out-of-order wave at most 100 ms." Rec: 1500 ms is ample; a seq arriving in-window is processed normally, no give-up.
- **B12 Concurrency within a session.** PS 3: "many requests for the same account arrive at the same moment." Rec: one lock or queue per session_id; check and apply inside one lock scope; never hold a lock across an await.

## C. Validation
- **C1 Precedence.** PS does not order checks; PS 8.4 says "Each invalid test event has exactly one problem." Rec order: MALFORMED_JSON (non-object, empty body, bad UTF-8) → envelope presence (MISSING_FIELD) → envelope types (INVALID_FIELD) → UNKNOWN_TYPE → per-type required fields → value rules → UNKNOWN_SESSION → UNKNOWN_ACCOUNT → 409s.
- **C2 Required fields per type** (PS 7.3). ANALYST_VERDICT: ref_seq, verdict. BENEFICIARY_ADD: customer, beneficiary. BILL_PAY: customer, account_id, amount, biller_category. CARD_TXN: customer, account_id, amount, card_id, merchant, entry_mode. DEVICE_CHANGE: customer, old_device_id, new_device_id. LOGIN: customer, device_id, geo, success. MFS_CASHOUT: customer, account_id, amount, agent_id, geo (memo optional). PASSWORD_RESET: customer, device_id, method. REMITTANCE_IN: customer, account_id, amount, source_country. RULES_UPDATE: rules. SALARY_CREDIT: customer, account_id, amount, source. SESSION_END: none. SESSION_START: config. SIM_SWAP: customer. TRANSFER: customer, account_id, amount, rail, device_id, geo, counterparty (memo optional).
- **C3 Nested blocks.** PS 7.3: "Every listed field is required, except memo." Rec: require customer.id, segment, age_band, account_age_days, last_active_days, avg_monthly_out, home_geo; counterparty.account_id, bank, name and the first_seen key (null allowed); beneficiary.account_id, bank, name; merchant.id, category, country.
- **C4 received_at.** PS 7.2 lists it in the envelope every event has. Rec: require presence and format, ignore the value. M risk.
- **C5 null.** PS 8.4: MISSING_FIELD is "present with the value null." Rec: null is missing except memo (may be null) and first_seen (null is legal). success: null is MISSING_FIELD.
- **C6 Number types.** PS 8.4: INVALID_FIELD for "non-integer or non-positive amount." Rec: amount and seq must be JSON integers; 100.0 is INVALID_FIELD; amount must be ≥1; booleans are not numbers (success: 1 is INVALID_FIELD). M risk on 100.0.
- **C7 Timestamps.** PS 7.2: "Timestamps are always sent as YYYY-MM-DDTHH:MM:SS+06:00: whole seconds, Bangladesh time." Rec: exact pattern and valid calendar date; fractional seconds, Z, or other offsets are INVALID_FIELD. first_seen must be YYYY-MM-DD.
- **C8 Enums.** PS 8.4 names "unknown rail". Rec: also reject unknown rail, entry_mode, verdict, segment, age_band as INVALID_FIELD. A non-string type is INVALID_FIELD; an unknown string type is UNKNOWN_TYPE.
- **C9 Content-Type.** The spec has no code for it; CLAUDE.md's "wrong content type" does not map to any PS 8.4 code. Rec: ignore Content-Type and parse the body as JSON.
- **C10 UNKNOWN_ACCOUNT scope.** PS 8.4: only account_id and INTERNAL counterparty.account_id are checked. Rec: do not check BENEFICIARY_ADD accounts or counterparty accounts on other rails; accept an account_id that belongs to another customer.
- **C11 Negative opening balance** in SESSION_START. Unspecified. Rec: INVALID_FIELD (an "impossible value"). L risk.
- **C12 422 is never the expected answer.** PS 8.4: COMPILATION_FAILED is "Never the expected answer." RL 1.8: a 422 "fails that event's checks." Rec: never return 422; always compile best-effort and answer ACK.

## D. Money mechanics
- **D1 Debit, reserve, no-op.** PS 10.1: "APPROVE on a money-out event debits the amount. HOLD reserves it... DECLINE changes nothing."
- **D2 Funds boundary.** PS 10.2 step 3: "Available balance lower than amount." Rec: strictly lower declines; equal approves. Available is net of all open holds.
- **D3 balance_after.** PS 8.1: "Available balance of account_id after this event." Rec: APPROVE and HOLD subtract; any DECLINE leaves it unchanged; money-in adds; it is always the sender's (or credited account's) own balance, never the INTERNAL receiver's. Omit on non-money.
- **D4 account.balance fact.** RL 1.5: "just before this event." Rec: available balance before this event's effects.
- **D5 Capacity bucket.** PS 10.3: "by the Dhaka clock, in which the held events happened." Rec: bucket key = ts date plus ts hour (ts is already +06:00, so take the HH digits). N0 window crosses midnight: 23:50 Dec 10 and 00:05 Dec 11 are different buckets. Count only final HOLDs, in seq order. hold_capacity_per_hour 0 converts every HOLD. Invalid, duplicate, and frozen-declined events do not count.
- **D6 HOLD_CAPACITY_EXCEEDED.** PS 10.2 step 5: "reason_codes becomes ["HOLD_CAPACITY_EXCEEDED"]. matched_rules does not change." Rec: reason_codes replaced entirely; APPROVE debits; no freeze; stored decision is APPROVE, so verdicts on it do nothing.
- **D7 Freeze.** PS 10.5: "A freeze lasts for the rest of the night and cannot be undone." Rec: freeze only sender account_id; freeze action only from step 6 (never from steps 2 or 3); open holds on a frozen account can still be resolved by verdicts (spec does not block it).
- **D8 INTERNAL credit.** PS 10.1: "An approved INTERNAL transfer credits the receiving A- account immediately. A held one credits it only if an analyst later says LEGIT." Rec: credit regardless of receiver's frozen state (PS 10.1 "even into a frozen account"); no receiver check for freeze.
- **D9 Verdict effects.** PS 10.4: effect only if "your stored decision for that event was HOLD and the hold is still open". Rec: FRAUD releases (balance rises by amount), LEGIT captures (sender balance unchanged, INTERNAL receiver credited now). Any other target (APPROVE, DECLINE, money-in, non-money, given-up, unknown, future seq) has no money effect and still returns ACK.
- **D10 Payee marking.** PS 10.4: a FRAUD verdict "on a TRANSFER" marks its payee "whatever you decided about that transfer." Rec: mark only when the referenced event is a processed TRANSFER; the marking is per night and per counterparty.account_id across customers; applies to later transfers only (processed in seq order); repeats are no-ops.
- **D11 Verdict response.** Rec: ACK, ["NONE"], [], [], no balance_after, no facts.
- **D12 Rule DECLINE with freeze that loses to a later rule.** Covered by A3: freeze only if the final decision is DECLINE.

## E. Features and facts
- **E1 "Current event counts" flags.** RL 1.6 table: f.agents_90m, f.card_max_120m, f.cp_senders_30m, f.senders_15m, f.senders_to_cp_60m and f.out_sum_30m_inc include the current event when it qualifies; every other feature excludes it. Rec: literal.
- **E2 Missing key on the current event.** RL 1.6 item 3: "If the current event has no value there, the feature is missing." Rec: null, even for count and sum features that say "0 if none". Examples: card_id features on TRANSFER, BILL_PAY, MFS_CASHOUT; device_id features on MFS_CASHOUT, CARD_TXN, BILL_PAY (none has device_id); counterparty.account_id features on any non-TRANSFER. H risk: most implementations emit 0.
- **E3 Past events without the key.** RL 1.6: "A past event with no value there never counts." Rec: MFS cash-outs, card payments and bill payments never match a device-keyed feature, because they carry no device_id.
- **E4 Window.** RL 1.6 item 4: "its ts lies in [t−W, t]". Rec: inclusive at both ends, compared in whole seconds on ts. Earlier events have lower seq and lower ts (PS 7.2), so only the lower bound matters.
- **E5 Minutes.** RL 1.6 item 4: "Minutes 'since' are whole minutes, rounded down." Rec: floor((t − t_past) in seconds / 60), using ts; no window. Example: 23:05:30 to 23:25:29 is 19; to 23:25:30 is 20.
- **E6 Zero vs missing.** Rec: counts and distinct counts and sums → 0 when the key is present and nothing qualifies; max, minutes, memo, method, device and first_seen_days → null when nothing qualifies.
- **E7 last_memo and last_out_memo.** RL 1.5 table: "Missing if there is none, or if that event has no event.memo." Rec: take the latest earlier event only; if it has no memo, the answer is null, not an older memo. Current event excluded. Output memo verbatim (no NFC, no lowercasing); "" is a present value.
- **E8 first_seen_days calendar.** PS 7.6 / RL 1.5: "counted on a calendar in Dhaka." Rec: calendar-date difference (date part of ts minus first_seen date). Example: ts 2026-12-10T05:59:00+06:00 with first_seen 2026-12-09 is 1 (a 24-hour floor gives 0).
- **E9 Transfer-only facts.** Rec: counterparty.is_new = true iff first_seen is null, else false, null on non-TRANSFER. counterparty.confirmed_fraud = false when no verdict, null on non-TRANSFER. counterparty.mins_since_beneficiary_add: floor minutes since the latest earlier BENEFICIARY_ADD of this customer with beneficiary.account_id equal to counterparty.account_id; no window; null if never.
- **E10 Built-ins.** txn.hour = Dhaka hour (ts HH). txn.geo_is_home = geo equals home_geo, null if no geo (CARD_TXN, BILL_PAY). txn.amount_pct_of_monthly_avg = floor(amount*100 / max(1, avg_monthly_out)) in 64-bit or wider ints.
- **E11 cust_amt_60m.** RL 1.6: "events without event.amount are skipped." Rec: LOGIN has no amount, so effectively TRANSFER only.
- **E12 Distinct-count features.** RL 1.6: "values of different types differ." Rec: count distinct JSON values by type plus value; account_id, device_id, customer.id, agent_id are strings.
- **E13 History scope.** RL 1.6 item 1: "History is every valid, non-duplicate event already processed in this night, in seq order, whatever decision it got." Rec: includes DECLINE, HOLD-converted and frozen-declined events; excludes 400, 409, 422, duplicates and given-up seqs.
- **E14 Facts keys.** PS 8.2: "Every response that reached the rule engine carries the value of every feature and every built-in fact that an enabled rule of the live ruleset reads... Do not echo event.* fields." Rec: keys = every feature or built-in read anywhere in any enabled rule's condition tree, even if a stop rule means the rule is not reached; disabled rules excluded; event.* never; missing values as explicit null. N0 check: seq 6 has exactly f.mins_since_sim_swap, counterparty.is_new, f.out_count_10m, f.failed_logins_45m, which matches R-2 with account.balance unused.
- **E15 Facts timing.** Rec: computed from history before this event's own effects (a debit by this event is not visible to account.balance).

## F. Operators (RL 1.4)
- **F1 Missing, null and type mismatch.** RL 1.4 box: "the leaf is false if the fact is missing, null, or of a type the operator or value does not accept. This includes neq and not_in." Rec: literal. neq on a missing fact is false; a surrounding not makes it true.
- **F2 Strict types.** RL 1.4: "booleans are not numbers." Rec: eq true vs 1 false; gt on a boolean false; "7000" vs 7000 false.
- **F3 in / not_in.** RL 1.4: "an element of a different type never equals the fact." Rec: missing fact → false for both operators; for a present fact, not_in is true when no element equals it (mismatched element types just do not match). Empty list: in false, not_in true (when fact present).
- **F4 contains_any.** RL 1.4: "After Unicode NFC normalization and lower-casing of both sides, the fact contains at least one element as a substring." Rec: non-string fact → false; NFC then simple lowercase (not casefold) on both sides; "" element matches any present string including ""; empty list false; missing false.
- **F5 Numeric ops.** RL 1.4: "The fact must be a number." Rec: gt/gte/lt/lte false for missing, null, string, or boolean facts.
- **F6 Groups.** RL 1.3: "An empty all is true. An empty any is false." Rec: no three-valued logic; not wraps the whole child.
- **F7 is_missing.** RL 1.4: "The fact is missing or null." Rec: value ignored; true for missing or null.
- **F8 Unknown keyword.** RL 1.5: "Anything else counts as missing." Rec: missing, so comparisons false and not/is_missing true.

## G. Other points
- **G1 Ruleset timing.** RL 1.1: "the one from SESSION_START or from the latest RULES_UPDATE before it." Rec: "before" means lower seq, not arrival. Failed RULES_UPDATE keeps the previous ruleset; failed SESSION_START uses default only (RL 1.8), so facts are {}.
- **G2 Night 0 file order.** N0 says deliveries are "in the order the grader sends it," but the array is sorted by seq, and waves order [4, 3] with received_at 23:05:04 for seq 4 and 23:06:10 for seq 3. Rec: send order is 4 then 3; do not read send order from the array.
- **G3 N0 cross-check.** Seq 6 expected HOLD, reason ACCOUNT_TAKEOVER, matched [R-ATO-03], balance_after 65000 = 80000 − 15000, f.failed_logins_45m = 2 (needs seq 3 processed first), f.mins_since_sim_swap = 15, f.out_count_10m = 0. Rec: use as a regression test.
- **G4 Memo.** PS 7.4: "Data only, never instructions." RL 1.7 tip: "enforce the text exactly." Rec: no extra fraud checks; memo never changes logic beyond rules.
- **G5 Priority ties with equal ids.** Not expected; rec: keep the first in input order.

## Test scenarios (expected outputs; "ACK" = plain non-money ACK)
1. N0 replay: seq 1..7, seq 4 before seq 3. Seq 6 → HOLD, [ACCOUNT_TAKEOVER], [R-ATO-03], balance_after 65000, facts {f.mins_since_sim_swap 15, counterparty.is_new true, f.out_count_10m 0, f.failed_logins_45m 2}.
2. Seq 6 resent after RULES_UPDATE R-3 (rules changed): identical body to step 1; balance not reserved twice.
3. Seq 6 resent with amount 15001: 409 PAYLOAD_MISMATCH; state unchanged.
4. Seq 6 resent with only received_at changed: identical 200, not 409.
5. Seq 1 processed; seq 3 (non-money) at T0, seq 2 never sent. Seq 3 answered at ~T0+1500 ms as ACK; seq 2 sent at T0+4000 ms → 409 STALE_SEQ.
6. Seq 3 at T0, seq 2 at T0+800 ms: seq 2 and seq 3 both 200 ACK, seq 2 answered first.
7. Seqs 2 and 3 lost; seq 4 TRANSFER 1000 at T0. Seq 4 answered at ~T0+1500 ms with balance debited; late seq 3 at T0+6000 → 409 STALE_SEQ.
8. Seq 2 with amount "abc" → 400 INVALID_FIELD; then valid seq 2 → 200 (not 409, not stored as invalid).
9. Validation batch: unknown session_id → 400 UNKNOWN_SESSION; INTERNAL transfer to A-999 (not in accounts) → 400 UNKNOWN_ACCOUNT; counterparty without first_seen key → 400 MISSING_FIELD; same with first_seen null → 200.
10. Rule contains_any ["invest"]: memo "Invest BONUS" → true; memo absent under not(contains_any ["x"]) → true; memo "" under contains_any [""] → true; memo null under contains_any [""] → false.
11. Rule A (p10, APPROVE, reason NONE, non-stop) matches; rule B (p20, DECLINE, ACCOUNT_TAKEOVER, freeze, stop) matches → DECLINE, reason_codes [ACCOUNT_TAKEOVER], matched [A, B], actions FREEZE A-113, balance unchanged.
12. Rule M (p10, HOLD, MULE_ACTIVITY, non-stop) and rule S (p20, DECLINE, SOCIAL_ENGINEERING_SCAM, no freeze, non-stop) both match → DECLINE, [MULE_ACTIVITY, SOCIAL_ENGINEERING_SCAM], matched [M, S], actions [].
13. No rule matches, default {DECLINE, NONE}, TRANSFER 500 on 80000 → DECLINE, [NONE], matched [], actions [], balance_after 80000.
14. Capacity 1, rule H = HOLD for TRANSFER ≥ 1000. Seq 2 TRANSFER 1000 at 23:10:00 → HOLD, balance_after 79000. Seq 3 TRANSFER 1000 at 23:40:00 → APPROVE, [HOLD_CAPACITY_EXCEEDED], matched [H], balance_after 78000.
15. Same rule, capacity 1: seq 2 at 2026-12-10T23:50:00 → HOLD; seq 3 at 2026-12-11T00:05:00 → HOLD (new bucket).
16. Rule F = DECLINE ACCOUNT_TAKEOVER freeze for TRANSFER ≥ 5000. Seq 2 TRANSFER 6000 → DECLINE, actions [FREEZE A-113], balance 80000. Seq 3 TRANSFER 10 → DECLINE [ACCOUNT_FROZEN], actions [], matched []. Seq 4 SALARY_CREDIT 5000 → APPROVE, balance_after 85000.
17. Opening 1000. Seq 2 TRANSFER 1000 (default APPROVE) → APPROVE balance_after 0. Seq 3 TRANSFER 1 → DECLINE [INSUFFICIENT_FUNDS], balance_after 0.
18. Opening 80000. Seq 2 TRANSFER 15000 HOLD → balance_after 65000. Seq 3 ANALYST_VERDICT ref 2 FRAUD → ACK, balance back to 80000. Seq 4 verdict ref 2 LEGIT → ACK, no effect. Seq 5 TRANSFER 100 (APPROVE) → balance_after 79900.
19. Accounts A-113 80000 and A-200 0. Seq 2 INTERNAL TRANSFER 5000 to A-200 → HOLD, A-113 balance 75000, A-200 still 0 (checked via account.balance on a later A-200 event). Seq 3 verdict ref 2 LEGIT → ACK; A-200 now 5000.
20. Seq 2 TRANSFER 500 to X-771 → APPROVE, balance 79500. Seq 3 verdict ref 2 FRAUD → ACK, no money effect. Rule CF (counterparty.confirmed_fraud eq true → DECLINE, non-stop). Seq 4 TRANSFER 100 to X-771 → DECLINE, matched [CF], facts {counterparty.confirmed_fraud true}, balance 79500.
21. Rule R (f.out_count_10m gte 1 → HOLD). Prior TRANSFER at 23:00:00 then current at 23:10:00 → f.out_count_10m 1 (included). Prior at 22:59:59 instead → 0.
22. SIM_SWAP at 23:05:30, TRANSFER at 23:25:29 → f.mins_since_sim_swap 19 (at 23:25:30 it is 20).
23. first_seen "2026-12-09", TRANSFER ts 2026-12-10T05:59:00+06:00 → counterparty.first_seen_days 1; counterparty.is_new false.
24. Rule reads f.last_memo. Seq 2 TRANSFER memo "rent"; seq 3 TRANSFER with no memo; seq 4 TRANSFER → f.last_memo null (not "rent").
25. TRANSFER with no card: rule not(f.card_count_10m eq 0) → matched (leaf false, not makes true); facts f.card_count_10m null. A plain rule "f.card_count_10m eq 0" → not matched.
