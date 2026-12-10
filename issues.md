# Issue #1: open problems and spec ambiguities

## Still blocking "Done when"
1. **Night 0 can't pass against our service yet.** `/decide` doesn't exist: `api/src/routes.rs` still has only the template's `/health` and `/demo/*` routes. The harness and nights are ready, and nightsim reports every delivery as FAIL until the engine is built.
2. **Rust isn't installed on this machine** (`cargo` is not on PATH, and `~/.cargo/bin` is missing), even though HANDOFF.md says Rust 1.100 is ready. `scripts/check.sh` can't run here.
3. **No failures have been posted on GitHub issue #1** yet, because nothing ran against a real server. Post them once `/decide` exists.

## Problems in the issue text itself
4. **Night 0's send order contradicts its listed order.** The issue says ooo deliveries go "in the listed order", but `Night_Watch_Night_0.json` lists seq 3 before seq 4 while `waves[0].order` is `[4, 3]`. Following the listed order would never test out-of-order delivery. nightsim uses `waves[block].order`, taking the ooo waves by index, and falls back to the listed order when there is no `order`. It's an assumption that `block` N means the N-th ooo wave; Night 0 has only one.
5. **The stagger meaning is unclear.** The issue says "0–100 ms stagger between sends". PS §6.2 says "Stagger inside an out-of-order wave: at most 100 ms". With 30 sends at up to 100 ms each, the lowest seq can arrive about 3 s late, which is past `gap_timeout_ms` = 1500. A correct server would then give it up and answer `STALE_SEQ`, so the rush test would fail on a correct server. nightsim spreads the whole block over at most 100 ms instead (`--stagger-ms`).

## Spec ambiguities (none of the nights tests these; each needs a decision in RULES.md)
6. **Several matching rules with different decisions.** PS §8.2 says `reason_codes` come "from the matched rules" and `matched_rules` are listed in evaluation order. Neither document says how the final decision is chosen when several non-stop rules match: the first match, the most severe, or the last. Every synthetic night is built so that at most one rule matches.
7. **The PS §6.2 timing table is garbled in the PDF.** Its labels and values are out of line, so "1500 ms in every night", "at most 100 ms", "at least 4 s" and "about 30 requests" were matched to their rows by reading the table.
8. **A duplicate that differs only in `received_at`.** PS §6 defines a duplicate as "same seq, same payload". It doesn't say whether a different `received_at` counts as a different payload (→ `PAYLOAD_MISMATCH`) or not, since no rule uses it. The nights use byte-identical duplicates only.
9. **A duplicate `SESSION_START` in the middle of the night.** N01 expects the stored ACK and no reset of rules or balances, following PS §6 ("answer a duplicate with exactly the response you gave that seq the first time"). A server that re-initialises the night on SESSION_START would fail this.
10. **Validation precedence.** PS §8.4 says each invalid test event has exactly one problem, so the nights never combine problems. The order of checks (for example `UNKNOWN_SESSION` against a field error) is untested.
11. **When a late event counts as STALE.** N04 sends the late seq 3 4.5 s after seq 4 was answered. A copy that arrives inside the gap wait, or less than 4 s after the slot is given up, isn't tested; PS §6.2 only promises late copies arrive at least 4 s later.
12. **The verdict on a future seq.** N09 expects no effect, per PS §10.4 "is still in the future". It doesn't test whether a FRAUD verdict on a future TRANSFER flags its payee once the transfer is processed. The payee in N09 was already flagged, on purpose.
13. **Rule compilation is assumed correct.** The nights use simple rule texts, but the server still compiles them with the LLM. A failure on a night may come from compilation (issue #2), not the engine. Check `matched_rules` first.
14. **Facts with an empty expectation.** Rules that read only `event.amount` give `facts: {}`. nightsim checks only the expected keys, so extra fact keys from the server are not flagged. This follows PS §8.2: "names that are not in the keyword table are not graded".
