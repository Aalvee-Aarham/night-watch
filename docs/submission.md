# Submission checklist (PS §13). The form closes at 22:00 BST, 10 Dec 2026

PS §13: "Before 10:00 PM, through the submission form: 1. The base URL of your deployed service. 2. Your GitHub repository, public or shared with the organizer GitHub account. 3. An explanation video of your solution. It is used only to break ties."

| # | Item | Value | Done |
|---|---|---|---|
| 1 | Base URL | `https://hackapi-0575530484.azurewebsites.net` (no trailing slash; the grader calls `/health` and `/decide`) | ☐ |
| 2 | Repo URL | `https://github.com/Aalvee-Aarham/night-watch` | ☐ |
| 3 | Share the private repo with the organizer | Settings → Collaborators → Add people → **TODO: the organizer's GitHub handle, from the Participant Guidelines** (it isn't in this repo). Then check that the invite shows as "Pending" or "Accepted". | ☐ |
| 4 | Video link | TODO: link (YouTube unlisted or Google Drive "anyone with the link"). Script: [video_script.md](video_script.md). Open the link in a private window before submitting. | ☐ |
| 5 | Who submits the form | TODO (name). **Submit by 21:45 BST**: 15 minutes of margin before the 22:00 lock. | ☐ |
| 6 | Final `/health` check just before submitting | `curl -s https://hackapi-0575530484.azurewebsites.net/health` → `{"status":"ok"}` | ☐ |
| 7 | Freeze at 22:00 | [freeze.md](freeze.md) | ☐ |

## Order of the last hour (BST)
The soak in issue #6 only certifies the binary that was live from 19:18 to 19:40. Any later deploy makes it stale.
1. **Last deploy by 21:00.** Nothing after that. Merging PR #7 (docs/tests/tools only, no `api/`) needs **no** redeploy.
2. **Prod restart test before 21:30**: the commands are in `summary.md`. Announce it in issue #6 first.
3. **Rerun the soak against the final binary** (about 5 minutes):
   `py -3 tools/nightsim.py --parallel 10 --url <URL> problem_set/Night_Watch_Night_0.json tests/nights/*.json`, `py -3 tests/adversary_nights.py --url <URL>`, `py -3 tools/stress.py <URL>`.
4. **Submit the form by 21:45.**
5. **Freeze at 22:00**: [freeze.md](freeze.md).

## Before 21:45
- `main` holds the final code, and every open PR that should be graded is merged. **No commits after 22:00.**
- The live deployment runs the code on `main`. The last deploy was by the owner; redeploying is not needed unless the code changed.
- The soak passed on prod. See issue #6 and [../summary.md](../summary.md).
