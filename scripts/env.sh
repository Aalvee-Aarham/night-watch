# Source me. Makes tools installed after this shell started visible on PATH.
for d in \
  "$HOME/.cargo/bin" \
  "$(cygpath -u "${LOCALAPPDATA:-/nonexistent}" 2>/dev/null)/Microsoft/WinGet/Links" \
  "$(cygpath -u "${LOCALAPPDATA:-/nonexistent}" 2>/dev/null)"/Microsoft/WinGet/Packages/hatoo.oha_* \
  "$(cygpath -u "${LOCALAPPDATA:-/nonexistent}" 2>/dev/null)"/Microsoft/WinGet/Packages/zig.zig_*/zig-* \
  "/c/Program Files/hurl" \
  "/c/Program Files/Go/bin" \
  "/c/Program Files/Docker/Docker/resources/bin"; do
  [ -d "$d" ] && PATH="$d:$PATH"
done
export PATH
