#!/usr/bin/env bash
# Run the repository quality gate for the Python backend, spot64-web frontend
# and desktop shell. With no arguments it runs every section; otherwise it runs
# the named sections in the order given:
#
#   scripts/check.sh [python-tests] [python-static] [web] [ui] [desktop]
#
# CI runs each section as its own job, selected by scripts/ci_areas.py.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

web_built=0

python_tests() {
  echo "== python: pytest (4 workers) =="
  uv run pytest -m "not real_model" -n 4
}

python_static() {
  echo "== python: ruff =="
  uv run ruff check src tests scripts benchmarks

  echo "== python: ruff format =="
  uv run ruff format --check .

  echo "== python: mypy --strict =="
  uv run mypy --strict src/

  echo "== python: package layers =="
  uv run lint-imports

  echo "== python: recorded real-game diagnosis precision =="
  uv run python -m spot64.learning.evaluation.real_games --check

  echo "== python: dependency license check =="
  uv run python scripts/check_licenses.py
}

web_build() {
  echo "== frontend: install =="
  (cd apps/spot64-web && pnpm install --frozen-lockfile)

  echo "== frontend: build =="
  (cd apps/spot64-web && pnpm build)
  web_built=1
}

web() {
  web_build

  echo "== frontend: lint =="
  (cd apps/spot64-web && pnpm lint)

  echo "== frontend: test =="
  (cd apps/spot64-web && pnpm test -- --run)

  echo "== frontend: e2e =="
  (cd apps/spot64-web && pnpm test:e2e)
}

ui() {
  # The UI standard's layout checks on every screen, against a real server
  # (apps/spot64-web/tests/design/layout.ts). Needs Stockfish on PATH.
  echo "== frontend: install =="
  (cd apps/spot64-web && pnpm install --frozen-lockfile)

  echo "== frontend: UI layout checks =="
  (cd apps/spot64-web && pnpm exec playwright test -c tests/design/playwright.config.ts --project layout)
}

desktop() {
  # The shell embeds the web client's production build (frontendDist).
  if [ "$web_built" -eq 0 ]; then
    web_build
  fi

  echo "== desktop: install =="
  (cd apps/spot64-desktop && pnpm install --frozen-lockfile)

  echo "== desktop: cargo fmt =="
  cargo fmt --manifest-path apps/spot64-desktop/src-tauri/Cargo.toml --check

  echo "== desktop: cargo clippy =="
  cargo clippy --locked --manifest-path apps/spot64-desktop/src-tauri/Cargo.toml --all-targets -- -D warnings

  echo "== desktop: cargo test =="
  cargo test --locked --manifest-path apps/spot64-desktop/src-tauri/Cargo.toml
}

if [ "$#" -eq 0 ]; then
  set -- python-tests python-static web ui desktop
fi

for section in "$@"; do
  case "$section" in
    python-tests) python_tests ;;
    python-static) python_static ;;
    web) web ;;
    ui) ui ;;
    desktop) desktop ;;
    *)
      echo "check.sh: unknown section '$section' (expected python-tests, python-static, web, ui or desktop)" >&2
      exit 2
      ;;
  esac
done

echo "All checks passed: $*"
