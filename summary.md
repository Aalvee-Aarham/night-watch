# Issue #6: Prod soak, restart test, submission + freeze package

Branch: `issue6` (the issue asked for `issue-6-soak-submission`; the branch name follows the team lead's request). Findings and risks: [issues.md](issues.md).

## What was added or changed

| File | Change |
|---|---|
| `tests/adversary_nights.py` | `--url` flag (defaults to `http://127.0.0.1:18080`), so the 225 checks can run against prod. |
| `tools/nightsim.py` | The summary line also prints **max** `/decide` latency (gap waits and compiles excluded), next to p50/p99. |
| `tools/stress.py` | An HTTP error with a non-JSON body (an Azure proxy page) is reported as `{"_raw": ...}` instead of crashing the whole run. This happened once on prod (see issues.md F2). |
| `docs/video_script.md` | A 3½-minute script: problem, architecture, ordering, ledger, LLM ensemble, restart journal, test evidence. |
| `docs/submission.md` | The PS §13 checklist: URL, repo, organizer collaborator, video, who submits, by 21:45. |
| `docs/freeze.md` | The 22:00 freeze steps, what the lock does and doesn't block, the no-touch list, the `/health` watch rota. |

`--parallel N` already existed in nightsim (issue #1), so it wasn't added again.

## Part A: production soak results (10 Dec, 19:10–19:40 BST, from a home connection in Bangladesh)

| Run | Result |
|---|---|
| `nightsim` Night 0 + 14 synthetic nights, sequential | 14/15 on the first run. N05 failed only on latency: one request took 2578 ms. Three N05 reruns: one more 2.6 s spike on a different delivery, then 2× PASS. **The cause is our client network, not prod** (F1). p50 401 ms, p99 1253 ms, max 2578 ms. |
| `nightsim --parallel 10`, all 15 nights, 2 runs | **15/15 and 15/15.** p50 335/359 ms, p99 947/829 ms, max 959/862 ms over 167 requests (gap waits excluded). No request over 2 s. |
| `tools/stress.py <prod>` | First run crashed: prod sent a non-JSON HTTP error at about 19:15 BST (F2). Rerun: **all 11 checks PASS** (gap timeout, stale, dup, mismatch, 30-way rush, 8 parallel nights). |
| `tests/adversary_nights.py --url <prod>` | First run: 225 checks, 4 failed, all `status None` (no response) in the same 19:15 window (F2). Rerun: **checks=225 failed=0**. |
| Baseline | `GET /health` costs 0.43–0.77 s from here: each request opens a new TLS connection to Indonesia Central. All latencies above include this. They're raw numbers, with nothing subtracted. |

**Latency breakdown** (150 fresh connections, `POST /decide`; probe script in the PR comment):

| Phase | p50 | p99 | max |
|---|---|---|---|
| DNS | 66 ms | 427 ms | 435 ms |
| TCP connect | 89 ms | **2298 ms** | **2300 ms** |
| TLS | 93 ms | 567 ms | 778 ms |
| Server (request sent → first byte) | 178 ms | 403 ms | 486 ms |

The 2.3 s outliers are all in TCP connect, a SYN retransmit on our side. The server never took more than 486 ms, including the round trip. PS §12's enforced limit is 8 s per request; 2 s is our own stricter bar.

### Restart recovery
- **Locally: PASS.** Release build, `NIGHTS_DIR` and `RULES_CACHE` in temp dirs. The steps:
  1. `replay.py --sid SOAK-LOCAL --part 0:6 tests/nights/t01_ledger.json` → PASS.
  2. The process was killed hard, then started again. `/health` was back in **119 ms**, and the log said `restored night SOAK-LOCAL up to seq 5`.
  3. `--part 6:17` → **PASS** (11 deliveries).
- **Control:** the same restart with an empty journal dir makes `--part 6:17` fail with `UNKNOWN_SESSION`. So the test really checks recovery.
- **On prod: NOT DONE. The owner needs to run it.** This machine has no `az` CLI and no `.deploy`, and Azure login needs the owner's MFA. The issue also requires announcing a prod restart in the issue first. Commands for the owner, **before 21:30 BST**, in Git Bash, from the repo root:
  ```bash
  P=https://hackapi-0575530484.azurewebsites.net; SID=SOAK-$(date +%H%M)          # fresh sid, never reuse one
  py -3 tools/replay.py --url $P --sid $SID --part 0:6 tests/nights/t01_ledger.json
  T0=$(date +%s); az webapp restart -g rg-hack -n hackapi-0575530484
  down=0; while :; do c=$(curl -s -o /dev/null -m 5 -w '%{http_code}' $P/health); [ "$c" != 200 ] && down=1
    [ "$c" = 200 ] && { [ $down = 1 ] || [ $(( $(date +%s)-T0 )) -gt 120 ]; } && break; sleep 1; done
  echo "first 200 after restart: $(( $(date +%s)-T0 )) s (saw downtime: $down)"   # grader allows 90 s
  py -3 tools/replay.py --url $P --sid $SID --part 6:17 tests/nights/t01_ledger.json   # must PASS
  ```
  `saw downtime: 0` means the old process kept answering through the restart (no visible gap). The number is then an upper bound on time-to-ready, not a measured cold start.

### Other checks
- `py -3 tools/test_nightsim.py` → `self-test OK`, after the nightsim change.
- `cargo test --release` → 4 passed, including `night::tests::features_by_hand` (48 hand-computed facts).
- `fuzz.py` was **not** re-run in this issue. The video's "540 mutations, no 5xx" comes from README §4.

## Part B: submission package
- `docs/video_script.md`, `docs/submission.md` and `docs/freeze.md` are done.
- **Still TODO for a human:**
  - the organizer's GitHub handle (from the Participant Guidelines; it isn't in the repo);
  - the video link;
  - the name of whoever submits the form by 21:45;
  - the watch-rota names.
- The evidence counts in the video were checked against this run, not copied from the issue. The issue said "15 synthetic nights"; the repo has **14** synthetic nights (13 + `t01_ledger`) plus Night 0, so 15 nights in total.

---

# Issue #5: Quota-aware compile accuracy eval + prompt tuning

Branch: `issue5` (the issue asked for `issue-5-prompt-tuning`; the name follows the team's `issue1`/`issue6` pattern). Run on 2026-12-10, 19:39–20:10 BST.

## What changed

| File | Change |
|---|---|
| `tools/compile_eval.py` | `--sample N --seed S`: stratified sample. Every tag at least once, priority tags (`include_flag`, `window_collision`, `unknown`, `not`, `neq`, `empty_*`, `type_named`, `nested`) up to 3 times, `holdout` lines first. Skips the prompt's own examples (corpus lines 1 and 3) and template twins (same text up to numbers/quoted values, which the server answers from `from_template` with no LLM call). `--lines 4,17` re-runs chosen lines. `--sleep S` paces requests. One progress line per request on stderr. `--selftest` still OK. |
| `api/src/prompt.txt` | 4 small edits, each from a real mismatch or from the issue's list (see below). |
| `summary.md` | This report. |

## How it was run

```
cd api && cargo build --release
PORT=18081 ENV_FILE=../env RULES_CACHE=../eval_cache.jsonl NIGHTS_DIR=../eval_nights ./target/release/api.exe
py -3 tools/compile_eval.py --url http://127.0.0.1:18081 --sample 40 --seed 1 --sleep 25 tests/rules_corpus.jsonl
```
Sample (seed 1): lines 81,74,84,53,38,40,221,214,216,200,172,170,180,168,211,186,187,188,191,190,189,192,193,194,179,175,207,233,183,2,209,102,39,32,18,88,11,4,144,67. Every one of the corpus's 47 tags is covered, 20 lines are `holdout`.

## Results

| Run | Prompt | Lines | Semantic | Strict | p50 / p95 / max | HTTP errors |
|---|---|---|---|---|---|---|
| 1 | old | 40 (sample) | **37/40 = 92.5%** | 67.5% | 1.56 / 6.53 / 6.54 s | 0 |
| 2 | tuned | 3 failing + 5 passing (2,74,88,172,209) | **8/8 = 100%** | 37.5% | 3.46 / 5.78 / 5.78 s | 0 |

- **Semantic is the number that scores marks.** Strict is low by construction: `compiler.rs::check` returns `canon(when)`, which already flattens, sorts and unwraps groups, so the spoken grouping never reaches the eval. Don't tune against strict.
- Lanes in run 1: `groq` (gpt-oss-120b) 40/40 valid, `gemini` (3.5-flash) 37/40, `qwen` 6/8, `gemini38` 0/8 (every key 429), `gemini37` 0/1, `oss20` 1/1. 20 Gemini key requests got HTTP 429 "exceeded your current quota", but the lane recovered on other keys. 2 texts had no agreement and used the highest-priority answer. Run 2: no disagreements.
- The full report for run 1 (per-tag table, every mismatch with expected and got) was posted on issue #5.

## Every mismatch (run 1)

All three are compiler bugs. No corpus bug was found, so `tests/rules_corpus.jsonl` is unchanged.

| Line | Text (short) | Expected | Got | Rule Language line that settles it | Fix |
|---|---|---|---|---|---|
| 40 | "…failed to log in 3 or more times in the 25 minutes before this event and the amount is 10000 Taka or more" | `f.failed_25m gte 3` | `f.failed_logins_25m` (an invented name, read as unknown) | §2 keyword table: the 25-minute window is `f.failed_25m`, the other windows are `f.failed_logins_{N}m` | Prompt: one line mapping each failed-login window N to its keyword, with `f.failed_25m` flagged as a different name. `compile_check.py` caught it: "fact 'f.failed_logins_25m' is not a keyword". |
| 170 | "If it is not the case that the merchant's country is "BD", and the merchant sells "GROCERY", hold it…" | `all[not(country eq BD), category eq GROCERY]` | `not(all[country, category])` | §1.7 "not: 'it is not the case that …', said once over the whole group it covers" + "Grouping: nested all/any are said as 'both … and …', 'either … or …', 'all of these: …', 'any one of these: …'". No group word follows "not the case that", so it covers one leaf. | Prompt: a group is always announced by a group word, so "not the case that X, and Y" → `all[not X, Y]`. |
| 211 | "…any one of these is true: A, or all of these are true: B, C, and any one of these is true: D, or both E and F." | `any[A, all[B, C, any[D, all[E,F]]]]` | `any[A, all[B,C,D], all[E,F]]` | §1.7 Grouping (spoken lists). The trailing "or both E and F" is part of the list still open. | Prompt: a spoken list stays open to the end of the sentence, and later items belong to the innermost open list, with an abstract A–F example (not corpus text). |

## Prompt diff (`api/src/prompt.txt`)

1. After the `not` line: the scope rule for `not` (it covers only the next leaf unless a group word follows) and the innermost-open-list rule, with an abstract example.
2. Failed logins: the two lines `f.failed_25m` / `f.failed_logins_{20,30,45,60}m` merged into one N→keyword line. Any other N → unknown.
3. The issue's same-window pairs, said explicitly: `f.senders_to_cp_60m` vs `f.payers_60m`, `f.out_sum_30m_inc` vs `f.out_sum_30m`, `f.card_30m` vs `f.card_max_30m`. An include flag with no matching keyword → unknown. (No mismatch in the sample; all 3 `window_collision` and 5 `include_flag` lines passed. This is the issue's requested disambiguation.)

The prompt hash changes, so every cache entry made with the old prompt is ignored: production's `/home/rules_cache.jsonl` starts cold after the next deploy. The first ruleset of each night pays a fresh compile (p95 5.8 s, under the 8 s limit).

## Findings and risks

1. **Latency is close to the limit.** The p95 per rule is 5.8–6.5 s against the 8 s limit, and the 5-level rule (line 211) took 6.5 s. `COMPILE_DEADLINE_MS` = 6500 caps it, but a slow lane plus network to Azure leaves little margin. Rules in one ruleset compile in parallel, so N rules don't add up.
2. **Quota.** Run 1 + run 2 used about 48 uncached compiles. The `gemini38` lane is 429 on every key, so it only adds latency before the fallback lanes. Consider dropping it from `DEFAULT_LANES` (a compiler.rs change, so not done here; issue #4's owner is editing that file).
3. **A cheap deterministic guard for line 40's failure:** a fact that isn't a keyword but matches a keyword pattern with a known window (`f.failed_logins_25m`) is almost certainly a naming slip. The `compile_check.py` "not a keyword" check would catch it. It wasn't ported to Rust, because compiler.rs is owned by issue #4 right now.
4. **Not measured:** 193 of the 233 corpus lines (to spare quota), and whole-ruleset compiling (RULES_UPDATE) rather than one text at a time. The 5 regression lines are a small check; a full re-run of the 40-line sample with the tuned prompt would cost about 40 more compiles.
