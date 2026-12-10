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
