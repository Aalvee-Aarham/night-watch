#!/usr/bin/env bash
# fmt + clippy + unit tests + release build, start the server, run every real suite, stop the server.
#
# Suites (this repo has no Hurl files):
#   tools/replay.py       - night replay, diffs the 5 graded fields against the official night
#   tools/stress.py       - ordering, idempotency, races, night isolation
#   tools/compile_probe.py- rule texts -> compiled trees
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
PORT=${PORT:-18080}
M=api/Cargo.toml
URL="http://127.0.0.1:$PORT"
# Windows uses the `py` launcher; Linux/macOS use python3.
PY=$(command -v py >/dev/null && echo "py -3" || echo python3)

cargo fmt --manifest-path $M
cargo clippy --manifest-path $M --quiet
cargo test --manifest-path $M --quiet
cargo build --release --manifest-path $M --quiet

PORT=$PORT LLM_MODE=${LLM_MODE:-replay} api/target/release/api & PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
for _ in $(seq 50); do curl -sf "$URL/health" >/dev/null && break; sleep 0.2; done
curl -sf "$URL/health" >/dev/null || { echo "server did not come up on $URL"; exit 1; }

echo "--- night replay"
$PY tools/replay.py --url "$URL" problem_set/Night_Watch_Night_0.json tests/nights/*.json

echo "--- ordering / races"
$PY tools/stress.py "$URL"

echo "--- rule compiler"
$PY tools/compile_probe.py "$URL" >/dev/null

echo "OK"
