#!/usr/bin/env bash
# Build the web client and serve it on an empty, disposable database.
# The database and the build stay in the system temporary folder, where the system
# cleans up: this script deletes nothing. Playwright starts and stops this script (see playwright.config.ts).
set -euo pipefail

port="$1"
cd "$(dirname "${BASH_SOURCE[0]}")/../../../.."
data="$(mktemp -d)"
server=""
cleanup() {
  if [[ -n "$server" ]]; then
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 143' TERM INT

# Nothing from the caller's own Spot64 may reach the screenshots.
for name in "${!SPOT64_@}"; do
  if [[ "$name" != SPOT64_STOCKFISH_PATH ]]; then unset "$name"; fi
done
export SPOT64_DATABASE_URL="sqlite:///$data/spot64.db" SPOT64_DATA_DIR="$data"
export SPOT64_ANALYSIS_DAILY_QUOTA=1000 SPOT64_WEB_DIST="$data/dist"

(cd apps/spot64-web && pnpm exec vite build --outDir "$data/dist")
# The offline demo checks that it reached this specific disposable build.
# The design suites call this script without a second argument.
if [[ -n "${2:-}" ]]; then printf '%s\n' "$2" > "$data/dist/demo-instance.txt"; fi
uv run --no-sync python apps/spot64-web/tests/design/make-puzzles.py "$data/puzzles.csv.zst"
uv run --no-sync spot64-cli puzzles import "$data/puzzles.csv.zst"
uv run --no-sync spot64-cli serve --no-browser --port "$port" &
server=$!
wait "$server"
