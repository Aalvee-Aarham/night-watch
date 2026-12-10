# Explanation video script: Night Watch (3:40)

Used only to break ties (PS §11.2). Screen recording + voice. Every number below was measured; if you re-measure, update it before recording.

| Time | On screen | Narration |
|---|---|---|
| **0:00–0:15** · Problem | Title card, then the live `/health` in a browser | "Night Watch is a real-time fraud rule engine: it reads a bank's fraud rules spoken in plain English, applies them exactly to a messy stream of banking events, and keeps every balance right, answering each event synchronously." |
| **0:15–0:50** · Architecture | README §2 diagram | "One Rust binary on axum and tokio, deployed to Azure App Service. A request is validated against the exact error codes, placed in its night's order, run through the bank's ledger pipeline, and evaluated by the rule engine. The one fuzzy part, reading the English, is isolated in the compiler, which talks to LLMs. Everything else is deterministic." |
| **0:50–1:30** · Ordering | `routes.rs` drain loop | "Events arrive late, twice, out of order, or never. A request whose seq isn't next is held open until its turn. When the gap fills, everything now in order is processed in one pass and every waiting request gets its own reply. If a seq is still missing after the 1.5-second gap timeout, we give it up, and a late copy gets 409 STALE_SEQ. A duplicate gets the byte-identical stored reply, even after the rules change. Invalid events never take a turn." |
| **1:30–2:00** · Ledger | PS §10.2 list beside `night.rs` | "Every money event goes through the pipeline in the spec's order: money in, frozen account, funds, rules, hold capacity, freeze, apply. HOLD reserves, LEGIT captures, FRAUD releases, and INTERNAL transfers credit the receiver. One lock per night means a 30-request rush on one account resolves exactly like a sequential run: in our stress test, exactly 10 approvals, in seq order." |
| **2:00–2:45** · Rule compiler | `prompt.txt` excerpt, then a `/debug/compile` call | "The desk's English is compiled once per unique text. Two model families answer in parallel. Their trees are put in canonical form, and if they agree we accept; if not, tie-breakers vote. Deterministic checks then reject any tree with a bad shape, an unknown operator, a number or quoted string that isn't in the text, or an invented field. Concepts the keyword table doesn't define become unknown facts, which read as missing, as the spec requires. Results are cached on disk, so later nights and restarts reuse them, and a rule that fails to compile is retried in the background instead of answering 422." |
| **2:45–3:05** · Restart journal | `tools/restart_test.sh` output | "Every stored reply is appended to a per-night journal on persistent storage. If the process restarts mid-night, the night is rebuilt from it and old replies are reused verbatim. Our restart test kills the server mid-night and both test nights still finish correctly, including a duplicate SESSION_START after the restart." |
| **3:05–3:35** · Evidence | Terminal: the summary lines | "The official Night 0 matches exactly. 15 hand-checked nights pass against production, also 10 at a time. 225 adversarial spec checks: 0 failed. 48 hand-computed facts in the feature test. A mutation fuzzer on the transfer endpoint: no 5xx, no non-JSON errors. And a 233-line labelled corpus measures the rule compiler." |
| **3:35–3:40** · Close | URL + repo | "Night Watch: exact rules, exact money, on a messy network. Thanks for watching." |

## Numbers used (source · when)
- 15/15 nights on prod, p50 243 ms: `tools/nightsim.py` · 10 Dec 19:16
- `--parallel 10`, 15/15 correct: nightsim · 10 Dec 19:16–19:26 (fill in max after the R2 redeploy)
- 225 checks, 0 failed: `tests/adversary_nights.py --url <prod>` · 10 Dec 19:28
- stress 11/11, 30-way rush → exactly 10 approvals in seq order: `tools/stress.py <prod>` · 10 Dec 19:16
- 48 facts: `cargo test` (`night::tests::features_by_hand`)
- fuzzer, no 5xx / non-JSON: `scripts/fuzz.py` on a TRANSFER body · 10 Dec 19:33 (local)
- restart test PASS: `tools/restart_test.sh` · local 10 Dec 19:24 (fill in the prod run)
- 233-line corpus: `tests/rules_corpus.jsonl` (issue #2)

## Recording checklist
- 1080p, terminal font ≥ 16 pt, no API keys, `env` files or `.env` on screen (close those tabs first).
- Upload **unlisted** (YouTube) or Drive with "anyone with the link"; open the link in a private window to test it.
- Paste the link into `docs/submission.md` before 21:40.
