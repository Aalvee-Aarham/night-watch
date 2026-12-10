# Issue #6: findings from the prod soak and freeze prep

(Issue #1's open questions, which were in this file before, are in git history (`git show 0ac631b:issues.md`) and on issue #1. The A1 rule-combining question is tracked in `RULES.md` / README §7.)

## Prod behaviour

**F1. 2–3 s outliers are our network, not prod.** No action needed.
- Two `/decide` calls in nightsim took 2578 ms and 2674 ms, on different deliveries of N05 (cheap 400 validation answers).
- A phase probe (150 fresh connections) puts every outlier in **TCP connect, about 2.3 s**: a lost SYN, retried by Windows.
- The server phase never went above 486 ms, including the round trip. With 10 nights in parallel, max was 959 ms.
- If the grader's network is clean, prod is well inside PS §12's 8 s limit.

**F2. One window of errors on prod, about 19:15–19:17 BST (13:15–13:17 UTC).** Unexplained, and the owner should check it.
- `stress.py` got an HTTP error with a **non-JSON body** on a `SESSION_START`. A non-JSON body is an Azure front-end or proxy page, not our app, which always answers JSON.
- `adversary_nights.py` got **no response at all** on 4 consecutive requests (`status None`).
- From about 19:18 on, everything passed: stress 11/11, adversary 225/225, nightsim 15/15 twice.
- If it happens during the evaluation, PS §5.1 says every check on those events fails.
- Three possible causes; the owner should rule them out, in this order, before the freeze:
  1. **A teammate's deploy or restart** (main was updated at 19:00). Check the Activity log and Deployment Center history around 13:15 UTC, or run `az webapp log deployment list -g rg-hack -n hackapi-0575530484`.
  2. **Our process died**: OOM, an abort, or a crash the panic handler doesn't catch. This is the dangerous one, because grader load could trigger it again. Check: Log stream or `az webapp log download -g rg-hack -n hackapi-0575530484`. Look for a container exit/start or a `listening on :8080` line around 13:15 UTC.
  3. **An App Service platform recycle.** That can happen again during the 48 hours; the journal is our only protection.
- All of these checks are read-only.

**F3. The prod restart test is not done; only the local one is.**
- Locally, kill and restart recovery passes, and `/health` is back in 119 ms. A control run with an empty journal fails, so the test does discriminate.
- The prod run needs `az` with the owner's MFA, before 21:30 BST. Commands are in `summary.md`. Announce it in issue #6 first.

## Freeze risks

**F4. `freeze.sh` only works where `.deploy` exists.**
- It runs `source .deploy` under `set -u`; `.deploy` is gitignored and missing on this machine.
- The fix, already in `docs/freeze.md`: `printf 'RG=rg-hack\nAPP=hackapi-0575530484\n' > .deploy` before freezing.

**F5. `deploy-azure.sh` without `.deploy` creates a new app.**
- Line 12: `APP=${APP:-hackapi-<random>}`.
- A teammate running it on a fresh clone won't touch prod; it creates and bills a second app. That's harmless to the score, but confusing.

**F6. The freeze is not enforced.**
- The `CanNotDelete` lock doesn't block deploy, restart or config changes.
- `.frozen` is local to the machine that ran `freeze.sh`.
- Only discipline protects the deployment. `docs/freeze.md` lists the no-touch commands.

**F7. The service still depends on live LLM keys during the evaluation.**
- Hidden nights bring new rule texts, which are compiled live (Groq/Gemini free keys in app settings).
- If keys are revoked, quota runs out, or a provider is down, rules are skipped and retried in the background, so those events lose rule marks.
- Don't rotate or revoke keys until 14 Dec. The Azure OpenAI backstop lane is wired in but not created (README §7). Adding it after 22:00 would be an app-settings change, which isn't allowed.

**F8. Uptime dates.**
- PS §12 enforces uptime until **12 Dec 22:00**; CLAUDE.md, HANDOFF and freeze.sh say 14 Dec 22:00 (finalist announcement).
- No conflict: keep it up and untouched until 14 Dec. The Azure for Students credit must last at least that long (B1 is about $0.45/day).

## Issue text

**F9. The "15 synthetic nights" count in the issue is off by one.**
- The repo has 14 synthetic nights (`tests/nights/01..13` + `t01_ledger`), plus Night 0.
- The video script says "14 synthetic nights, 15 nights in total".

**F10. The issue's 2 s latency bar is ours, not the grader's.**
- PS §12 enforces 8 s per `/decide`. The 2 s bar (issue #1 Part C) is a useful early warning.
- Failing it from a home connection (F1) is not a prod bug.

**F11. README §3 describes an older compiler.**
- It says 2 lanes plus tie-breakers. The code (`9954c8e`) has 8 lanes asked in parallel pairs, and a template cache that retargets numbers and quoted values without an LLM call.
- `docs/video_script.md` follows the code. README §3 should be updated before 22:00, if anyone has time; it's a docs-only change.
