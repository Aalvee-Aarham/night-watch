---
name: azure-deploy
description: Deploy or redeploy the API to Azure (App Service B1 via zip deploy of a cross-compiled binary) and verify it live; also freezing at the deadline and fallbacks when Azure for Students blocks something.
---

# /azure-deploy

**Normal path** (about 2 min): `bash scripts/deploy-azure.sh`. It cross-compiles (cargo-zigbuild), zips, creates resources on the first run (saved in `.deploy`), deploys and polls `/health`. Then: `bash scripts/smoke.sh https://<app>.azurewebsites.net`.

If `az` says AADSTS50076 / MFA / interaction required → the user must run `az login` themselves. Stop and tell them.

## Facts (researched Dec 2026)
- `az acr build` and `az containerapp up --source` with a Dockerfile are **blocked** on Azure for Students (`TasksOperationsNotAllowed`). Don't try them.
- Allowed regions are a per-subscription policy (about 5 regions; `RequestDisallowedByAzure`). The script reads the policy and tries the regions in order.
- B1 Linux with Always On costs about $0.45/day (1 core, 1.75 GB). F1 sleeps when idle: never use it for grading.
- In-memory state means **exactly one instance**. Never scale out, because a second instance has a different memory.

## Fallbacks, in order
1. Basic-VM quota is 0 in every region → `SKU=S1 bash scripts/deploy-azure.sh` (same path, about $0.10/h), or delete `.deploy` and set `LOCATION=<other allowed region>`.
2. App Service impossible → Container Apps with an image. Build the image with local Docker (`docker build -t ghcr.io/<gh-user>/api:v1 api && docker push ...`, after `gh auth token | docker login ghcr.io -u <gh-user> --password-stdin`), then:
   `az containerapp up -n api -g rg-hack -l <region> --image ghcr.io/<gh-user>/api:v1 --ingress external --target-port 8080`
   and `az containerapp update -n api -g rg-hack --min-replicas 1 --max-replicas 1`. A private package needs `--registry-server ghcr.io --registry-username <u> --registry-password <PAT with read:packages>`.
3. LLM keys go in app settings, never in code: `az webapp config appsettings set -g rg-hack -n <app> --settings LLM_PROVIDERS="..." GROQ_API_KEY=... GEMINI_API_KEY=...`.

## Freeze (at the submission deadline)
`bash scripts/freeze.sh` → CanNotDelete lock plus a `.frozen` marker. deploy-azure.sh refuses to run after that. **Never redeploy, restart, or change app settings after the deadline**: changing the deployment scores zero. Ask the user to add a free uptime monitor on `/health`.

## This service specifically
- **Stateful and single-instance.** One B1 instance holds every night in memory. Never scale out — a second instance would have a different view of the night and break the ordering guarantees (R10, R21). Keep `--min-replicas 1 --max-replicas 1` on the Container Apps fallback too.
- **`/home` is persistent storage.** The night journal (`/home/nights/<session>.jsonl`) and the compiled-rule cache (`/home/rules_cache.jsonl`) live there, so a process restart mid-night rebuilds the state and replays the stored replies verbatim. Do not point these at a temp dir — restart recovery is graded.
- **`llm_cache.jsonl` ships inside the zip** (`scripts/build-linux.sh` copies it into `dist/`). Without it a cold start has to call the LLM, and the free quotas are small — the first grader event could time out. Keep the file committed and up to date; re-record only when the prompt changes.
- **Prod runs `LLM_MODE=live`** with the cache preloaded. If every provider fails, the deterministic fallback in `api/src/fallback.rs` must still answer — never a 5xx.
- **The grader streams continuously.** A cold `/health` after `az webapp restart` must answer fast (Always On, and never F1). Verify with `az webapp restart` **before** the deadline only.
- **Environment** (`env` file, gitignored): `GROQ_API_KEYS` and `GEMINI_API_KEYS` are comma-separated key pools; `LLM_LANES` overrides `DEFAULT_LANES` in `api/src/llm.rs`. Never `bash -x` the deploy script — it prints the keys.
