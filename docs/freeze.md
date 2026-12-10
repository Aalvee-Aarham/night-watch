# Freeze plan (22:00 BST, 10 Dec 2026)

PS §4: "10 Dec, 10:00 PM Submissions lock … No redeploys or commits after this."
PS §12: uptime is enforced until **12 Dec, 10:00 PM** (the 48-hour evaluation). Finalists are announced on **14 Dec, 10:00 PM**. Keep everything untouched until then.

**Live URL:** https://hackapi-0575530484.azurewebsites.net
**Azure:** resource group `rg-hack`, app `hackapi-0575530484`, App Service B1 Linux, Always On, Indonesia Central.

## At 22:00: the owner runs the freeze

Only the machine that ran `deploy-azure.sh` has the gitignored `.deploy` file that `freeze.sh` reads. On any other machine, create `.deploy` first:

```bash
printf 'RG=rg-hack\nAPP=hackapi-0575530484\n' > .deploy   # only if .deploy is missing
curl -s https://hackapi-0575530484.azurewebsites.net/health  # must print {"status":"ok"} BEFORE freezing
bash scripts/freeze.sh                                      # CanNotDelete lock on rg-hack + writes .frozen
```

Then post in the team chat: "Frozen at HH:MM. Hands off until 14 Dec 22:00."

## What the freeze does and does not do

| It does | It does NOT |
|---|---|
| Puts a `CanNotDelete` lock on `rg-hack`, so nobody can delete the app or the plan | Block `az webapp restart`, `az webapp deploy` or `az webapp config` (a CanNotDelete lock still allows writes) |
| Writes `.frozen`, so `deploy-azure.sh` refuses to run **on that machine** | Stop `deploy-azure.sh` on a teammate's machine (`.frozen` is gitignored and local) |

So the freeze is **discipline, not enforcement**. Every teammate must follow the rules below.

## Rules after 22:00 (until 14 Dec, 10:00 PM)

**Never do any of these:**
- `az webapp deploy`, `az webapp restart`, `az webapp stop/start`, `az webapp config ...` or `appsettings set`, or `bash scripts/deploy-azure.sh`;
- portal clicks on the app ("Restart", "Configuration", "Scale up", "Deployment Center");
- **any commit or push, on any branch.** PS §4 says "No redeploys or commits after this". The repo has no `.github/workflows`, and deploys are zip pushes. The App Service Deployment Center wasn't checked: the owner runs the read-only check `az webapp deployment source show -g rg-hack -n hackapi-0575530484`, which must show no `repoUrl`;
- rotating or revoking the Groq/Gemini keys stored in app settings: the service compiles new rule texts live during the evaluation;
- deleting `rg-hack` or anything inside it, or letting the Azure for Students credit run out (check the balance before 22:00).

**Allowed:** read-only checks (`curl /health`, the Azure portal's Overview/Metrics pages, `az webapp show`, `az webapp log tail`).

## Who watches `/health` during the 48 hours

Watching is **read-only**: never restart, even if `/health` fails. A restart is a change to the deployment. App Service's own platform restarts the process automatically, and the journal in `/home/nights` restores open nights.

| Slot (BST) | Watcher | How |
|---|---|---|
| 10 Dec 22:00 → 11 Dec 10:00 | TODO (name) | UptimeRobot (free, 5-minute HTTP check on `/health`), alerts by e-mail/app |
| 11 Dec 10:00 → 11 Dec 22:00 | TODO (name) | same monitor, plus a manual `curl` every couple of hours |
| 11 Dec 22:00 → 12 Dec 22:00 | TODO (name) | same |
| 12 Dec 22:00 → 14 Dec 22:00 | anyone | the monitor stays on; no changes |

If `/health` is down for more than 10 minutes: post in the team chat with the time and the `curl -v` output, and check the Azure status page and the app's Overview page. **Do not restart.** Record it for the post-mortem.
