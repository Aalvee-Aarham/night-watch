#!/usr/bin/env bash
# Cross-compile the API for Linux x86_64 (glibc 2.17+, runs on any App Service / Container Apps / VM image).
# Output: dist/api  (+ dist/api.zip for App Service zip deploy)
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
cargo zigbuild --release --target x86_64-unknown-linux-gnu.2.17 --manifest-path api/Cargo.toml --quiet
mkdir -p dist
cp api/target/x86_64-unknown-linux-gnu/release/api dist/api
[ -f llm_cache.jsonl ] && cp llm_cache.jsonl dist/ # pre-warmed LLM answers ship with the binary
py -3 - <<'EOF'
import zipfile, os
with zipfile.ZipFile("dist/api.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("api", "llm_cache.jsonl"):
        p = os.path.join("dist", f)
        if os.path.exists(p):
            i = zipfile.ZipInfo(f); i.external_attr = 0o755 << 16; i.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(i, open(p, "rb").read())
EOF
ls -la dist/api dist/api.zip | awk '{print $5, $9}'
