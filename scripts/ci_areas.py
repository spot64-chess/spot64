"""Select the CI areas that a pull request's changed files can affect.

Reads changed paths, one per line, on stdin and prints one ``<area>=true|false``
line per area, in the format of ``$GITHUB_OUTPUT``. ``--all`` selects every
area without reading stdin; CI uses it for pushes to ``main`` and manual runs.

The first rule whose pattern matches a path decides that path's areas. A path
that no rule matches selects every area, so a new kind of file can never skip a
check: add a rule for it instead. ``*`` in a pattern also matches ``/``.

``macos`` is the Python suite on macOS. Pull requests run it only for code that
touches the operating system (processes, files, SQLite, packaging); every other
Python change runs on Linux and meets macOS on the next push to ``main``.

``ui`` is the UI layout checks and the access checks with the design pictures. They
run for the files a screen shows or the design suites read: the web client, the
server code, the schemas, the dependency files and the fixtures the suites load.
Scripts, Python tests, benchmarks and engine profiles change no screen.

A file a Python test reads also selects ``python``, wherever it lives, so a change
to that file alone still runs the test that checks it.
"""

from __future__ import annotations

import sys
from fnmatch import fnmatchcase

AREAS = ("python", "macos", "web", "ui", "desktop")

ALL = frozenset(AREAS)
NONE: frozenset[str] = frozenset()
PYTHON = frozenset({"python"})
PYTHON_UI = frozenset({"python", "ui"})
PYTHON_MACOS_UI = frozenset({"python", "macos", "ui"})
WEB_UI = frozenset({"web", "ui"})
DESKTOP = frozenset({"desktop"})
PYTHON_DESKTOP = frozenset({"python", "desktop"})
PYTHON_MACOS_DESKTOP = frozenset({"python", "macos", "desktop"})
PYTHON_MACOS_UI_DESKTOP = frozenset({"python", "macos", "ui", "desktop"})
PYTHON_WEB_UI = frozenset({"python", "web", "ui"})
WEB_UI_DESKTOP = frozenset({"web", "ui", "desktop"})

RULES: tuple[tuple[str, frozenset[str]], ...] = (
    # The gate's own definition: a change to it runs everything.
    (".github/workflows/ci.yml", ALL),
    (".github/actions/*", ALL),
    ("scripts/check.sh", ALL),
    ("scripts/ci_areas.py", ALL),
    # Workflows that run on their own triggers, and repository metadata.
    (".github/workflows/desktop.yml", DESKTOP),
    (".github/*", NONE),
    # Files outside the Python tree that Python tests read
    # (tests/unit/test_ci_areas.py finds them).
    ("Dockerfile", PYTHON_DESKTOP),
    ("apps/spot64-desktop/src-tauri/icons/*", PYTHON_DESKTOP),
    ("apps/spot64-desktop/src-tauri/src/control.rs", PYTHON_DESKTOP),
    ("apps/spot64-desktop/src-tauri/src/main.rs", PYTHON_DESKTOP),
    ("apps/spot64-web/src/api/openapi.json", PYTHON_WEB_UI),
    ("apps/spot64-web/public/*", PYTHON_WEB_UI),
    ("apps/spot64-web/src/assets/*", PYTHON_WEB_UI),
    # The concept graph's theme terms must match this table (tests/unit/test_concept_graph.py).
    ("apps/spot64-web/src/components/puzzleThemes.ts", PYTHON_WEB_UI),
    ("apps/spot64-web/tests/design/*", PYTHON_WEB_UI),
    ("apps/spot64-web/tests/e2e/fixtures/analysis-explanation-start.json", PYTHON_WEB_UI),
    # Desktop shell, frozen server and the files bundled into installers.
    ("apps/spot64-desktop/*", DESKTOP),
    ("src/spot64/desktop_*", PYTHON_MACOS_UI_DESKTOP),
    ("src/spot64/api/desktop_security.py", PYTHON_MACOS_UI_DESKTOP),
    ("scripts/build-server.py", PYTHON_MACOS_DESKTOP),
    ("scripts/desktop-*", PYTHON_MACOS_DESKTOP),
    ("spot64-server.spec", DESKTOP),
    ("LICENSE", PYTHON_DESKTOP),
    ("THIRD_PARTY_NOTICES.md", PYTHON_DESKTOP),
    # Dependency locks shared with the desktop build.
    ("pyproject.toml", PYTHON_MACOS_UI_DESKTOP),
    ("uv.lock", PYTHON_MACOS_UI_DESKTOP),
    (".python-version", PYTHON_MACOS_UI_DESKTOP),
    ("pnpm-lock.yaml", WEB_UI_DESKTOP),
    ("pnpm-workspace.yaml", WEB_UI_DESKTOP),
    # Web client; its API types follow the JSON schemas.
    ("apps/spot64-web/*", WEB_UI),
    ("schemas/*", PYTHON_WEB_UI),
    # Backend code that touches the operating system: engine and model
    # processes, SQLite files, locking and migrations, archives, downloads and imports.
    ("src/spot64/persistence/*", PYTHON_MACOS_UI),
    ("src/spot64/providers/*", PYTHON_MACOS_UI),
    ("src/spot64/chess/opponents/stockfish_opponent.py", PYTHON_MACOS_UI),
    ("src/spot64/chess/analysis/jobs.py", PYTHON_MACOS_UI),
    ("src/spot64/chess/games/clocks.py", PYTHON_MACOS_UI),
    ("src/spot64/puzzle_import_job.py", PYTHON_MACOS_UI),
    ("src/spot64/endgame_table_job.py", PYTHON_MACOS_UI),
    ("src/spot64/content/puzzle_import.py", PYTHON_MACOS_UI),
    ("src/spot64/api/puzzle_import.py", PYTHON_MACOS_UI),
    ("src/spot64/api/data_lifecycle.py", PYTHON_MACOS_UI),
    ("src/spot64/learning/coach_packet.py", PYTHON_MACOS_UI),
    ("src/spot64/cli/*", PYTHON_MACOS_UI),
    # Backend code: the server behind every screen.
    ("src/*", PYTHON_UI),
    # The design suites load these files (apps/spot64-web/tests/design).
    ("tests/fixtures/reference_amateur_game.pgn", PYTHON_UI),
    ("tests/fixtures/lichess_themes/puzzles.csv", PYTHON_UI),
    ("docs/lesson-packs-example.json", PYTHON_UI),
    # Tests, benchmarks and tools.
    ("tests/*", PYTHON),
    ("benchmarks/*", PYTHON),
    ("config/*", PYTHON),
    ("scripts/*", PYTHON),
    # Tests read these reports and examples.
    ("docs/evaluation/*", PYTHON),
    ("docs/*.json", PYTHON),
    # A test checks that it lists every player archive section.
    ("docs/player-archive.md", PYTHON),
    # A test checks that it lists every training record section.
    ("docs/training-record.md", PYTHON),
    # A test checks that it has a row for every bundled file and engine.
    ("docs/licence-manifest.md", PYTHON),
    # Prose and images that no check reads.
    ("docs/*.md", NONE),
    ("assets/*", NONE),
    ("*.md", NONE),
)


def areas_for(path: str) -> frozenset[str]:
    """Return the areas one changed path can affect."""
    for pattern, areas in RULES:
        if fnmatchcase(path, pattern):
            return areas
    return ALL


def select(paths: list[str]) -> frozenset[str]:
    """Return the union of the areas every changed path can affect."""
    selected: set[str] = set()
    for path in paths:
        selected |= areas_for(path)
    return frozenset(selected)


def sections_for(selected: frozenset[str]) -> list[str]:
    """Return the ``scripts/check.sh`` sections that cover the selected areas, as CI runs them.

    ``ui`` runs the UI layout checks, and the access checks with the design pictures
    (``ui`` and ``ui-access`` in ci.yml). ``macos`` adds no local section:
    ``python-tests`` already runs on the machine's own system.
    """
    sections: list[str] = []
    if "python" in selected:
        sections += ["python-tests", "python-static"]
    if "web" in selected:
        sections.append("web")
    if "ui" in selected:
        sections += ["ui", "ui-access"]
    if "desktop" in selected:
        sections.append("desktop")
    return sections


USAGE = "usage: ci_areas.py [--all | --sections] < changed-paths"


def main(argv: list[str]) -> int:
    if argv == ["--all"]:
        selected = ALL
    elif argv and argv != ["--sections"]:
        print(USAGE, file=sys.stderr)
        return 2
    else:
        paths = [line.strip() for line in sys.stdin if line.strip()]
        if not paths:
            print("ci_areas.py: no changed paths on stdin", file=sys.stderr)
            return 1
        selected = select(paths)
    if argv == ["--sections"]:
        print(" ".join(sections_for(selected)))
        return 0
    for area in AREAS:
        print(f"{area}={'true' if area in selected else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
