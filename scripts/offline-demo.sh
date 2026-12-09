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

# Refuse a listening socket before building. On macOS, SO_REUSEADDR alone
# can still bind a specific interface when a wildcard listener owns the port.
instance="$(uv run --offline --no-sync python - "$port" <<'PY'
import socket
import sys
import uuid

port = int(sys.argv[1])
for host in ("127.0.0.1", "::1"):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            sys.exit(f"Demo port {port} is already in use. Choose another with DEMO_PORT.")
    except OSError:
        pass
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        sys.exit(f"Demo port {port} is unavailable. Choose another with DEMO_PORT.")
print(uuid.uuid4())
PY
)"

# Monitor mode puts each background job in its own process group.
set -m
server=""
runner=""
cleanup() {
  trap - EXIT
  trap '' INT TERM
  set +m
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

bash tests/design/serve.sh "$port" "$instance" &
server=$!
deadline=$((SECONDS + 240))
# Another server could claim the port during the build. Only the dist built
# by this launch has the matching instance file; never seed a different app.
until [[ "$(curl --noproxy '*' --fail --silent --max-time 1 "http://127.0.0.1:$port/demo-instance.txt")" == "$instance" ]] &&
      curl --noproxy '*' --fail --silent --max-time 1 "http://127.0.0.1:$port/health" >/dev/null; do
  if ! kill -0 "$server" 2>/dev/null || ((SECONDS >= deadline)); then
    echo 'Offline demo server failed to start' >&2
    exit 1
  fi
  sleep 1
done
DEMO_PORT="$port" DEMO_SERVER_READY=1 ./node_modules/.bin/playwright test -c tests/demo/playwright.config.ts "$@" &
runner=$!
wait "$runner"
