#!/usr/bin/env bash
# Restart-recovery test (issue #6 A3/A4): two nights are started, the service is restarted, then both continue.
#   night SOAK-*: plain continuation after the restart            -> must PASS (journal restore)
#   night R1-*:   a duplicate SESSION_START arrives first after it  -> must PASS (no reset of the night)
# Also prints seconds until /health answers 200 again (the grader allows 90 s before a night; mid-night is downtime).
#
# usage: tools/restart_test.sh <base-url> <restart command ...>
#   prod: tools/restart_test.sh https://hackapi-0575530484.azurewebsites.net az webapp restart -g rg-hack -n hackapi-0575530484
# Prod only before 21:30 BST, announced on issue #6 first. Never after the freeze.
set -uo pipefail
cd "$(dirname "$0")/.."
url=${1:?usage: restart_test.sh <base-url> <restart command ...>}; url=${url%/}; shift
[ $# -gt 0 ] || { echo "missing restart command"; exit 2; }
[ -f .frozen ] && { echo "FROZEN: no restarts until results."; exit 1; }
case "$url" in *azurewebsites.net*)
  [ "$(date +%s)" -lt "$(date -d '2026-12-10T21:30:00+06:00' +%s)" ] || { echo "Prod restarts only before 21:30 BST (issue #6)."; exit 1; } ;;
esac
if command -v py >/dev/null; then PY="py -3"; else PY=python3; fi   # on Windows `python3` may be the Store stub
night=tests/nights/t01_ledger.json
stamp=$(date +%H%M%S)
A=SOAK-$stamp; B=R1-$stamp
ok=1
step() { echo "-- $1"; shift; "$@" || ok=0; }

step "first half, $A"  $PY tools/replay.py --url "$url" --sid "$A" --part 0:6 $night
step "first half, $B"  $PY tools/replay.py --url "$url" --sid "$B" --part 0:6 $night

echo "-- restart: $*"
t0=$(date +%s%N)
"$@" || { echo "restart command failed"; exit 1; }
until curl -sf -m 5 -o /dev/null "$url/health"; do sleep 0.5; done
health_ms=$(( ($(date +%s%N) - t0) / 1000000 ))
echo "health 200 again after $((health_ms / 1000)).$(( (health_ms % 1000) / 100 )) s (from issuing the restart)"

step "second half, $A (restored from journal)"          $PY tools/replay.py --url "$url" --sid "$A" --part 6:17 $night
step "duplicate SESSION_START first, $B"                 $PY tools/replay.py --url "$url" --sid "$B" --part 0:1 $night
step "second half, $B (must not have been reset)"       $PY tools/replay.py --url "$url" --sid "$B" --part 6:17 $night

[ $ok = 1 ] && echo "RESTART TEST PASS ($A, $B)" || echo "RESTART TEST FAIL ($A, $B)"
[ $ok = 1 ]
