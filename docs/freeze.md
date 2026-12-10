# Freeze plan: 10 Dec 21:55 BST → 14 Dec 22:00 BST

"The API must stay online and unchanged until the finalists are announced (14 December 2026, 10:00 PM) … changing the deployment after the deadline sets the score to zero." (rulebook §3.1). "No redeploys or commits after this." (PS §4). There are no reruns.

## 1. Freeze (deployer, 21:55, after the form is submitted)
```bash
bash scripts/freeze.sh
```
It does, in order:
1. A **CanNotDelete** lock on resource group `rg-hack`.
2. A **ReadOnly** lock on web app `hackapi-0575530484`, so `az webapp deploy/restart/config/scale` now fail instead of silently changing prod. ARM locks act on the control plane only; the running app is not affected.
3. Writes `.frozen`: `deploy-azure.sh`, `tools/restart_test.sh` and the Claude freeze hook refuse to run on that machine.
4. Prints the locks and checks `/health`.

**Every other machine:** `deploy-azure.sh` refuses to run after 22:00 by date (committed guard), and `restart_test.sh` refuses prod after 21:30.

## 2. Forbidden until 14 Dec 22:00 BST (each one can score zero)
- `az webapp deploy | restart | stop | start | config … | scale`, app-setting changes, `az lock delete`, deleting anything in `rg-hack`
- `git push` to **any** branch, merges, force-pushes, new tags (PS §4: no commits after the deadline)
- rotating, revoking or regenerating the Groq/Gemini keys the app uses (the app would lose its compiler)
- deleting `/home/rules_cache.jsonl` or `/home/nights` (via Kudu/SSH)
- stopping the subscription, changing the plan or tier, letting Azure credit run out (B1 costs ≈ $0.45/day; check the credit balance **now**)

## 3. Allowed (read-only)
- `GET /health`, and occasional `POST /decide` with a **fresh** session id (e.g. `bash scripts/smoke.sh <url>`), at most once an hour; never reuse a grader-looking session id
- Azure portal → the app → Metrics (requests, response time, HTTP 5xx), read only
- `az webapp show -g rg-hack -n hackapi-0575530484 --query state`
- `az webapp log tail` **may not work** with the ReadOnly lock (it lists publishing credentials, a POST). That's accepted.

## 4. Watch rota (read-only, never restart)
UptimeRobot (free): an HTTP monitor on `https://hackapi-0575530484.azurewebsites.net/health`, every 5 min, alerts by email to all three members.

| Block (BST) | Primary | Backup |
|---|---|---|
| 10 Dec 22:00 – 11 Dec 10:00 | Aalvee-Aarham | ArKooSaHaa |
| 11 Dec 10:00 – 22:00 | ArKooSaHaa | isratarna |
| 11 Dec 22:00 – 12 Dec 10:00 | isratarna | Aalvee-Aarham |
| 12 Dec 10:00 – 22:00 (evaluation window ends 22:00) | Aalvee-Aarham | ArKooSaHaa |
| 12 Dec 22:00 – 14 Dec 22:00 (until finalists) | everyone, via alerts | |

## 5. If an alert fires
1. **Do not restart, redeploy or change anything.** Azure restarts crashed apps on its own (Always On), and our journal restores nights after a restart.
2. Check `/health` from a second network (phone), then Azure Status (status.azure.com) for the region.
3. Post on issue #6: time (BST), status code / error, duration, Metrics screenshot.
4. If down > 30 min during the evaluation window: email the organizers (support.hackathon27@gmail.com) with the facts. Changing things yourself is still forbidden.

## 6. Accepted risks (fill in from the soak, issue #6)
- **R1** (duplicate SESSION_START after a restart reset the night): fixed in PR `issue-6-soak-submission` if deployed by 21:15; otherwise accepted.
- **R2** (blocking journal I/O on network storage, 1 worker): `block_in_place` in the same PR; prod max latency under `--parallel 10` after deploy: `____` ms.
- **LLM quota**: new rule texts during the 48 h use the free Groq/Gemini keys; already-seen texts come from `/home/rules_cache.jsonl`. Nothing can be changed if a quota runs out.
- **Azure platform maintenance**: possible restart; held requests at that moment are lost, nights resume from the journal.
