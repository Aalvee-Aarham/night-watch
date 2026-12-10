# AI log: issue #2 (rule-text corpus + compile-accuracy harness)

**Who:** Arko, working with Claude Code (model Claude Opus 5.5) in VS Code.
**When:** 2026-12-10, during the contest build window (started 18:33 Dhaka time).
**Branch:** `issue-2-compile-corpus`, commit `fa7e7af`.

This log records what the AI did, how it did it, and what a human still has to check.

---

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
