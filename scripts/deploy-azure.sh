#!/usr/bin/env bash
# Build + deploy to Azure App Service (Linux, B1, Always On) by zip-deploying the prebuilt binary.
# No Docker, no registry (ACR Tasks are blocked on Azure for Students).
# First run creates resources and saves names to .deploy; later runs only redeploy.
# usage: deploy-azure.sh            env overrides: LOCATION, SKU (default B1), APP
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
[ -f .frozen ] && { echo "FROZEN: deployment locked until results ($(cat .frozen)). Refusing to deploy."; exit 1; }
# .frozen is gitignored (one machine only); this committed check stops every machine after the deadline (PS §4).
[ "$(date +%s)" -ge "$(date -d '2026-12-10T22:00:00+06:00' +%s)" ] && { echo "PAST DEADLINE (10 Dec 22:00 BST): deploying now scores zero. Refusing."; exit 1; }
[ -f .deploy ] && source .deploy
RG=${RG:-rg-hack}; PLAN=${PLAN:-plan-hack}; SKU=${SKU:-B1}
APP=${APP:-hackapi-$(date +%s | tail -c 6)$RANDOM}

bash scripts/build-linux.sh

if [ -z "${LOCATION:-}" ]; then
  # Student subscriptions only allow ~5 regions; read them from policy, prefer close ones.
  allowed=$(az policy assignment list --query "[?parameters.listOfAllowedLocations.value!=null].parameters.listOfAllowedLocations.value[]" -o tsv 2>/dev/null | tr -d '\r')
  # This subscription (checked 2026-12-10): uaenorth eastasia japaneast malaysiawest indonesiacentral
  for r in indonesiacentral malaysiawest eastasia japaneast uaenorth centralindia southeastasia westeurope eastus; do
    [ -z "$allowed" ] || grep -qx "$r" <<<"$allowed" || continue
    az group show -n $RG -o none 2>/dev/null || az group create -n $RG -l $r -o none 2>/dev/null || continue
    az appservice plan create -g $RG -n $PLAN --is-linux --sku $SKU -l $r -o none 2>/dev/null && { LOCATION=$r; break; }
    echo "plan failed in $r (quota/policy), trying next"
  done
  [ -n "${LOCATION:-}" ] || { echo "No region accepted an App Service plan. Fallback: Container Apps (see .claude/skills/azure-deploy)"; exit 1; }
  RT=$(az webapp list-runtimes --os-type linux -o tsv 2>/dev/null | tr -d '\r' | grep -E '^NODE:[0-9]+-lts$' | sort -V | tail -1 || true)
  az webapp create -g $RG -p $PLAN -n $APP --runtime "${RT:-NODE:24-lts}" -o none
  az webapp config appsettings set -g $RG -n $APP -o none --settings \
    WEBSITES_PORT=8080 PORT=8080 SCM_DO_BUILD_DURING_DEPLOYMENT=false RULES_CACHE=/home/rules_cache.jsonl NIGHTS_DIR=/home/nights
  # LLM keys from the local env file (never printed, never committed)
  val() { grep "^$1=" env | head -1 | cut -d= -f2- | tr -d '"\r'; }
  az webapp config appsettings set -g $RG -n $APP -o none --settings \
    "GROQ_API_KEYS=$(val GROQ_API_KEYS)" "GEMINI_API_KEYS=$(val GEMINI_API_KEYS)"
  az webapp config set -g $RG -n $APP -o none --always-on true --http20-enabled true --ftps-state Disabled \
    --startup-file "chmod +x /home/site/wwwroot/api && cd /home/site/wwwroot && ./api"
  printf 'RG=%s\nPLAN=%s\nAPP=%s\nLOCATION=%s\n' $RG $PLAN $APP $LOCATION > .deploy
  echo "created $APP in $LOCATION (saved to .deploy)"
fi

# Azure OpenAI primary lane (resource name in .aoai; key fetched, never printed)
if [ -f .aoai ]; then
  read -r AON _ < .aoai
  az webapp config appsettings set -g $RG -n $APP -o none --settings \
    "AZURE_OPENAI_ENDPOINT=https://$AON.openai.azure.com" AZURE_OPENAI_DEPLOYMENT=mini \
    "AZURE_OPENAI_KEY=$(az cognitiveservices account keys list -n $AON -g rg-hack --query key1 -o tsv)"
fi
az webapp deploy -g $RG -n $APP --src-path dist/api.zip --type zip --restart true -o none
URL="https://$APP.azurewebsites.net"
for _ in $(seq 60); do curl -sf "$URL/health" >/dev/null && break; sleep 3; done
curl -sf "$URL/health" >/dev/null && echo "LIVE: $URL" || { echo "health check failed: az webapp log tail -g $RG -n $APP"; exit 1; }
