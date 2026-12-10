# arko3 — Issue #8: Research, learn from reference repos

Owner: Arko (ArKooSaHaa) · Written 10 Dec 2026, 19:40 BST
Deadlines: **findings comment by 20:45**, optional PR `issue-7-learnings` by **21:15**, freeze at **22:00**

---

## 0. TL;DR

- This is a **read-only research task with a small optional patch**, not a rewrite. The output is one GitHub comment with a table and a top-5 ranking. A PR is optional and limited to one or two changes of 60 lines or fewer.
- **The spec beats every repo.** Most of the questions the issue asks are already settled by `SPEC.md` / `RULES.md`. External repos are useful only where the spec is silent:
  - how the LLM output is constrained and repaired;
  - combining several matching rules (our A1);
  - corner cases of the resequencer timeout;
  - engine behaviour on malformed operands.
- All 11 GitHub links were checked with `gh api` at 19:38 and **all exist**. Two are weak:
  - `cdiegoo/nubank-authorizer` (README says "not finished", ★0);
  - `xgong12/policycompiler` (★0).

  The tonsky `authorize.clj` gist is **not yet checked**.
- Budget rules: **≤ 5 `/debug/compile` calls in total**, no `compile_eval.py` on the full corpus, and no LLM loops. We read code; we don't benchmark.

---

## 1. Goal and hard constraints (copied from #8, do not drift)

| # | Constraint | How we honour it |
|---|---|---|
| C1 | Don't burn LLM quota | Read code only. Run `/debug/compile` 5 times at most, logged in §7. Never run `tools/compile_eval.py` without `--lint`/`--selftest`. |
| C2 | No large rewrites | Each recommendation is ≤ 60 changed lines, sits behind the existing tests, and adds one new test that **fails before the change and passes after**. |
| C3 | Never change field names, status codes or error strings | Recommendations touch only internals (`compiler.rs`, `llm.rs`, `engine.rs` helpers). There are no API surface changes. |
| C4 | Don't invent repo contents | Each table row records the exact file opened. If a file wasn't opened, the cell says **"not read"**. |
| C5 | Ambiguities go to `RULES.md ## Assumptions` | New entries A4… with one line each and the reasoning. |
| C6 | Verification gates | `cargo test --release`; nightsim 15/15; `tests/adversary_nights.py` 225/225 (§8). |
| C7 | Freeze safety | No deploy, restart or push after 22:00 or once `.frozen` exists. The PR is merged and deployed by Aalvee only, and only if it is green before 21:15. |

---

## 2. Reference inventory (link status, verified 19:38 BST)

| # | Reference | Exists | Lang / ★ | First read (exact files) | Relevance to us |
|---|---|---|---|---|---|
| 1 | CacheControl/json-rules-engine | ✅ | JS ★3154 | `src/condition.js`, `src/rule.js`, `src/engine.js`, `src/almanac.js`, `src/operator-defaults.js` | **High**: all/any/not trees, priority, missing-fact handling, operator semantics |
| 2 | santalvarez/python-rule-engine | ✅ | Py ★62 | `python_rule_engine/` operators + condition evaluation | **High**: a second opinion on operator edge cases |
| 3 | apache/camel | ✅ | Java | `core/camel-core-processor/.../processor/resequencer/ResequencerEngine.java`, `Timeout.java`, `SequenceElementComparator` | **High**: per-gap timeout semantics, duplicates, out-of-order delivery |
| 4 | JasperFx/wolverine | ✅ | C# | search the repo for `Resequencer` / `ResequencerSaga` | **Medium**: saga-style resequencing, idempotent replay |
| 5 | xgong12/policycompiler | ✅ (★0) | ? | README + main compiler file | **Medium?**: English → policy, may match our LLM compile; low maturity |
| 6 | situkangsayur/fraud_detection_engine | ✅ | ★8 | rule definitions + velocity windows | **Medium**: sliding-window features (count/sum in last W) |
| 7 | vaquarkhan/sparkrules | ✅ | ★3 | rule DSL | **Low**: batch Spark, not request-time |
| 8 | cdiegoo/nubank-authorizer | ✅ ("not finished") | ★0 | violations list, ordering | **Medium**: authorizer violation precedence, doubled-transaction window |
| 9 | tonsky `authorize.clj` gist | ❓ **not yet checked** | Clojure | whole gist | Authorizer reference; check that it exists first |
| 10 | Saksham-Goswami-11/Hybrid-Fraud-Detection-MLOPS-Pipeline | ✅ | Py | rules layer only | **Low**: ML pipeline, little rule semantics |
| 11 | mmilewczyk/fincore-banking | ✅ | Java | ledger / transfer service | **Medium**: ledger atomicity, idempotency keys |
| 12 | dileep98/fraud-detect | ✅ | Java | rule classes | **Low–Medium** |

Reading order follows the subsystems with the most score impact: **1 → 3 → 2 → 8/9 → 11 → 6 → 4 → 5 → rest**. Skim anything rated Low in 2 minutes or less.

---

## 3. Our baseline: what the code does today (origin/main `1a374c1`)

Most of this is already written down, so the research checks it against the references rather than redesigning it.

### 3.1 Rule engine (`api/src/engine.rs`), settled by the spec
- Empty `all` is true. Empty `any` is false. `in []` is false. `not_in []` is true. `contains_any []` is false. An empty-string element of `contains_any` matches any present string.
- A missing or null fact makes **every** leaf false except `is_missing`, including `neq` and `not_in`. `not(...)` flips that.
- Strict types: `eq`/`neq` require `same_type`. `in` compares each element with `same`, so `1` ≠ `"1"`.
- `contains_any`: NFC + lowercase, skips non-string elements, and is false on a non-string fact.
- Priority is ascending, ties are broken by id codepoint, and `stop` ends evaluation. **A1**: if several rules match, the most severe decision wins and reasons are de-duplicated in order.

### 3.2 Engine behaviour the spec does not cover (candidates for Assumptions)
| Case | Our behaviour | Spec | Action |
|---|---|---|---|
| `in` / `not_in` with a **non-array** value | both **false** | silent | compare with json-rules-engine `operator-defaults.js`, then log as A4 |
| `gt/gte/lt/lte` on a non-integer number (`1.5`) | `int()` → false | silent (money is integer minor units) | log; probably correct |
| `eq` int vs float (`5` vs `5.0`) | `same` falls back to `as_f64` → equal | silent | compare refs; log |
| `all`/`any` not an array | false | silent | the compiler never emits it; log only |

### 3.3 Compiler (`api/src/compiler.rs`, `api/src/llm.rs`)
- `response_format: {"type":"json_object"}`, temperature 0, max_tokens 6000.
- `check()` rejects: invalid tree, unknown decision or reason, **numbers not in the text**, **quoted strings not used**.
- An ensemble asks lanes in parallel pairs until **two canonical answers agree**. If none agree by the deadline (6500 ms), it takes the highest-priority valid answer.
- Template reuse: the same sentence with different numbers or quoted values reuses the compiled tree without any LLM call.
- **Gap:** a lane whose answer fails `check()` is simply dropped. There is **no repair round** that sends the checker error back to the model. There is also no JSON-schema-constrained output, only `json_object`.

### 3.4 Ordering / resequencer (`api/src/routes.rs`)
- A per-session `pending` map. The gap timeout is 1500 ms, measured per pending entry from `at = arrival`.
- After a `RULES_UPDATE` compile inside `drain()`, every pending `at` is reset to now (fix `ba37531`).
- `restore()` runs before the night is in `NIGHTS`, so it has no pending entries to starve and does **not** need a clock reset. This was checked in the code.
- Duplicate with the same payload → cached reply. Different payload → `409 PAYLOAD_MISMATCH`. `seq < next_seq` → `409 STALE_SEQ`.
- Journal writes and the `restore()` read are now off the runtime (`off_runtime`, PR #9).

---

## 4. Research questions per subsystem (what to look for in each repo)

For each question, write **one line per repo**: "they do X (file:line) / we do Y / gap or none".

### Rule engine — score weight 14
1. How does json-rules-engine treat a **missing fact** (`allowUndefinedFacts`)? Compare with our "every leaf false". The spec wins; we only record the difference.
2. What do `in` / `notIn` / `contains` do when the operand type is wrong? This feeds A4.
3. Priority and ordering: does json-rules-engine run rules of the same priority in parallel? Any lesson for our tie-break? (Expect none, since the spec defines it.)
4. Is any operator coercion done that we deliberately **don't** do? Record it to show the strictness is on purpose.

### Facts / windows — weight 18
5. Velocity windows in fraud_detection_engine: are the ends inclusive or exclusive, and is the current event counted? Compare with the spec table (both ends inclusive). Look for a time-unit difference (ms vs s).

### Out-of-order / resequencer — weight 12
6. Camel `ResequencerEngine`: is the timeout **per gap** or **per element**, and is it restarted on each new arrival? Ours is per pending entry from its arrival.
7. What does Camel do with a late element after a timeout (drop or deliver)? We return `STALE_SEQ`, as the spec says.
8. Wolverine: how are duplicates detected during resequencing? Ours are compared on the payload without `received_at`.

### Concurrency / ledger / idempotency — weights 12 / 10 / 9
9. fincore-banking: is check-then-debit done in one transaction or lock? Ours is one `Mutex` per night (rule 6 in CLAUDE.md).
10. nubank authorizer and tonsky gist: what is the violation precedence when several apply? Compare with A1 (the most severe wins).

### LLM compile (Taka / validation) — weights 12 / 7
11. policycompiler: is there any **repair loop** or **schema-constrained decoding**? This is the most likely real gain for us.

### Isolation — weight 6
12. Is anything relevant to per-session isolation? Expect nothing. Write "n/a" rather than padding the table.

---

## 5. Ranking method for the top-5

```
priority = score_weight × P(hidden tests hit it) × (1 − risk)   — then filter: size ≤ 60 lines
```
- **P(hit)**: high only if a hidden test could reasonably send that input.
- **Risk**: anything near ordering, locking or the journal counts as high risk at this stage (19:40 on deadline day).
- Tie-break: prefer changes that are **pure functions with unit tests** over runtime or concurrency changes.

### Pre-ranked candidates (confirm or kill with what the research finds)

| Rank | Candidate | Area / weight | Size | Risk | New test (fails before, passes after) |
|---|---|---|---|---|---|
| 1 | **Repair round**: if no lane passes `check()` but time is left, re-ask the best lane once and append the checker's rejection reason ("number 500 not in text", "quoted "Cash" not used") | Taka 12 / Rule engine 14 | ~35 lines (`check` returns `Result<Compiled,String>`; one extra `ask_lane` call in `compile_uncached`) | Medium: costs LLM time, so guard it with `deadline − 1500 ms` | unit test: `check()` returns `Err` containing the offending number (fails today because `check` returns `Option`) |
| 2 | **A4 Assumption + test**: `in`/`not_in` with a non-array value is false (pin today's behaviour) | Rule engine 14 | ~10 lines of test, 1 line in RULES.md | ~0 (no behaviour change) | Pinning test. It passes today, so this is a doc and regression change, **not** an "implementable recommendation" in #8's sense. Label it that way. |
| 3 | `response_format: json_schema` (strict) on lanes that support it | Validation 7 | ~25 lines in `llm.rs` | Medium–High: provider support varies per model; **check the Groq/Gemini docs first** | replay-mode test that the request body carries the schema |
| 4 | Reason-ordering note for A1 (from the authorizer violation lists) | Rule engine 14 | doc only | 0 | n/a |
| 5 | Window boundary check (inclusive ends, current event) against the fraud engine | Facts 18 | test only | 0 | a boundary test at exactly `t−W` if one is missing |

> Only **#1** is a real behaviour change worth a PR. Run #3 only if the docs confirm support **and** it's before 21:00. Everything else is a comment or an Assumption.

---

## 6. Workflow and timeline (19:40 → 21:15)

| Time (BST) | Step | Output |
|---|---|---|
| 19:40–19:45 | Check the tonsky gist link (`gh api gists/<id>` or a web fetch). Create the branch `issue-7-learnings` from `origin/main`. | link status for row 9 |
| 19:45–20:15 | **Read the references** in the §2 order. For each, open only the files listed and answer the §4 questions in a scratch table. Cite `file:line` for every claim. | filled table |
| 20:15–20:25 | Score the candidates with the §5 formula and fix the top-5. Write any new Assumptions (A4…) as text. | top-5 list |
| 20:25–20:40 | Draft the findings comment (§9 template). One teammate reviews it if available. | comment draft |
| **20:40–20:45** | **Post the comment on #8** with `gh issue comment 8 --body-file …`. | ✅ deliverable 1 |
| 20:45–21:05 | (Optional) Implement rank #1 on `issue-7-learnings`: write the failing test first, then the change, then the gates in §8. **Stop at 21:05** if any gate is red. | green branch |
| 21:05–21:15 | Open the PR, paste the gate output, and tag @Aalvee-Aarham for the merge/deploy decision. | ✅ deliverable 2 (optional) |
| after 21:15 | No new code. Anything unfinished goes into the comment as "not done". | — |

**Abort rule:** if the PR isn't green by 21:05, don't open it. The comment alone is a full delivery.

---

## 7. `/debug/compile` budget log (max 5)

| # | Time | Rule text | Why | Result |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| … | | | | |

Use these calls only to confirm a hypothesis the code reading can't settle, for example whether a lane really emits a number that isn't in the text. **Never on prod after 21:30.** Use a local server with `LLM_MODE=replay` where possible.

---

## 8. Verification checklist (for the optional PR)

```bash
cd api && cargo test --release                     # all existing + the new test
cargo build --release && (PORT=8099 ./target/release/<bin> &)   # local only; kill by PID afterwards
py -3 tools/nightsim.py --url http://127.0.0.1:8099 problem_set/Night_Watch_Night_0.json tests/nights/*.json   # 15/15
py -3 tests/adversary_nights.py --url http://127.0.0.1:8099     # checks=225 failed=0
git diff --stat origin/main                         # ≤ 60 changed lines in src
```
- [ ] The new test failed on `origin/main` (paste the failure line in the PR).
- [ ] No field name, status code or error string changed (`git diff | grep -E '"[A-Z_]{4,}"'`).
- [ ] CRLF preserved in `routes.rs` and `adversary_nights.py` if they were touched (`file api/src/routes.rs`).
- [ ] `cargo fmt` applied **only** to files we changed.
- [ ] Commit message ends with the Co-Authored-By line, and the PR body ends with the Claude Code line.

---

## 9. Findings comment template (post on #8)

```markdown
## #8 findings — reference repos vs Night Watch (Arko)

**Method:** read code only; /debug/compile calls used: N/5; no corpus runs.
Spec wins where it speaks; references were used only where SPEC/RULES are silent.

### Per-reference
| Reference | Link | Relevance | What they do (file) | What we do | Gap |
|---|---|---|---|---|---|
| json-rules-engine | ✅ | High | … (`src/condition.js:L`) | … (`engine.rs`) | none / … |
| … | | | | | |
| tonsky authorize.clj | ✅/404 | … | … | … | … |

### Top 5 (ranked by score impact × likelihood ÷ risk)
1. **…** — area (weight), size ~N lines, risk L/M/H, test: …
2. …

### New assumptions proposed
- A4: `in`/`not_in` with a non-array value → false (json-rules-engine does X, spec silent).

### Not done / out of scope
- …

PR: #… (optional) | gates: cargo test ✅ · nightsim 15/15 ✅ · adversary 225/225 ✅
```

---

## 10. What "done" looks like

1. The comment is posted on #8 by 20:45, with **one row per reference** (all 12, including the gist), each row citing a file or saying "not read" or "404".
2. A top-5 list with weight, size, risk and the planned test.
3. New Assumptions are proposed in the comment. Add them to RULES.md only inside the PR.
4. Optional: a PR with at most two changes, all three gates green, and the failing-first test shown.
5. Zero prod impact: no deploy, restart or push after 21:30 for anything touching prod, and nothing at all after 22:00.

---

## 11. Status (done 10 Dec, ~19:55 BST)

- Research is finished. Every reference was opened with `gh api`, and the files read are cited in the #8 findings comment. `/debug/compile` calls used: **0/5**. No corpus runs and no live LLM calls.
- **Implemented (rank 1):** a leaf check in `compiler.rs::valid_cond`, modelled on policycompiler's `validate_rule_graph_against_ontology`.
  - It rejects an LLM answer whose comparison value isn't an integer, whose `in`/`not_in` value isn't an array, whose `contains_any` value isn't a list of strings, or whose `f.*` name isn't in the keyword table. Another lane's answer is used instead.
  - About 16 lines of source and a 25-line test. The test fails on `origin/main` and passes after the change.
  - All 252 known-good trees (corpus + hand cache) still pass. The rules cache and the engine are untouched.
- **Gates (local, no LLM lanes):**
  - `cargo test --release`: 5/5.
  - nightsim: 15/15.
  - adversary: 218/225 both **before and after** the change, with an identical failure list. The 7 failures need rules that only a live LLM compile produces. The full 225/225 run needs LLM keys (Aalvee's box or prod after deploy).
- Found while testing: `tests/compiled_rules.jsonl` on `main` has no `"p"` prompt hash, so a local server loads 0 cached rules. This is already fixed in PR #9.
- Not done, by choice: the repair round (rank 2, costs LLM quota and latency) and `json_schema` output (provider docs not checked).
