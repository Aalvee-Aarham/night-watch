# Submission checklist: Mission 01 (deadline 10 Dec 2026, 22:00 BST)

Sources: Problem Statement §13, and the official rulebook v1.0 §3.1 "What to Submit" and §4.1 (from the event page, csefest.ruet.ac.bd/events/hackathon).

## What the form needs
| Item | Value | Status |
|---|---|---|
| Hosted link (public HTTPS base URL, `GET /health` → 200) | `https://hackapi-0575530484.azurewebsites.net` | ☐ checked from a phone network, no trailing slash |
| GitHub repository link | `https://github.com/Aalvee-Aarham/night-watch` | ☐ |
| **Commit hash of the deployed version** (rulebook §3.1) | `________` (the commit `deploy-azure.sh` built; `git rev-parse HEAD` on the deployer's machine at the last deploy) | ☐ |
| README with setup, tech stack and **AI tools used** (rulebook §3.1, §4.1) | README §5 (setup), header + §2 (stack), §8 (AI tools and credits) | ☐ |
| Explanation video (PS §13; tie-breaks only) | `________` (unlisted; plays logged out) | ☐ |

## Repository access
- The rulebook does **not** name an organizer GitHub account. §4.1 says: "The repository must be made **public, or shared with the organisers, after the deadline** for evaluation."
- **Plan:** the owner (**Aalvee-Aarham**, the only admin) makes the repo **public right after 22:00** (Settings → General → Danger Zone → Change visibility). This is a visibility setting, not a commit or deploy, and it's what §4.1 asks for after the deadline.
  - ⚠️ Before going public: check that no secret is in the git history. `env`, `.env` and `.deploy` are gitignored; confirm with `git log --all --oneline -- env .env .deploy` (must print nothing). LLM keys live only in Azure app settings.
  - If the form or an announcement names a GitHub handle, add it as a collaborator instead (Settings → Collaborators), also by the owner.
  - Questions: support.hackathon27@gmail.com (Hackathon Coordinator, from the event page).

## Who and when
| When (BST) | What | Who |
|---|---|---|
| by 21:15 | last deploy (R1/R2 fixes); record the deployed commit hash above | deployer (has `.deploy` + `az`) |
| by 21:30 | prod soak + restart test done, results on #6 | deployer + Arko |
| by 21:40 | video uploaded, link pasted above | video owner |
| **by 21:45** | **form submitted** (one person only); screenshot of the confirmation posted on #6 | submitter: `________` |
| 21:50 | last merge; after this, **no pushes to any branch** | everyone |
| 21:55 | `bash scripts/freeze.sh` (see `docs/freeze.md`) | deployer |
| 22:00+ | repo public (or shared); read-only watch starts | owner / rota |

## Final pre-submit check (5 minutes)
```bash
curl -s https://hackapi-0575530484.azurewebsites.net/health          # {"status":"ok"}
bash scripts/smoke.sh https://hackapi-0575530484.azurewebsites.net  # /health + Night 0 PASS
git log -1 --format=%H                                              # = the deployed commit in the form
```
