#!/usr/bin/env bash
# usage: smoke.sh <base-url>   Health check + the official Night 0 replay against a deployed URL. Read-only traffic.
set -euo pipefail
cd "$(dirname "$0")/.."
url=${1:?usage: smoke.sh <base-url>}; url=${url%/}
PY=$(command -v python3 || echo "py -3")
curl -sf -m 10 "$url/health" | grep -q '"status":"ok"' || { echo "FAIL /health"; exit 1; }
echo "OK   /health"
$PY tools/nightsim.py --url "$url" problem_set/Night_Watch_Night_0.json
