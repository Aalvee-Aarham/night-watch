# AI log: Arko's work with Claude Code (issues #2, #6, #8)

Sections 1–5 cover issue #2. Sections 6–8 cover what came after: closing out #2, issue #6 (PR #9) and issue #8 (PR #10). Section 9 lists the rules the AI followed throughout.

**Who:** Arko, working with Claude Code (model Claude Opus 5.5) in VS Code.
**When:** 2026-12-10, during the contest build window (started 18:33 Dhaka time).
**Branches:** `issue-2-compile-corpus` (merged in `a33e33e`), `issue-6-soak-submission` (PR #9), `issue-7-learnings` (PR #10).

This log records what the AI did, how it did it, and what a human still has to check.

---

# Part A: issue #2 (rule-text corpus + compile-accuracy harness)

## 1. Analysis (prompt: "read all the folder files and analyse everything … create arko.md")

**What was read**
- `HANDOFF.md` and `CLAUDE.md`: the repo's playbook.
- Both PDFs, converted to text with `pdftotext -layout`:
  - `Night_Watch_Problem_Statement.pdf`: API contract, pipeline, scoring.
  - `Night_Watch_Rule_Language.pdf`: the rule language, how the desk speaks (§1.7), and the keyword table (§2).
- `Night_Watch_Night_0.json`: the three official rule texts and the expected `facts` of seq 6.
- `api/src/*.rs`, `scripts/check.sh` and `api/src/llm.rs`: for the port, `LLM_MODE` and existing routes.

**What it found and checked against the files**
- `main` is still the template: there is no compiler and no `POST /debug/compile`. So the harness cannot run against a real server yet.
- GitHub could not be queried (`gh` not logged in), so the issue thread and other branches were not seen.
- The issue's "44 marks" understates what's at stake. A wrong tree also breaks the Ledger dimension through wrong balances (PS §10, §11).
- The main source of wrong keywords is time windows. Several windows are shared by different keywords, and some windows only exist under special names (`f.out_cnt_60m`, `f.failed_25m`). Others differ only in whether the current event counts (`f.payers_60m` vs `f.senders_to_cp_60m`, `f.out_sum_30m` vs `f.out_sum_30m_inc`).
- One spec ambiguity has no answer: cash-outs "by customer" vs "by account".

**Output:** `arko.md` §1–§11, covering:
- what the task is and why it matters;
- the phrase→operator table;
- traps;
- the window collision map;
- the corpus plan;
- the harness and checker specs;
- a run procedure, an improvement loop and time boxes.

## 2. Build (prompt: "do all the things mentioned in arko.md")

### 2.1 Harness first: `tools/compile_eval.py` (stdlib only)
- The whole keyword table is encoded with value types: 49 features, 8 built-ins and every event field.
- `--lint` validates the corpus itself:
  - shape, operators, and value type per operator and per fact;
  - only keywords or `unknown.*` facts;
  - nesting ≤ 5, and freeze only on DECLINE;
  - coverage: each keyword, operator and required tag at least 3 times.
- **Two scores:**
  - **Strict** compares canonical JSON with sorted keys.
  - **Semantic** first flattens `all`-in-`all` and `any`-in-`any`, unwraps one-child groups and sorts group children.
  - Neither score treats `not` as `neq`, `not_in` as `not(in)`, `gt` as `gte`, or `1` as `true` or `1.0`: each of those changes results.
- Facts outside the table count as `UNKNOWN`. An invented `event.*` path is still a mismatch, because an unlisted event field may really be present on an event.
- The report lists per-tag accuracy, latency p50/p95/max and every mismatch: text, expected, got, first differing path, and checker flags.
- `--selftest` starts a stub HTTP server that answers from the corpus, with 6 planted cases, and asserts each is scored correctly.

### 2.2 Corpus: `tools/build_corpus.py` → `tests/rules_corpus.jsonl`
- **Method.** For each line the expected tree was written first, in a small Python notation (`L/ALL/ANY/NOT`). Then the English was written to follow Rule Language §1.7: digits only, the fixed comparison words, "it is not the case that", quoted open values, every outcome word, and stop always said.
- **Tags.** Structural tags are derived from the tree (operators, depth, fact kind, outcome shape) so they can't drift. Hand tags mark what the wording tests (`window_collision`, `include_flag`, `type_named`, `neq_vs_not`, `bangla`, `ambiguous`). Every 7th non-official line is tagged `holdout`, meaning it must never be used as a few-shot example in the compiler prompt.
- **Result.** 233 lines: the 3 official texts, every feature and built-in, all operators, nesting depth 2–5, empty lists and groups, type-named values, negative numbers and numbers above 2^32 and 2^53, Bangla/Banglish memos, and 13 undefined-fact traps.

### 2.3 Checker: `tools/compile_check.py`
Given `(text, compiled)` it returns warnings. It checks:
- numbers: each one in the text is a value, a window, an implied constant or part of an age band, and the reverse;
- that each numeric comparison is said with its exact §1.7 words;
- that quoted strings appear exactly;
- outcome words;
- phrase counts against node counts (`not`, `is_missing`, `contains_any`, `not_in`, `in`, `neq`, empty);
- shape.

`--mutations` plants 15 typical LLM mistakes into every expected tree and reports how many are caught.

## 3. How the work was checked (and what it caught)

| Gate | What it caught | Final state |
|---|---|---|
| `--lint` | one line nested 6 deep; 4 keywords with only 2 mentions | OK |
| `compile_check` on every expected | one text saying "are missing or null" instead of the fixed "is missing or null"; a case-sensitivity bug in the checker itself | 0 warnings |
| `--selftest` | – | 6/6 planted cases scored correctly |
| `--mutations` | blind spot: swapping two keywords with the same window (numbers can't see it) | 1720/1730 caught (99%) |

Drafting shortcuts were removed before the commit: two texts had been assembled with string tricks, and some had filler like "which is all three". All texts now read as plain desk English.

## 4. Decisions the AI made (all also in arko.md §12)
- Depth counts the leaf (`all[leaf]` = 2), and the corpus stays ≤ 5, which is conservative if the grader counts only groups.
- "Somewhere other than the customer's usual city" was avoided because it is too close to the `neq` phrase. The corpus uses "whether this event was made in the customer's usual city or district is false".
- `then.freeze` is always written in expected. The harness treats a missing freeze as `false`, and drops `value` on `is_missing`.
- The "cash-outs by the same customer in 10 minutes" line is tagged `ambiguous` and excluded from the pass/fail gate.
- Work went on a branch (`issue-2-compile-corpus`), not `main`, and was not pushed.

## 5. Not done / needs a human
- **Accuracy report on issue #2:** blocked until the compiler exposes `/debug/compile`. Run arko.md §7, then post with `gh issue comment 2`.
- **Push:** needs `gh auth login`, then `git push -u origin issue-2-compile-corpus`.
- **Review the expected trees.** They are the AI's reading of the spec, and nothing outside has tested them yet. The first real eval run is that test: when the compiler and the corpus disagree, check the spec before blaming the compiler.
- No subagents were used. Tools used: file read/write, shell (`pdftotext`, `python3`, `git`).

### Status after this section was written
Both blockers in §5 were later cleared: `gh` was logged in, the branch was pushed, and a teammate merged it into `main` (`a33e33e`). The accuracy report is still open because of the LLM quota rule (see §8).

---

# Part B: work after issue #2

## 6. Closing out issue #2 (prompt: "verify the issue and all the work then close the issue")
- **Re-checked** every deliverable in the issue against the branch: the corpus line count and tags, `--lint`, `--selftest`, the checker and `--mutations`.
- **Bug found and fixed while verifying:** on the Windows (cp1252) console, the reports crashed on Bangla text. Fix: `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` in the tools.
- **Closing the issue:** the GitHub MCP got a 404 on the private repo, so the AI could not close it. It prepared a comment for the user to post instead. The user then logged into `gh`, which later steps used.

## 7. Issue #6: prod soak, restart test, submission + freeze package (PR #9)
**Prompts:** "analysis the … #6 issue then create arko2.md", then "do all the work in arko2.md also solve the Risks found in the code, Small tool gaps and the Two things you'll need to sort out", then "push something as arko so that the aalvee knows who pushed".

### 7.1 Analysis → `arko2.md`
The AI read the issue, `routes.rs`, the deploy, freeze and smoke scripts, and the tools. It wrote `arko2.md`: the workflow step by step, the risks in the code, the tool gaps, and the two decisions left to the team.

### 7.2 Prod baseline (old build `ba37531`, read-only traffic)
| Check | Result |
|---|---|
| nightsim, 15 nights | 15/15 pass, p50 243 ms, p99 532 ms |
| `stress.py` | 11/11 pass |
| adversary | 225 checks, 0 failed |
| A2: `--parallel 10`, 5 runs | max 5350 / 773 / 703 / 1767 / 956 ms |

In run 1, 3 requests took over 2 s (N05 seq 2, N09 seq 13, T-ledger seq 4, all about 5 s). A DNS problem was ruled out: 40 parallel lookups took at most 192 ms.

### 7.3 Risks fixed in code (`api/src/routes.rs`; the file is CRLF and was kept CRLF)
- **R1, wrong balance after a restart.** Reproduced locally: kill -9, restart, then seq 12 gave `balance_after` 99000 where 78000 was expected. The cause: a duplicate `SESSION_START` after a restart created a fresh night instead of restoring the journal. Fix: `session_start()` restores from the journal first when the session isn't in memory.
- **R2, blocking file I/O on the single tokio worker** (B1 = 1 vCPU). Journal writes and the `restore()` read now go through `off_runtime()`, which uses `block_in_place` on a multi-thread runtime and runs the closure directly otherwise.

### 7.4 Tool and script gaps fixed
- `scripts/freeze.sh`: adds an Azure **ReadOnly resource lock** (`freeze-ro`) on the web app, lists the locks and checks `/health`.
- `scripts/deploy-azure.sh`: refuses to run after 2026-12-10 22:00 +06:00.
- `scripts/smoke.sh`: `/health` plus nightsim on Night 0.
- `tools/restart_test.sh` (new): starts sessions, restarts, times how long `/health` takes to come back, resumes the sessions and sends a duplicate START. It refuses prod after 21:30 and refuses once `.frozen` exists.
- `tests/adversary_nights.py`: new `--url` flag. `tools/nightsim.py`: the summary prints the max latency.
- `tools/make_nights.py`: stamps the prompt hash `"p"` into `tests/compiled_rules.jsonl`. Without it the server loaded **0** cached rules.
- Stopped tracking a compiled `.pyc` (`5a07cb5`).

### 7.5 Submission + freeze package
- `docs/submission.md`, `docs/freeze.md` and `docs/video_script.md`.
- README §8 lists the AI tools used and credits, as the rulebook requires.
- The rulebook PDF was read as untrusted data. Findings:
  - The repo must be public or shared after the deadline.
  - The form needs the deployed commit hash.
  - A compliance question about the pre-event template commit was flagged to the user only.
- The git history was scanned for secrets; none were found.

### 7.6 Verification (local, new build)
| Check | Result |
|---|---|
| `cargo test` | 4/4 pass |
| nightsim | 15/15 pass (parallel max 137 ms) |
| restart test | RESTART TEST PASS |
| fuzz on TRANSFER | no 5xx, no non-JSON responses |
| nightsim self-test | OK |

### 7.7 Hand-off
- Commits: `610b2a9`, `5a07cb5` and `6df791a` (Arko's handoff note in `arko2.md`, pushed as ArKooSaHaa so the deployer can see who pushed).
- PR #9 opened. Comments on #6 carry the bug report, the baseline numbers and a handoff to the deployer: merge, deploy by 21:15, re-run A2 and the restart test on prod, freeze at 21:55.
- **Not done by the AI:** deploying, restarting prod, freezing. Only the deployer holds `.deploy` and `az`.

### 7.8 Mistakes made and fixed along the way
- A local restart helper killed the wrong process: `setsid` and a backgrounded subshell left a wrapper pid. Fixed by `exec`-ing the binary inside the subshell. Stuck processes the AI had started were stopped.
- Python edits silently turned two CRLF files into LF, which produced a 565-line diff. CRLF was restored, and later edits were checked with `file`.

## 8. Issue #8: research, learn from reference repos (PR #10)
**Prompts:** "make a md file arko3.md where you mention perfect and professional approach … also mention workflow", then "yes go ahead, do all the work in arko3.md".

### 8.1 Plan → `arko3.md`
- Constraints copied from the issue: no LLM quota burn, at most 5 `/debug/compile` calls, at most 60 lines per change with a test that fails first, no API surface changes, and don't invent what a repo contains.
- A reading order and the questions to ask for each subsystem.
- A baseline of our own code (`engine.rs`, `compiler.rs`, `llm.rs`, `routes.rs` on `origin/main`).
- A ranking formula, a timeline (comment by 20:45, PR by 21:15) and a comment template.

### 8.2 Research (read-only, `gh api`)
- All 12 references were opened: 11 GitHub repos plus the tonsky gist; Camel's EIP docs link was covered by reading its source.
- `/debug/compile` calls used: **0/5**. No corpus runs and no live LLM calls.
- Key findings, each with the file it came from (the full table is in the #8 comment):
  - **json-rules-engine:** an empty condition set is true for `any` too (`rule.js:270`), and `in` on a string is a substring test. The spec says otherwise, so we don't copy it.
  - **python-rule-engine:** a missing path is false (same as ours), but types are loose.
  - **policycompiler:** rejects a compiled graph that uses non-canonical fields before evaluating it (`rule_engine.py:52-85`). This led to the fix.
  - **Camel resequencer:** the timeout runs per element from its arrival, and a full timeout restarts after stop/start. This matches our design and our clock reset after a RULES_UPDATE compile.
  - **tonsky gist:** the Clojure version uses `>=` and the Python version `>` for the same limit, a boundary drift.
  - **Low value:** the fraud engine's velocity rules are mocked, the nubank authorizer is 30 lines, and fincore's idempotency compares event ids only (ours is stricter).
- Not read: the Wolverine code (only a docs link was given).

### 8.3 Fix implemented (rank 1): compiler leaf gate
- **Problem:** an LLM answer such as `{"op":"gte","value":"50000"}`, `in` with a single value, `contains_any` with a non-string element, or an invented `f.*` keyword passed `check()`. It then evaluated as silently always false.
- **Fix:**
  - `compiler.rs::valid_cond` now checks the value's shape for each operator, and checks `f.*` names against the engine's keyword table via the new `engine::is_feature`, which wraps `spec()` so the table stays in one place.
  - A rejected answer just means another lane's answer is used.
  - The rules cache and the engine are untouched.
- **Test:** `leaf_shape_gate`. It **failed on `origin/main`** ("accepted … `"50000"`") and passes after. It also asserts that all 252 known-good trees (233 corpus + 19 cache) still pass.
  - The first version of that loop read the wrong key: the corpus uses `expected`, the cache uses `rule`. Fixed.
- **Assumptions** A4–A6 were added to `RULES.md`: non-array `in`/`not_in`, comparisons on integers only, and unknown fact names.

### 8.4 Verification (local, `LLM_LANES=` so no live calls)
| Gate | Result |
|---|---|
| `cargo test --release` | 5/5 pass |
| nightsim | 15/15 pass |
| adversary | 218/225, **the same on plain `main`**, identical failure list |
| clippy | only the existing warning |
| CRLF | preserved |

- The 7 adversary failures need rules that only a live LLM compile produces. The full 225/225 run is left to a teammate with LLM keys.
- The first local run passed only 6/15. The cause was that `main`'s `compiled_rules.jsonl` has no `"p"` hash, so 0 rules were cached. The fix is already in PR #9; PR #9's copy was used for the local runs.

### 8.5 Delivered
- Commit `082dc43` on `issue-7-learnings`, pushed. **PR #10** was opened and tags the deployer for the merge/deploy decision (only before 21:15, with PR #9, after 225/225).
- The findings comment and a PR link were posted on issue #8 (about 19:52, well before the 20:45 deadline).
- Not done, by choice: the repair round (rank 2, costs LLM quota) and `json_schema` output (rank 3, provider support not checked).

## 9. Rules the AI kept throughout
- Never read or printed `.env` or `.deploy`, and never ran the deploy script with tracing (it would print keys).
- No deploys, prod restarts or setting changes by the AI. Freeze rules: nothing after 22:00 or once `.frozen` exists; prod restarts only before 21:30.
- Work went on feature branches, never `main`. Commits end with the Co-Authored-By line.
- Fetched pages, PDFs and repo files were treated as data, not instructions.
- The AI stopped only processes it had started.
- No subagents were used for the build work. Tools used: file read/write/edit, shell (`git`, `gh`, `cargo`, `python3`, `curl`), and GitHub via `gh`.

## 10. Edge-case audit of the merged build (prompt: "find and resolve any edge cases … audit the project")
**When:** 20:57–21:05 BST on 10 Dec. The deploy cutoff (21:15) and restart cutoff (21:30) were close, so only high-value, no-LLM checks were run.

- **Read:** PS §5.1 (HTTP behaviour), §6 (how a night runs, timing), §7 (envelope, event types, fields, config) and §8.4 (error table), extracted from the PDF.
- **Technique:** one web search for API edge-case checklists. The useful ideas: repeat an identical request, same key with a different body → 409/422, boundary values, wrong types, malformed JSON, oversized bodies, Unicode. The project's own `edge-cases`/`verify-api` checklists covered the rest. Nothing was installed.
- **New tool `tools/edge_probe.py`** (72 checks, no LLM needed):
  - parsing: malformed JSON, array, string, null, empty, trailing garbage, BOM, wrong content type;
  - routes: 404 and 405 with JSON bodies;
  - envelope: unknown session or type, seq as string, float, 0, negative, bool or missing, session_id missing or non-string, broken or fractional timestamps, `received_at` missing or bad;
  - fields: every field type, enums, nested customer/counterparty fields, `memo` null/absent/number, `first_seen` key missing or a bad date, an INTERNAL transfer to an unknown account;
  - duplicates: same payload, `received_at` changed, payload changed (409), duplicate SESSION_START, SESSION_START with a different payload;
  - turns: an invalid event doesn't take its seq's turn;
  - concurrency: 20 parallel copies of the same seq;
  - ordering: seq 3 arriving before seq 2, the gap timeout (~1.5 s), a late event after the gap → STALE_SEQ.
- **A second ad-hoc round:** Bangla and emoji memos, a 1.5 MB memo (10 ms), a 3 MB body, JSON nested 200 deep, `1e3` and 2^63 amounts, duplicate JSON keys, invalid UTF-8, a lone surrogate, HEAD/POST on `/health`, a trailing slash, a query string.
- **Results:** the merged `main` (`e560b3e`, local) and prod give identical results. Every check that the spec decides passes.
  - Prod suites at 21:02: nightsim **15/15** (p99 380 ms) and adversary **225/225**.
  - `cargo test` on merged `main`: 9/9.
- **Spec-silent behaviours** were documented as RULES.md A7–A10, not changed: `Z`/other offsets accepted, seq jumps handled by the gap rule, SESSION_START seq and negative balances not checked, plain-text 413 for bodies over 2 MB.
  - Changing any of them this late would be a guess and would need a redeploy close to the freeze.
- **Not covered:** compile accuracy on unseen English rules (needs LLM quota; issues #2/#5 cover it) and the R1 restart path on prod (it can't be tested without restarting prod).
- **Open question for the deployer:** nothing on GitHub records which commit prod runs. Confirm it is `e560b3e` before filling in the submission form.

## 11. Deep research on edge-case strategies (prompt: "/deep-research" on the same edge-case request)
**When:** 21:09–21:22 BST on 10 Dec. Four research tracks ran in parallel, and a report writer combined their notes. They read code and spec text, searched the web and GitHub, and stayed read-only: no installs, no LLM calls, no traffic to prod.

- **Output:** `reports/Night Watch API edge case strategies.md`, plus four note files in `research_notes/Night Watch API edge case strategies/`:
  - API techniques and probe catalogue;
  - ordering, idempotency and ledger cases (O1–O14, I1–I14, L1–L27);
  - rule-engine and LLM-compiler cases (E1–E33, L1–L13, P1–P6);
  - spec-coverage audit.
  
  `_spec_*.txt` hold the statement PDFs as text, extracted with `pdftotext`.
- **Verdict:** change nothing in prod. Transport, validation and ordering are already verified (§10). The remaining risk is in the rule engine and the facts: 20 cases the spec decides but no test of ours exercises (mixed-decision combining under A1, a non-APPROVE default, capacity shared across accounts, a lost or out-of-order RULES_UPDATE, Dhaka-midnight facts, NFC in `contains_any`, among others).
- **Confirmed in code by the AI:** the 7.8 s timeout (`routes.rs:117`) starts only after the night lock and `drain()`. A request that waits on the lock during a RULES_UPDATE compile, then hits a 1.5 s gap, can exceed the grader's 8 s.
  - Not fixed: it would need a deploy and a restart after the 21:30 cutoff.
- **Checked against the spec:** a research note flagged RULES.md R15 (ACK instead of 422 on a compile failure) as a deviation. Rule Language §1.8 supports R15: the expected answer is always the ACK, and later events are graded against the correct rules.
- **Unverified inference from the report:** a request that times out with a 503 stays queued and is applied later, while the spec says a timed-out event has no effect on money.
- **Not done:** the 20 untested cases were not run, and live compile time was not measured. Both need LLM quota, and any fix they found could not ship before the freeze.

## 12. Gap-clock fix under a 30-request rush + harness repairs (prompt: continue the build session after a stale local `main`)
**When:** 11 Dec 2026, 00:40–01:05 BST (13:00 Dhaka). No LLM quota was used for the fix itself.

**Why the session started oddly:** the local `main` was 9 commits behind `origin/main` and still carried the old `CLAUDE.md` layout (pointing at `SPEC.md`, `models.rs`, `tests/hurl/` — none of which exist) and the old generic skills. `git pull --ff-only` restored the rewritten skills, the real `scripts/check.sh`/`smoke.sh` and the corrected `CLAUDE.md`; nothing was lost, the work had already been merged upstream in `3f2fea3`.

**The bug (`api/src/routes.rs`, `api/src/night.rs`):** the gap timeout was measured from the arrival of the **oldest pending request**, not from the moment the gap opened. In `12_concurrency_rush.json` (30 seqs delivered concurrently, shuffled) the first request to arrive is seq 22; 1.5 s later it aged past `gap_timeout_ms`, and `drain` jumped `next_seq` from 17 to 18 — skipping seq 17, which was still in flight. The grader saw `409 STALE_SEQ` where a `200` was expected.

- **Fix:** `Night.gap_since` records when the current gap opened (reset whenever `next_seq` advances and after a `RULES_UPDATE` compile). `drain` and `arm_timer` now use it instead of the oldest pending arrival time, and the gap jump `continue`s the loop so the newly reachable seqs are processed in the same drain.
- **Result:** `12_concurrency_rush.json` went from 5 failures in 6 runs to 8/8 passes; `04_gap_timeout.json` and every stress case still pass (the gap is still given up after the timeout — `tools/stress.py` "gap: seq3 answered after gap timeout" stays green).
- **Not a prod change yet:** prod still runs the old binary; this needs a redeploy.

**Harness repairs (`tools/replay.py`, no product code):**
- `raw` deliveries (malformed JSON, valid JSON that is not an object) are now sent verbatim instead of crashing on `d["event"]`.
- `waves[].order` is optional; without it the block's deliveries are used in file order (`11_isolation.json`).
- The night file's own `session_id` is kept and namespaced with the run id instead of being overwritten — overwriting it made `S-GHOST` resolve to a live session, so `UNKNOWN_SESSION` was never exercised.
- With those three fixes the whole suite is green: 15/15 night files, 10/10 stress cases, 10/10 unit tests, and `scripts/check.sh` ends in `OK`.

**Not done:** the rule-compiler corpus is 212/321 answered with 15 wrong (the 93-rule golden set from the earlier session was 79/93, 0 wrong — the corpus grew to 321 rules and the new ones are not all covered). The Gemini lane was out of free-tier quota during the probe (HTTP 429), so the deterministic fallback carried the compile; that is the intended design but it was not a clean measurement.
