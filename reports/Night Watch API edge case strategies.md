# Freeze production, then hunt rule-engine edges

**Ship nothing more to production tonight.** The surfaces a hidden grader probes cheaply are already verified. A 72-check black-box probe (`tools/edge_probe.py`, PR #13) plus a transport round passed every check the spec decides, against both merged main (e560b3e) and prod. Prod also scored nightsim 15/15 (p99 380 ms) and adversary 225/225 at 21:02, and `cargo test` is 9/9. Those checks cover validation, error bodies, duplicates, out-of-order waves and the gap timeout. The risk left is semantic, and it sits in the two largest scoring dimensions: **Facts & features (18 marks) and Rule engine (14 marks)** ([PS §11](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)). There, about twenty spec-decided behaviours have no black-box test. They include several matched rules with mixed decisions, a default other than APPROVE, hold capacity shared across accounts, a RULES_UPDATE delivered out of order or lost, facts around Dhaka midnight, and floor-of-minutes with seconds. Reading the code suggests most of these are implemented correctly, but nothing pins them down. One real defect is confirmed: the 7.8 s timeout in `api/src/routes.rs:117` starts only after the night lock is taken. Requests waiting on a RULES_UPDATE compile can therefore pass the grader's 8 s limit. A safe fix needs a deploy before 21:30, which is not realistic now, so it is post-event work. The grader runs a **48-hour window until 12 Dec 22:00, and "Server down… every check until it recovers fails. There are no reruns"** ([PS §5.1, §12](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)). Uptime of the build already deployed is now worth more than any fix.

## Five cheap techniques find nearly all API edge cases

The fastest technique for a spec-graded HTTP API is not a fuzzing framework. It is **equivalence partitioning of every field, plus single-field mutation of the spec's own examples**, judged by universal oracles: never a 5xx, always JSON, status in the spec's set, exact keys. Schemathesis turns these into named checks: `not_a_server_error`, `status_code_conformance`, `negative_data_rejection`, and `unsupported_method`, which expects a 405 ([Schemathesis checks](https://schemathesis.readthedocs.io/en/stable/reference/checks/)). The largest comparative study of REST test generators (10 tools, 20 services, 1-hour runs) found that **spec-provided example values "can indeed lead to better tests"**, while purely random generation is "unlikely to produce valid test cases" ([Kim et al., ISSTA 2022](https://ar5iv.labs.arxiv.org/html/2204.08348)). The team's `scripts/fuzz.py`, the adversary agent and `edge_probe.py` already apply this technique. That is why the validation, transport and error-body surface is saturated.

For a stateful, order-sensitive service, the stronger technique is a **pure single-threaded reference model compared field by field, error codes included**. Jepsen's TigerBeetle analysis used one to expose a query bug the project's own fuzzers had missed ([Jepsen: TigerBeetle 0.16.11](https://jepsen.io/analyses/tigerbeetle-0.16.11)). Our spec licenses this directly: "There is exactly one correct response to every event. Given the same night, a correct service always produces the same responses" ([PS §2](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)). Two techniques follow. The first is **metamorphic replay**: the same night delivered in order, shuffled within waves, and with parallel duplicates must give identical responses per seq. The second is a set of **money invariants**: available balance never below 0, final HOLDs per Dhaka hour never above capacity, and no money-out APPROVE after a freeze. `tools/nightsim.py` and `tools/replay.py` already act as the oracle. Their known blind spot is that nightsim compares only the expected fact keys, so an extra leaked fact key is never flagged.

The English-to-tree compiler needs its own methods, because paraphrase alone costs LLM text-to-SQL roughly **10–20 points of execution accuracy** (GPT-4o mini fell from 77.4 to 65.2) ([SQL2NL, 2025](https://arxiv.org/html/2509.04657v1)). Negation scope is a known failure point: models "systematically fail" when one negation flips the label ([ScoNe](https://arxiv.org/pdf/2305.19426)). The cheap defences are all $0 once recorded. First, deterministic cross-checks of every LLM output: quoted literals must appear verbatim, digits must appear as numbers, outcome words are re-derived by regex, and each boundary phrase maps to its operator. Second, **execution-based voting**: evaluate candidate trees on synthetic fact assignments (missing, null, wrong type, v−1/v/v+1) and take the majority truth table, the tree analogue of sample-and-vote ([Chermsirivatana & MacCormick](https://arxiv.org/abs/2608.25761)). Third, a metamorphic paraphrase suite. The repo has the first defence in part (A6 name checks, the 321-line corpus, the deterministic fallback parser). The last two are post-event work.

## Transport, validation and ordering are already locked down

The grader-facing plumbing matches the spec on every point it decides. The table below separates verified behaviour from behaviour the spec leaves open, which the edge-case-audit branch logged as RULES.md A7–A10.

| Area (marks) | Evidence | Status |
|---|---|---|
| Validation (7): malformed JSON, BOM, empty body, wrong types, enums, `amount` 0/negative/float/`100.0`, unknown type/session/account, first_seen key | `edge_probe.py` checks, all passing on main and prod | Covered |
| Transport: no Content-Type, `text/plain`, unknown route, `GET /decide` | `edge_probe.py` + ad-hoc transport round | Covered (JSON bodies) |
| Idempotency (9): dup replay, dup after RULES_UPDATE, PAYLOAD_MISMATCH, SESSION_START dup, invalid-then-valid same seq, concurrent copies | probe + nights N01, N13 | Covered |
| Out-of-order (12): `[4,3]` wave, single-seq gap, late copy → STALE_SEQ | probe + N0, N03, N04 | Covered |
| Concurrency / isolation (18): rush, several nights | nightsim 15/15, p99 380 ms | Covered |
| Spec-silent: `Z`/other offsets accepted (A7); seq far ahead waits for gap (A8); SESSION_START seq and negative balance unchecked (A9); >2 MB body → axum plain-text 413 (A10) | RULES.md on PR #13 | Documented, harmless for spec traffic |

A10 is the only plain-text body left. The spec scores "a body that is not JSON" as every check failed ([PS §5.1](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)), but axum's 2 MB default limit ([DefaultBodyLimit](https://docs.rs/axum/latest/axum/extract/struct.DefaultBodyLimit.html)) sits far above any real event. "Each invalid test event has exactly one problem" ([PS §8.4](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) also makes multi-error ordering traps unlikely.

The code also gets several rule-engine semantics right, but no black-box test proves them. Reading `engine.rs` `run()` confirms the following. Only enabled, compiled rules contribute facts, so disabled rules' facts are not echoed, as PS §8.2 requires. A match with `stop` ends evaluation. Freeze fires when the final decision is DECLINE and *any* matched DECLINE rule has freeze. An empty match returns the ruleset default with an empty `matched_rules`. `txn.hour` and `first_seen_days` add the +06:00 Dhaka offset before `rem_euclid`/`div_euclid` ([engine.rs](../api/src/engine.rs)). These areas are "probably right, untested", not "broken".

## Twenty spec-decided cases no test exercises yet

These are the hidden-test candidates with an exact expected answer in the spec and no black-box coverage, ranked by the marks they touch. "Code reading" means the implementation looks right on inspection. The full send/expect scripts are in the research notes.

| # | Case (dimension) | Spec answer | Our status |
|---|---|---|---|
| 1 | Two non-stop rules, HOLD (prio 10) + DECLINE (prio 20), amount matches both (Rule engine) | DECLINE, reasons in evaluation order, both ids listed | Implemented as A1 (most severe wins, reasons de-duplicated, NONE dropped). **No spec text defines combining**, and Night 0 has one match per event |
| 2 | Non-stop match followed by a matching stop rule (Rule engine) | Both listed, later rules skipped ([RL §1.2](<../research_notes/Night Watch API edge case strategies/_spec_rule_language.txt>)) | Code reading: correct |
| 3 | Freeze carried by a *later* DECLINE rule (Consequences) | FREEZE action ([PS §10.2 step 6](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) | Code reading: correct |
| 4 | Ruleset default `{HOLD, MULE_ACTIVITY}` or `{DECLINE, CARD_TESTING}`, no match (Rule engine / Ledger) | HOLD uses capacity; a DECLINE default never freezes | Untested; every test uses APPROVE/NONE |
| 5 | Capacity 1 shared across A-1 and A-2 in one Dhaka hour (Ledger) | Second → APPROVE `HOLD_CAPACITY_EXCEEDED` ([PS §10.3](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) | Code keeps capacity per night; untested |
| 6 | HOLD turned into APPROVE by capacity on an INTERNAL transfer (Ledger) | Payee credited at once | Untested |
| 7 | FRAUD verdict on a capacity-converted APPROVE (Consequences) | No money effect, payee still flagged for every sender ([PS §10.4](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) | Untested; cross-account flag untested |
| 8 | RULES_UPDATE arriving out of order `[3,2]`, or lost (Out-of-order) | Seq 2 uses old rules; a lost update never applies; its late copy → STALE_SEQ | Untested |
| 9 | Two consecutive seqs lost, and a gap chain 6, 8, 10… with the odd seqs dropped (Out-of-order) | One give-up about 1.5 s after the first waiting successor; every reply under 8 s | `drain()` gives up all missing seqs below the oldest pending in one pass; untested |
| 10 | Payload mismatch on a seq still waiting in the buffer (Idempotency) | 409 PAYLOAD_MISMATCH, first copy keeps the slot | R12 says so; untested |
| 11 | Duplicate differing only in `received_at` (Idempotency) | Same 200 (A3; "No rule and no pipeline step uses it", [PS §7.2](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) | Implemented; untested |
| 12 | `first_seen_days` at 00:30 Dhaka, first_seen yesterday (Facts) | 1 (a UTC calendar gives 0) | Code adds DHAKA; untested |
| 13 | `txn.hour` at 00:30 Dhaka (Facts) | 0 | Code reading: correct |
| 14 | `mins_since_sim_swap` with seconds: 60 m 59 s vs 61 m (Facts) | 60 then 61, floor ([RL §1.6](<../research_notes/Night Watch API edge case strategies/_spec_rule_language.txt>)) | Untested |
| 15 | Window exclusion one second past W (Facts) | Not counted; both ends of `[t−W, t]` included | Inclusion tested, exclusion untested |
| 16 | `avg_monthly_out` 0, and amount 10001 / avg 30000 (Facts) | `amount×100`; 33 (floor) | Untested |
| 17 | `contains_any` with NFC (decomposed é, Bangla U+09C7+U+09BE vs U+09CB) (Rule engine) | Match after NFC + lowercase of both sides | Untested; Unicode composition exclusions decompose U+09DC under NFC ([CompositionExclusions](https://www.unicode.org/Public/UCD/latest/ucd/CompositionExclusions.txt)) |
| 18 | Numbers above 32 bits: balance 10¹⁰, rule ≥ 4294967296 (Rule engine) | Works as integers | Untested |
| 19 | Rarely used keywords (`f.senders_to_cp_60m`, `f.agents_90m` counting the current event, the ten untested windows) (Facts) | Per keyword table | Shared code table; low risk |
| 20 | Invalid and duplicate events kept out of feature history (Facts) | "Events you never processed (lost, invalid, duplicates) are not in it" ([RL §1.6](<../research_notes/Night Watch API edge case strategies/_spec_rule_language.txt>)) | Lost tested; invalid and duplicate untested |

The compiler carries a separate class of risk that no black-box test can reach without a live LLM. The spec's two-valued logic is the trap: every leaf on a missing fact is false, **including `neq` and `not_in`**, and a surrounding `not` turns that into true ([RL §1.4](<../research_notes/Night Watch API edge case strategies/_spec_rule_language.txt>)). So "the merchant's country is not equal to "BD"" on a TRANSFER does not match, while "it is not the case that the merchant's country is "BD"" does. A compiler that rewrites `not(gt 5000)` as `lte 5000` flips the answer on every event without an amount. Popular engines behave the opposite way. json-rules-engine's `notEqual` and `notIn` are true on undefined facts, and its number gate accepts the string "50000" ([json-rules-engine operators](https://raw.githubusercontent.com/CacheControl/json-rules-engine/master/src/engine-default-operators.js)). Any LLM habit learned from such engines therefore points the wrong way. Corpus tests guard this offline. Accuracy on the hidden rule texts stays unknown until grading.

## Six known deviations, one that can cost a whole event

The table below lists every place where the current build departs from the spec, or might.

| Deviation | Evidence | Exposure | Fix and when |
|---|---|---|---|
| **Lock wait not bounded**: the 7.8 s timeout wraps only the reply channel. `drain()` may compile a RULES_UPDATE (up to about 6.5 s) while holding the night lock | Confirmed in `routes.rs:117` | Same-night requests that arrive during a slow compile, especially if a gap (+1.5 s) follows. The whole event fails; other nights are unaffected | Deadline from request arrival, or compile outside the lock. **Needs a deploy before 21:30; post-event only** |
| Compile resets every pending entry's `at` | Research-note code reading of `night.rs` | A truly missing seq waits compile time + 1.5 s; adds to the row above | Post-event |
| Request times out (503 `TIMEOUT`) but its event stays queued and is applied later | Inference from `routes.rs`: the receiver is dropped, the pending entry is not | The spec says a timed-out event "has no effect on your money" ([PS §5.1](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)), so our ledger can drift from the grader's. Grading against "your own night" limits the cost | Post-event |
| R15: never answer 422; skip the failing rule and hot-swap when a retry compiles | RULES.md R15 vs [RL §1.8](<../research_notes/Night Watch API edge case strategies/_spec_rule_language.txt>) | Deliberate. A 422 is "Never the expected answer" ([PS §8.4](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)), but the timing of the swap can change answers on a replay | Keep; record it as a deliberate departure |
| Duplicate compare treats memo `null` vs absent, or different unknown extra fields, as a mismatch | Research-note code reading (`serde_json::Value` equality) | Spec silent. A grader duplicate is very likely byte-identical | Log as an assumption |
| >2 MB body → plain-text 413 (A10) | Probe | Negligible | Post-event |

The first deviation is the only one that can cost a whole event, and its size depends on one number nobody has measured: live compile latency on the hidden rule texts. Prod's p99 of 380 ms on nightsim suggests compiles are usually fast or cached. A slow upstream LLM call followed by a burst of up to about 30 requests ([PS §12](<../research_notes/Night Watch API edge case strategies/_spec_problem_statement.txt>)) is the case that breaks. Shipping a lock-scope change under time pressure risks the uptime that every dimension depends on, and only the timeout is at stake. The right call tonight is to leave it alone.

### The last 38 minutes, in order

It was 21:19 when this report was written. Before 21:30, make **no deploy and no restart**. If anyone wants assurance, do a read-only check that prod answers `GET /health` with `{"status":"ok"}` and runs e560b3e. Between 21:30 and 22:00, three things are safe, because the repo has no CI workflow that deploys on merge:

1. Merge PR #13. It adds `tools/edge_probe.py`, RULES.md A7–A10 and the ai_log entry, and touches no service code.
2. Append assumption lines for the remaining spec-silent readings: the pending-copy mismatch, a verdict on a frozen account's open hold (apply it; §10.5 blocks only money-out), FRAUD after LEGIT (no money effect, payee still flagged), `ref_seq` ≤ 0, memo null vs absent in duplicates, and R15 as a deliberate departure.
3. Optionally, run rows 1–8 of the table above against **localhost only**, to learn the answer for the explanation video and the retrospective. A failure found after 21:30 cannot ship, so do not treat these runs as a gate.

Every commit has to land before 22:00. After that, nothing.

## Conclusion

The edge-case hunt followed the usual curve. Cheap black-box probing quickly saturates the surfaces graders test first: status codes, error bodies, duplicates and simple reordering. The marks still exposed are semantic. They sit where the spec is either strict and unusual (two-valued `not`, Dhaka calendars, floor minutes, a default other than APPROVE) or silent (how several matched rules combine). Probes do not find those. A reference model, metamorphic replay and execution-voted compilation do, and they need to exist before the final hours, not during them.

The confirmed lock-wait bug carries a general lesson for latency-graded services: measure the deadline from request arrival, not from the point where work starts. Any slow step under a shared lock, here an LLM compile, otherwise turns the 8 s budget into lock wait plus 7.8 s. For tonight, the best move is to run the build already deployed unchanged for 48 hours.

---

I skipped running any of the twenty untested cases myself, and I did not measure prod's live compile latency on new rule texts. Those are the two unknowns that decide whether A1 and the lock-wait bug cost marks. The rows about the pending-entry clock reset and the timed-out event being applied later come from reading the code, not from a test.
