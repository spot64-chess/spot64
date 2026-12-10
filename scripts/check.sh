#!/usr/bin/env bash
# Run the repository quality gate for the Python backend, spot64-web frontend
# and desktop shell. With no arguments it runs every section; otherwise it runs
# the named sections in the order given:
#
#   scripts/check.sh [repository] [python-tests] [python-static] [web] [ui] [ui-access] [desktop]
#   scripts/check.sh --changed
#
# --changed runs the repository section, which covers every change, and the
# sections CI would select for this branch: every file that differs from its
# merge base with origin/main, committed or not, plus untracked files, through
# scripts/ci_areas.py. CI runs each section as its own job.
#
# CHANGELOG_BASE sets the commit the repository section compares CHANGELOG.md
# with; it defaults to the merge base with origin/main.
#
# UI_PROJECTS limits ui-access to some of its four projects, for example
# UI_PROJECTS=light-desktop; CI runs one project per job.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

web_built=0

repository() {
  echo "== repository: paths that differ only in case =="
  # Windows and macOS file systems ignore case, so two such paths are one file
  # there. TypeScript resolves ./x to x.ts or x.tsx, so module names compare
  # without their extensions (#301: linePlayback.ts beside LinePlayback.tsx).
  clashes="$(git ls-files | awk '{
    path = $0; key = tolower(path)
    if ((key in by_path) && by_path[key] != path) { print by_path[key] " and " path; next }
    by_path[key] = path
    if (path !~ /\.([cm]?[jt]s|[jt]sx)$/) next
    stem = path; sub(/\.[^.\/]*$/, "", stem); key = tolower(stem)
    if ((key in by_stem) && stem_of[key] != stem) { print by_stem[key] " and " path; next }
    by_stem[key] = path; stem_of[key] = stem
  }')"
  if [ -n "$clashes" ]; then
    echo "check.sh: these tracked paths differ only in case:" >&2
    echo "$clashes" >&2
    exit 1
  fi

  echo "== repository: change log =="
  # The nightly Preview notes read [Unreleased] with change_notes.py, so a line it
  # cannot read fails here instead. It reads the committed CHANGELOG.md, and
  # fetches a base SHA that a shallow checkout lacks.
  changelog_base="${CHANGELOG_BASE:-$(git merge-base HEAD origin/main)}"
  if ! [[ "$changelog_base" =~ ^[0-9a-f]{40}$ ]]; then
    changelog_base="$(git rev-parse --verify "$changelog_base^{commit}")"
  fi
  python3 scripts/release/change_notes.py range "$changelog_base" "$(git rev-parse HEAD)" > /dev/null
}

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

ui_access() {
  # The access checks (apps/spot64-web/tests/design/access.ts: contrast, keyboard
  # access, reduced motion) and the design picture suite (screens.ts) against a
  # real server. The pictures go to docs/design/screens/check/, which git ignores.
  # The pictures are taken even when the access checks fail, so they are there to
  # review; each run keeps its failing screens in its own folder. Needs Stockfish on PATH.
  local failed=0 project names projects=()
  read -r -a names <<< "${UI_PROJECTS-light-desktop light-phone dark-desktop dark-phone}"
  if [ "${#names[@]}" -eq 0 ]; then
    echo "check.sh: UI_PROJECTS names no project (expected light-desktop, light-phone, dark-desktop or dark-phone)" >&2
    exit 2
  fi
  for project in "${names[@]}"; do
    case "$project" in
      light-desktop|light-phone|dark-desktop|dark-phone) projects+=(--project "$project") ;;
      *)
        echo "check.sh: unknown UI project '$project' (expected light-desktop, light-phone, dark-desktop or dark-phone)" >&2
        exit 2
        ;;
    esac
  done

  echo "== frontend: install =="
  (cd apps/spot64-web && pnpm install --frozen-lockfile)

  echo "== frontend: UI access checks (${names[*]}) =="
  (cd apps/spot64-web && pnpm exec playwright test -c tests/design/playwright.config.ts \
    "${projects[@]}") || failed=1

  echo "== frontend: design pictures (docs/design/screens/check; ${names[*]}) =="
  (cd apps/spot64-web && SCREENS_SET=check pnpm exec playwright test -c tests/design/playwright.config.ts \
    "${projects[@]}" --output test-results/design-pictures) || failed=1

  return "$failed"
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

if [ "$#" -eq 1 ] && [ "$1" = --changed ]; then
  base="$(git merge-base HEAD origin/main)"
  changed="$( { git diff --name-only --no-renames "$base"; git ls-files --others --exclude-standard; } | sort -u)"
  if [ -z "$changed" ]; then
    echo "check.sh --changed: nothing differs from origin/main"
    exit 0
  fi
  # A plain assignment, so set -e stops here if ci_areas.py cannot run.
  selected="$(printf '%s\n' "$changed" | python3 scripts/ci_areas.py --sections)"
  read -r -a sections <<< "$selected"
  if [ "${#sections[@]}" -eq 0 ]; then
    echo "check.sh --changed: the changes are prose only; only the repository section covers them"
    set -- repository
  else
    echo "check.sh --changed: repository ${sections[*]}"
    set -- repository "${sections[@]}"
  fi
elif [ "$#" -eq 0 ]; then
  set -- repository python-tests python-static web ui ui-access desktop
fi

for section in "$@"; do
  case "$section" in
    repository) repository ;;
    python-tests) python_tests ;;
    python-static) python_static ;;
    web) web ;;
    ui) ui ;;
    ui-access) ui_access ;;
    desktop) desktop ;;
    *)
      echo "check.sh: unknown section '$section' (expected repository, python-tests, python-static, web, ui, ui-access or desktop)" >&2
      exit 2
      ;;
  esac
done

echo "All checks passed: $*"
