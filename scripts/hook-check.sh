#!/usr/bin/env bash
# PostToolUse hook: after an edit to a .rs file run `cargo check`; exit 2 feeds the errors back to Claude.
grep -q '\.rs"' || exit 0
source "$(dirname "$0")/env.sh"
command -v cargo >/dev/null || exit 0
cd "$(dirname "$0")/../api" 2>/dev/null || exit 0
out=$(cargo check --quiet --message-format short 2>&1) && exit 0
printf '%s\n' "$out" | head -25 >&2
exit 2
