#!/usr/bin/env bash
# fmt + clippy + release build, start the server on :18080, run every Hurl test, stop the server.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
PORT=${PORT:-18080}
M=api/Cargo.toml
cargo fmt --manifest-path $M
cargo clippy --manifest-path $M --quiet
cargo test --manifest-path $M --quiet
cargo build --release --manifest-path $M --quiet
PORT=$PORT LLM_MODE=${LLM_MODE:-replay} api/target/release/api & PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
for _ in $(seq 50); do curl -sf "localhost:$PORT/health" >/dev/null && break; sleep 0.2; done
hurl --test --jobs 1 --variable host=http://localhost:$PORT tests/hurl/*.hurl
