#!/usr/bin/env bash
# usage: smoke.sh <base-url>   Run the real suites against a deployed URL.
# Suites: night replay (tools/replay.py), ordering/races (tools/stress.py), health.
# Each run uses a fresh random session id, so prod state from earlier runs does not collide.
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
url=${1:?usage: smoke.sh <base-url>}
url=${url%/}
# Windows uses the `py` launcher; Linux/macOS use python3.
PY=$(command -v py >/dev/null && echo "py -3" || echo python3)

echo "--- health"
curl -sf "$url/health" || { echo "health check FAILED for $url"; exit 1; }
echo

echo "--- night replay"
$PY tools/replay.py --url "$url" problem_set/Night_Watch_Night_0.json tests/nights/*.json

echo "--- ordering / races"
$PY tools/stress.py "$url"
