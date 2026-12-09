#!/usr/bin/env bash
# Own both process groups: even if Playwright is interrupted while paused in
# Inspector, its disposable web server must stop.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../apps/spot64-web"
port="${DEMO_PORT:-8266}"
if [[ ! "$port" =~ ^[1-9][0-9]{3,4}$ ]] || ((port < 1024 || port > 65535)); then
  echo 'DEMO_PORT must be a port from 1024 to 65535' >&2
  exit 2
fi

# Fail before starting anything if a caller already owns the listening port.
uv run --offline --no-sync python -c 'import socket, sys; s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", int(sys.argv[1]))); s.close()' "$port"

# Monitor mode puts each background job in its own process group.
set -m
server=""
runner=""
cleanup() {
  trap - EXIT
  trap '' INT TERM
  for pid in "$runner" "$server"; do
    if [[ -n "$pid" ]]; then kill -TERM -- "-$pid" 2>/dev/null || true; fi
  done
  # The normal shutdown has ten seconds; don't leave an orphan if it hangs.
  for ((i = 0; i < 100; i++)); do
    if ! { [[ -n "$runner" ]] && kill -0 -- "-$runner" 2>/dev/null; } &&
       ! { [[ -n "$server" ]] && kill -0 -- "-$server" 2>/dev/null; }; then
      break
    fi
    sleep 0.1
  done
  for pid in "$runner" "$server"; do
    if [[ -n "$pid" ]]; then
      kill -KILL -- "-$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

bash tests/design/serve.sh "$port" &
server=$!
deadline=$((SECONDS + 240))
until curl --noproxy '*' --fail --silent --max-time 1 "http://127.0.0.1:$port/health" >/dev/null; do
  if ! kill -0 "$server" 2>/dev/null || ((SECONDS >= deadline)); then
    echo 'Offline demo server failed to start' >&2
    exit 1
  fi
  sleep 1
done
DEMO_PORT="$port" DEMO_SERVER_READY=1 ./node_modules/.bin/playwright test -c tests/demo/playwright.config.ts "$@" &
runner=$!
wait "$runner"
