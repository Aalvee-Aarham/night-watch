#!/usr/bin/env bash
# Run once at the submission deadline. Changing the deployment afterwards scores ZERO.
# Locks the resource group against deletion and makes deploy-azure.sh refuse to run.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
source .deploy
az lock create -n freeze --lock-type CanNotDelete -g "$RG" -o none
echo "until 2026-12-14 22:00 finalists announcement; frozen at $(date -Is)" > .frozen
echo "Frozen. Watch https://$APP.azurewebsites.net/health with a free uptime pinger (e.g. UptimeRobot, 5 min)."
