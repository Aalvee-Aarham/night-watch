#!/usr/bin/env bash
# PreToolUse guard: once .frozen exists, block anything that could change the graded deployment.
[ -f "$CLAUDE_PROJECT_DIR/.frozen" ] || exit 0
cmd=$(cat)
if printf '%s' "$cmd" | grep -Eq 'az (webapp|appservice|group|resource)|deploy-azure|build-linux|git push|az lock delete'; then
  echo "BLOCKED: .frozen exists - the deployment is frozen until finalists are announced. No deploy/restart/config/push." >&2
  exit 2
fi
exit 0
