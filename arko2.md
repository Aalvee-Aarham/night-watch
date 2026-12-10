# Issue #6: Prod soak, restart test, submission + freeze package

Owner: Arko · Analysed 2026-12-10 19:09 BST, on `origin/main` @ `bf8302d`
Live: https://hackapi-0575530484.azurewebsites.net · RG `rg-hack` · App `hackapi-0575530484`
**Hard times:** Part A finished by **21:30** · form submitted by **21:45** · freeze at **22:00** · the deployment stays untouched until **14 Dec 22:00**.

---

## 0. TL;DR

The issue has two halves: prove prod survives the grader (Part A), and prepare what we submit and how we freeze (Part B). Most of the tooling exists, but reading the code turned up **3 real risks to fix or decide before 21:15**, plus 4 small tool gaps:

| # | Finding | Severity | Decide by |
|---|---|---|---|
| **R1** | After a restart, a duplicate `SESSION_START` **resets the night** (balances, rules) and corrupts its journal | High if Azure restarts during the 48 h | 21:15 (fix + redeploy) or accept |
| **R2** | The journal writes block the async runtime on `/home` (network storage), on a **1-vCPU** B1, so a slow write stalls every night | Measure in A2; fix only if p99 is bad | 21:15 |
| **R3** | The freeze doesn't actually stop a deploy, restart or config change; and **PS §4 forbids any commit after 22:00**, not just commits "to the deployed path" | High (zero score) | 21:55 |
| T1 | `scripts/smoke.sh` runs `tests/hurl/public_*.hurl`, which no longer exists, so smoke is broken | Low | 19:30 |
| T2 | `tests/adversary_nights.py` has the URL hard-coded (no `--url`) | Low (the issue asks for it) | 19:30 |
| T3 | `tools/nightsim.py` prints p50/p99 but no **max** (the issue asks for p50/p99/max) | Low | 19:30 |
| T4 | The restart test's fixed `--sid SOAK-1` hits the R1 path again on any re-run | Medium (fake failures) | use a unique sid |

---

## 1. What "done" means (from the issue)

- PR from branch **`issue-6-soak-submission`** containing `docs/video_script.md`, `docs/submission.md`, `docs/freeze.md` (+ the small tool fixes T1–T3).
- **Soak results posted as a comment** on #6: summary lines, latency p50/p99/max, restart timing, cold-start timing.
- **Any prod bug posted immediately** as a comment with a reproduction (R1 qualifies: §3.1 has the repro).

## 2. What exists today (verified by reading `origin/main`)

| Thing | State |
|---|---|
| `tools/nightsim.py` | `--url`, `--parallel N`, `--stagger-ms`, `--lint`. Fresh random session ids per run (safe on prod). A request > 2 s fails the night, except gap waits, SESSION_START and RULES_UPDATE (8 s). Summary: `x/y nights passed; p50 …, p99 …`. **No max** (T3). |
| `tools/replay.py` | `--url`, `--sid`, `--part a:b`: exactly what the restart test needs. Ooo blocks are sent 50 ms apart. |
| `tools/stress.py` | URL as the first argument: gap timeout, stale, duplicate, mismatch, 30-way rush, 8 parallel nights. |
| `tests/adversary_nights.py` | 85 `check()` call sites, which run **225 checks** (confirmed: `checks=225 failed=0` on prod); `URL` was hard-coded (T2, fixed). |
| Nights | Night 0 + `tests/nights/01..13` + `t01_ledger.json` = **15 nights**. |
| Journal | `routes.rs`: every stored reply is appended to `$NIGHTS_DIR/<sid>-<hash>.jsonl` (`/home/nights` on Azure). The first non-START event of an unknown session calls `restore()`, which rebuilds state by re-processing in seq order and reuses the stored replies verbatim. |
| Rules cache | `$RULES_CACHE` = `/home/rules_cache.jsonl`, loaded at boot (`cached_rules=N` in the boot log), so a restart needs no LLM calls. |
| `scripts/freeze.sh` | Needs `.deploy`; creates a **CanNotDelete** lock on the RG and writes `.frozen`. |
| `scripts/deploy-azure.sh` | Refuses if `.frozen` exists. **But `.frozen` and `.deploy` are gitignored**, so only the machine that ran freeze is guarded. |

## 3. Findings in detail

### 3.1 R1: a duplicate SESSION_START after a restart resets the night
**Where:** `api/src/routes.rs`, `session_start()`. It looks only in the in-memory `NIGHTS` map. After a restart the map is empty, so it treats the duplicate as a brand-new night: new `Night` (opening balances, rules recompiled), it **appends a second SESSION_START line to the existing journal**, and answers ACK. Every later event of that night is then computed from a reset state, and wrong balances fail Ledger, Rules and Taka checks for the rest of the night. Non-START events go through `restore()` correctly; only SESSION_START skips it.

**Why it matters:** PS §6 says any event may be delivered twice, including SESSION_START. A restart during the 48 h is rare but possible (Azure platform maintenance), and Always On doesn't prevent it.

**Reproduction (prod-safe, unique sid):**
```bash
SID=R1-$(date +%H%M%S)
py -3 tools/replay.py --url $URL --sid $SID --part 0:6 tests/nights/t01_ledger.json    # seq 1-5, PASS
az webapp restart -g rg-hack -n hackapi-0575530484                                       # only before 21:30
# wait for /health, then resend ONLY delivery 0 (SESSION_START) of the same sid:
py -3 tools/replay.py --url $URL --sid $SID --part 0:1 tests/nights/t01_ledger.json    # ACK, looks fine...
py -3 tools/replay.py --url $URL --sid $SID --part 6:17 tests/nights/t01_ledger.json   # expected: FAIL on balance_after
```
Run this right after the main restart test (§4.3), so it costs no extra restart. If it fails as predicted, post it on #6 (the issue requires this).

**Fix (≈5 lines):** at the top of `session_start()`, when the session isn't in the map, call `restore(&ev.session).await`. If that returns a night, answer the stored seq-1 reply exactly as the duplicate branch does today. Only create a fresh night when there's no journal. Test: the repro above must PASS, and `cargo test` plus the nightsim regression must stay green.

**Decision:** fix it only if it can be deployed **and re-soaked before 21:30**. Otherwise accept the risk and note it in `docs/freeze.md`.

### 3.2 R2: synchronous journal writes on a 1-vCPU box
`journal()` uses blocking `std::fs::OpenOptions…append` inside the async handler, **while holding the night's lock**. On App Service Linux, `/home` is network-mounted storage, where a write usually takes a few ms but can spike. B1 has **1 vCPU**, so tokio runs a single worker thread: one slow write pauses **every** night, not just one.
- **Measure first** (A2): look at p99/max with 10 parallel nights. If p99 < 300 ms and max < 2 s, do nothing.
- **If bad:** move the writes to one dedicated `std::thread` fed by a `std::sync::mpsc` channel (append in order, so the journal stays seq-ordered). About 20 lines; it's a code change, so the deadline in §3.1 applies.

### 3.3 R3: the freeze is weaker than the rules
- **PS §4:** "Submissions lock … **No redeploys or commits after this.**" The issue says "no commits to the deployed path", but **the statement forbids any commit**. The submitted repo must not change after 22:00. **No one pushes anything to the repo, on any branch, until 14 Dec 22:00.** Open PRs (#4/#5 work) must be merged before 21:50 or left unmerged.
- A **CanNotDelete** lock only blocks deletion. Deploys, restarts and app-setting changes still go through.
- `.frozen` is gitignored, so it only stops `deploy-azure.sh` on one laptop.
- **Fix:** in `freeze.sh`, also add a **ReadOnly** lock on the web app itself:
  ```bash
  az lock create -n freeze-ro --lock-type ReadOnly -g "$RG" --resource "$APP" --resource-type Microsoft.Web/sites -o none
  ```
  ARM locks act on the control plane only; the running app is unaffected. ReadOnly blocks ARM writes and POST actions, so `config appsettings set` and restart fail loudly instead of silently changing prod. Whether it also blocks a Kudu zip deploy is **not confirmed**, so the human rule stays the main guard.
- Run freeze at **21:55**, not 22:00: the lock is a resource change, and it should land before the deadline, not after.

### 3.4 Small tool gaps (T1–T4)
- **T1** `smoke.sh`: replace the hurl line with `py -3 tools/nightsim.py --url "${url%/}" problem_set/Night_Watch_Night_0.json` (python3 on Linux).
- **T2** `adversary_nights.py`: add `argparse` with `--url` (default `http://127.0.0.1:18080`) and build `URL = a.url.rstrip('/') + '/decide'`.
- **T3** `nightsim.py`: add `max {max(lat):.0f} ms` to the summary line. Slow requests are already listed per night and seq as failures.
- **T4**: always use `SID=SOAK-$(date +%H%M%S)`, never a fixed name.

## 4. Part A workflow: production soak (19:30 → 21:30)

`URL=https://hackapi-0575530484.azurewebsites.net` · on Linux use `python3`, on Windows `py -3`.

### 4.0 Pre-flight (5 min)
1. `curl -s $URL/health` → `{"status":"ok"}`.
2. `az account show` works. If MFA is needed: `az login --tenant 1b146ad9-e50c-4c6b-9f88-6c192be88836` in a visible terminal.
3. Note the deployed commit: everything after this tests *that* build. Run any redeploy (R1/R2 fixes) **before** A1, or redo A1–A2 after it.
4. **Post on #6: "Starting prod soak; a restart at ~HH:MM, don't deploy meanwhile."**

### 4.1 A1: full regression against prod
```bash
py -3 tools/nightsim.py --url $URL problem_set/Night_Watch_Night_0.json tests/nights/*.json
py -3 tools/stress.py $URL
py -3 tests/adversary_nights.py --url $URL        # after T2
```
Pass = `15/15 nights passed`, stress all OK, adversary prints no failed checks. Copy the summary lines verbatim.
If a night fails: check `matched_rules` first. A wrong rule is a compile problem (#2/#5); a wrong balance or status is an engine bug. Post the night, seq, field and expected vs got.

### 4.2 A2: parallel-night load (PS §12)
```bash
py -3 tools/nightsim.py --parallel 10 --url $URL problem_set/Night_Watch_Night_0.json tests/nights/*.json
```
- 15 nights, 10 at once. `12_concurrency_rush` contributes the ~30-request burst.
- Run it **twice**: the first run may include cold compile cache misses, and the second is the steady state.
- Report p50 / p99 / max (T3) with gap waits excluded.
- **Any non-gap request over 2 s is a bug**: nightsim marks it as a FAIL line with night and seq. Post those lines.
- R2 verdict: p99 < 300 ms and max < 2 s means no journal change.

### 4.3 A3: restart recovery (before 21:30 only, announced first)
```bash
SID=SOAK-$(date +%H%M%S)
py -3 tools/replay.py --url $URL --sid $SID --part 0:6 tests/nights/t01_ledger.json      # first half: PASS
T0=$(date +%s); az webapp restart -g rg-hack -n hackapi-0575530484
until curl -sf -m 5 $URL/health >/dev/null; do sleep 1; done; echo "health back after $(( $(date +%s)-T0 )) s"
py -3 tools/replay.py --url $URL --sid $SID --part 6:17 tests/nights/t01_ledger.json     # second half: must PASS
```
- Pass = the second half PASSes (state restored from `/home/nights`) and health is back in **< 90 s**.
- While waiting, check the boot log: `az webapp log tail -g rg-hack -n hackapi-0575530484`. It should show `cached_rules=N` (N > 0) and `restored night SOAK-…`.
- Then run the R1 repro (§3.1) with a **new** sid, using the same restart if you send the first half before restarting. Plan both sids up front so **one restart serves both tests**.

### 4.4 A4: cold-start check
The timing loop in A3 *is* the cold-start measurement: record the seconds to the first 200. Also record the first `/decide` latency after restart (the replay of part 6:17 shows it, and it includes `restore()`).

### 4.5 Post the results on #6 (template)
```
**Prod soak @ <commit>, <time> BST**
A1 nightsim: 15/15 passed · stress: <line> · adversary: <n> checks, <k> failed
A2 parallel 10 (run 2): p50 __ ms · p99 __ ms · max __ ms · non-gap >2 s: none / <night#seq>
A3 restart: health back in __ s · SOAK-xxxx second half PASS · log: cached_rules=__, restored night ✓
A4 cold start: first 200 after __ s · first /decide after restart __ ms
R1 repro: PASS / FAIL (<details>)
```

## 5. Part B workflow: submission package (start in parallel at 19:30)

Branch: `git switch -c issue-6-soak-submission origin/main`. Three docs + T1–T3 in one PR.

### 5.1 `docs/video_script.md` (3–4 min, tie-break only)
| Time | Section | Say / show |
|---|---|---|
| 0:00–0:20 | Problem in one sentence | "Night Watch is a real-time bank rule engine: it reads fraud rules spoken in English, applies them exactly to a messy stream of events, and keeps every balance right." |
| 0:20–0:55 | Architecture | README §2 diagram: validate → per-night ordering → ledger pipeline → engine; compiler → LLM lanes. One Rust binary on App Service B1. |
| 0:55–1:35 | Ordering | Held requests stay open until their turn; the 1500 ms gap timer gives up a missing seq; a late copy gets `STALE_SEQ`; duplicates get the byte-identical stored reply; invalid events never take a turn. |
| 1:35–2:05 | Ledger pipeline | PS §10.2 in order: money in → frozen → funds → rules → hold capacity → freeze → apply. Reserve/release/capture, INTERNAL credits. One lock per night, so a 30-way rush gives exactly the sequential result. |
| 2:05–2:45 | Rule compiler | Prompt with the full keyword table; two model families vote, tie-breakers settle a disagreement; deterministic checks (shape, enums, numbers and quoted strings must come from the text); `unknown.*` for undefined facts; cache + singleflight; never 422, with a background retry. |
| 2:45–3:05 | Restart journal | Every reply is appended to `/home/nights`; a restart rebuilds the night and replays stored replies verbatim; show the A3 timing. |
| 3:05–3:40 | Test evidence | Night 0 exact; 15 synthetic nights; 225 adversary checks, 0 failed (measured on prod); 48 hand-computed facts; fuzzer 540 mutations, 0 × 5xx; the 233-line compile corpus (#2); A1/A2 soak numbers. |
| 3:40–3:50 | Close | URL + what we'd do next. |
Recording: screen recording + voice, upload **unlisted** to YouTube/Drive, and test the link in a private window. Only numbers we actually measured go in.

### 5.2 `docs/submission.md`
- [ ] Base URL: `https://hackapi-0575530484.azurewebsites.net` (no trailing slash; check `/health` from a phone network).
- [ ] Repo: `https://github.com/Aalvee-Aarham/night-watch`.
- [ ] **Repository access:** the official rulebook (v1.0 §4.1) names **no** organizer account: "The repository must be made public, or shared with the organisers, after the deadline." So the owner (Aalvee-Aarham, the only admin) makes the repo **public right after 22:00**. History checked: no env files or keys. Also new from the rulebook: the form needs the **deployed commit hash**, and the README must list **AI tools used** (added as README §8).
- [ ] Video link (unlisted, plays logged out).
- [ ] Who submits: **one named person**, everyone else hands off; submitted **by 21:45**; screenshot of the confirmation posted on #6.
- [ ] Last commit before 21:50 = the one deployed (`git log -1` matches the commit noted in §4.0).

### 5.3 `docs/freeze.md`
- **21:50:** last merge, then **no pushes to any branch** (PS §4).
- **21:55:** the owner of `.deploy` runs `bash scripts/freeze.sh` (CanNotDelete RG lock + ReadOnly web-app lock, R3, + `.frozen`). Then `curl $URL/health` and one Night 0 nightsim run (read-only traffic, fine).
- **After 22:00 forbidden until 14 Dec 22:00:** `az webapp deploy|restart|stop|start|config …`, app-setting changes, scaling, deleting the RG, rotating or revoking the LLM keys used in app settings, deleting `/home/rules_cache.jsonl` or `/home/nights`, any `git push`.
- **Allowed (read-only):** `GET /health`, `az webapp log tail`, `az webapp show`, the Azure metrics page.
- **Watch rota for the 48 h:** UptimeRobot (free) on `/health` every 5 min, with alerts to all three: Aalvee-Aarham, isratarna, ArKooSaHaa. Name a primary per 12 h block in the doc.
- **If it goes down:** **do not restart.** Post on #6 with the time and status code, and look at `az webapp log tail`. Azure's own platform recovery (and our journal) handles restarts. Escalate only to the organizers if needed.
- **LLM quota note:** the rules cache means grader nights with already-seen texts need no LLM call; new texts use the free keys. Nothing can be changed if a quota runs out, so the risk is accepted.
- **Accepted risks:** list R1 (if not fixed) and R2 (if not changed) here with their soak numbers.

## 6. Timeline (today)

| Time | Who / what |
|---|---|
| 19:15–19:30 | T1–T3 fixes on the branch; decide R1 (fix?) |
| 19:30–20:30 | A0–A2 on prod; in parallel write `docs/*` |
| by 20:45 | if R1/R2 fixes: build, deploy, then redo A1–A2 |
| 20:45–21:15 | A3/A4 (+R1 repro) with **one** announced restart; post results on #6 |
| 21:15 | **last deploy cut-off**; anything later is not fixed |
| 21:30 | Part A done; repo shared with the organizer |
| 21:45 | form submitted (URL, repo, video) |
| 21:50 | last merge (PR `issue-6-soak-submission`) |
| 21:55 | `freeze.sh` (locks), final `/health` + Night 0 check |
| 22:00 → 14 Dec 22:00 | read-only watch; no pushes, no az writes |

## 7. Done-when checklist
- [ ] T1–T3 fixed; R1 fixed **or** written down as an accepted risk; R2 measured
- [ ] A1–A4 results posted on #6 (template in §4.5); every prod bug posted with a repro
- [ ] `docs/video_script.md`, `docs/submission.md`, `docs/freeze.md` in PR `issue-6-soak-submission`, merged by 21:50
- [ ] repo shared with the organizer, form submitted by 21:45, `freeze.sh` run at 21:55

Sources: Microsoft Learn, [Lock your Azure resources to protect your infrastructure](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/lock-resources): locks act on the control plane only; ReadOnly blocks updates and POST actions such as restart; App Service caveats.

---

## 8. Status (2026-12-10 19:40 BST, branch `issue-6-soak-submission`)

| Item | State | Evidence |
|---|---|---|
| **R1** dup SESSION_START after restart | **Fixed** (`session_start()` restores from the journal first) | Bug reproduced on `origin/main` (`seq 12 balance_after exp 78000 got 99000`); the fixed build gives `RESTART TEST PASS`. Posted on #6. |
| **R2** blocking journal I/O | **Fixed** (`off_runtime` = `block_in_place`; still journaled before the reply) | Prod A2 on the old build: max 5350/773/703/1767/956 ms over 5 runs (3 requests > 2 s in run 1). Re-measure after deploy. |
| **R3** freeze | **Fixed**: ReadOnly web-app lock in `freeze.sh`; date guard in `deploy-azure.sh` (after 22:00) and `restart_test.sh` (prod after 21:30) | `docs/freeze.md` |
| T1 smoke.sh | Fixed: /health + Night 0 nightsim | |
| T2 adversary `--url` | Fixed | prod: `checks=225 failed=0` |
| T3 nightsim max | Fixed | summary line now has `max` |
| T4 sid reuse | Fixed: `tools/restart_test.sh` makes unique `SOAK-*` / `R1-*` sids | |
| Extra: hand-compiled rules cache ignored | Fixed: `make_nights.py` stamps the prompt hash (`"p"`); the server loads 19 rules again | |
| Organizer handle | Resolved: none exists; make the repo public after 22:00 (rulebook §4.1) | `docs/submission.md` |
| 225 vs 85 | Resolved: 225 is right | prod run |
| A1/A2 baseline on prod | Done (old build) | #6 comment |
| **Deploy + A2 re-run + A3/A4 on prod** | **Waiting for the deployer** (needs `.deploy` + `az login`) | `tools/restart_test.sh <url> az webapp restart -g rg-hack -n hackapi-0575530484` |
| docs/video_script.md, submission.md, freeze.md, README §8 | Done | PR |

---

## 9. Handoff from Arko (ArKooSaHaa), 2026-12-10 19:37 BST

@Aalvee-Aarham: everything on my side of #6 is in this branch (PR #9). What's left needs your `.deploy` + `az`:
1. Merge PR #9 and run `bash scripts/deploy-azure.sh` **before 21:15**. Put the deployed commit hash in `docs/submission.md`.
2. Run the A2 loop (5×) and `tools/restart_test.sh` from the PR description; announce the restart on #6 first; post the output on #6.
3. 21:45 form · 21:55 `scripts/freeze.sh` · after 22:00 make the repo public · no pushes until 14 Dec 22:00.

— Arko
