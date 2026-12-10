#!/usr/bin/env bash
# usage: smoke.sh <base-url>   Run the public suite against a deployed URL.
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
url=${1:?usage: smoke.sh <base-url>}
hurl --test --jobs 1 --variable host="${url%/}" tests/hurl/public_*.hurl
