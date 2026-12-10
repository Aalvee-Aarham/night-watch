#!/usr/bin/env bash
# Run once, at 21:55 BST on 10 Dec (before the 22:00 deadline). Changing the deployment afterwards scores ZERO.
#  - CanNotDelete lock on the resource group: nothing in it can be deleted.
#  - ReadOnly lock on the web app: ARM writes and POST actions (deploy settings, restart, config, scale) now fail
#    instead of silently changing prod. Locks are control-plane only: the running app is not affected.
#    Side effect: `az webapp log tail` may stop working (it lists publishing credentials, a POST). Watch /health instead.
#  - .frozen: deploy-azure.sh, restart_test.sh and the Claude hook refuse to run on this machine.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
source .deploy
az lock create -n freeze --lock-type CanNotDelete -g "$RG" -o none
az lock create -n freeze-ro --lock-type ReadOnly -g "$RG" --resource "$APP" --resource-type Microsoft.Web/sites -o none
az lock list -g "$RG" --query "[].{name:name, level:level}" -o table
echo "until 2026-12-14 22:00 finalists announcement; frozen at $(date -Is)" > .frozen
curl -sf -m 10 "https://$APP.azurewebsites.net/health" && echo "  <- still serving"
echo "Frozen. No deploy, restart, config change or git push until 14 Dec 22:00 BST. Watch /health only (docs/freeze.md)."
