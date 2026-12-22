"""CI may skip a job only when no changed file can affect it."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci_areas.py"
spec = importlib.util.spec_from_file_location("ci_areas", SCRIPT)
assert spec is not None and spec.loader is not None
ci_areas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_areas)


EVERY_AREA = {"python", "macos", "web", "ui", "desktop"}


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        # An unrecognised file runs everything rather than nothing.
        ([".gitignore"], EVERY_AREA),
        (["docs/content/new-dataset.csv"], EVERY_AREA),
        # Prose that no check reads.
        (["README.md", "docs/engines.md", "assets/logo.svg"], set()),
        # Tests hash the evaluation reports, so they are not prose.
        (["docs/evaluation/real-game-diagnosis.md"], {"python"}),
        (["docs/content-examples.json"], {"python"}),
        (["docs/player-archive.md"], {"python"}),
        (["docs/training-record.md"], {"python"}),
        (["docs/licence-manifest.md"], {"python"}),
        # Fixture READMEs belong to the tests that read them.
        (["tests/fixtures/engine_traces/README.md"], {"python"}),
        # The design suites load these files, so the UI suites run for them.
        (["docs/lesson-packs-example.json"], {"python", "ui"}),
        (["tests/fixtures/reference_amateur_game.pgn"], {"python", "ui"}),
        (["tests/fixtures/lichess_themes/puzzles.csv"], {"python", "ui"}),
        (["tests/fixtures/lichess_themes/README.md"], {"python"}),
        (["apps/spot64-web/src/App.tsx"], {"web", "ui"}),
        (["apps/spot64-web/README.md"], {"web", "ui"}),
        # Python tests read these files, so a change to one alone still runs them.
        (["apps/spot64-web/tests/design/screens.ts"], {"python", "web", "ui"}),
        (["apps/spot64-web/src/api/openapi.json"], {"python", "web", "ui"}),
        (["apps/spot64-web/src/components/puzzleThemes.ts"], {"python", "web", "ui"}),
        (["apps/spot64-desktop/src-tauri/src/control.rs"], {"python", "desktop"}),
        # A new bundled file needs a licence manifest entry, which a Python test checks.
        (["apps/spot64-web/public/pieces/new-set/wK.svg"], {"python", "web", "ui"}),
        (["apps/spot64-web/src/assets/new.png"], {"python", "web", "ui"}),
        (["apps/spot64-desktop/src-tauri/icons/new.png"], {"python", "desktop"}),
        (["Dockerfile"], {"python", "desktop"}),
        (["apps/spot64-desktop/src-tauri/src/feedback.rs"], {"desktop"}),
        (["schemas/board-lines-facts.schema.json"], {"python", "web", "ui"}),
        (["src/spot64/desktop_server.py"], {"python", "macos", "ui", "desktop"}),
        (["uv.lock"], {"python", "macos", "ui", "desktop"}),
        (["pnpm-lock.yaml"], {"web", "ui", "desktop"}),
        # Code that touches the operating system also runs the macOS suite.
        (["src/spot64/persistence/migrations/versions/0001.py"], {"python", "macos", "ui"}),
        (["src/spot64/providers/stockfish/adapter.py"], {"python", "macos", "ui"}),
        (["src/spot64/api/data_lifecycle.py"], {"python", "macos", "ui"}),
        (["src/spot64/puzzle_import_job.py"], {"python", "macos", "ui"}),
        (["src/spot64/chess/opponents/stockfish_opponent.py"], {"python", "macos", "ui"}),
        (["src/spot64/content/puzzle_import.py"], {"python", "macos", "ui"}),
        (["src/spot64/api/puzzle_import.py"], {"python", "macos", "ui"}),
        (["src/spot64/cli/main.py"], {"python", "macos", "ui"}),
        # Other backend code runs on Linux only in a pull request, with the UI suites.
        (["src/spot64/api/reports.py", "tests/integration/test_reports.py"], {"python", "ui"}),
        # Scripts, Python tests, benchmarks and engine profiles change no screen.
        (["scripts/release/preview.py", "scripts/release/test_preview.py"], {"python"}),
        (["tests/integration/test_reports.py"], {"python"}),
        (["benchmarks/narrator/run_benchmark.py"], {"python"}),
        (["config/engines/compat/lc0.toml"], {"python"}),
        (["scripts/build-server.py"], {"python", "macos", "desktop"}),
        # Changing the gate itself runs the whole gate.
        ([".github/workflows/ci.yml"], EVERY_AREA),
        (["scripts/check.sh"], EVERY_AREA),
        ([".github/actions/ci-areas/action.yml"], EVERY_AREA),
        ([".github/workflows/release.yml", ".github/CODEOWNERS"], set()),
        ([".github/workflows/ci-follow-up.yml"], set()),
        (["src/spot64/api/play.py", "apps/spot64-web/src/App.tsx"], {"python", "web", "ui"}),
    ],
)
def test_changed_paths_select_every_area_they_can_affect(
    paths: list[str], expected: set[str]
) -> None:
    assert ci_areas.select(paths) == expected


DESIGN_SUITES = SCRIPT.parents[1] / "apps/spot64-web/tests/design"
# A repository path the design suites open: resolve(ROOT, '<path>') in TypeScript,
# ROOT / "<path>" in Python.
SUITE_PATH = re.compile(r"resolve\(ROOT, '([^']+)'" r'|ROOT / "([^"]+)"')


def test_every_file_the_design_suites_read_runs_the_ui_suites() -> None:
    read = {
        ts or py
        for file in sorted(DESIGN_SUITES.iterdir())
        if file.suffix in {".ts", ".py"}
        for ts, py in SUITE_PATH.findall(file.read_text(encoding="utf-8"))
    }
    assert "tests/fixtures/lichess_themes/puzzles.csv" in read
    assert [path for path in sorted(read) if "ui" not in ci_areas.areas_for(path)] == []


REPOSITORY = SCRIPT.parents[1]
# A path a Python test opens from the repository root or a file's parents:
# ROOT / "a/b", REPO / "a" / "b", Path(__file__).parents[2] / "a/b".
TEST_PATH = re.compile(r'(?:\b(?:ROOT|REPO|REPO_ROOT)\b|parents\[(\d)\])((?:\s*/\s*"[^"]+")+)')
SEGMENT = re.compile(r'"([^"]+)"')


def _files_python_tests_read() -> set[str]:
    read: set[Path] = set()
    for test in sorted((REPOSITORY / "tests").rglob("*.py")):
        for parent, segments in TEST_PATH.findall(test.read_text(encoding="utf-8")):
            relative = Path(*SEGMENT.findall(segments))
            # The base is the repository or, for Path(__file__).parents[n], the test's parent.
            bases = [REPOSITORY, *([test.parents[int(parent)]] if parent else [])]
            read |= {base / relative for base in bases if (base / relative).exists()}
    files = {
        file
        for path in read
        for file in ([path] if path.is_file() else path.rglob("*"))
        if file.is_file() and REPOSITORY in file.parents
    }
    return {file.relative_to(REPOSITORY).as_posix() for file in files}


def test_every_file_a_python_test_reads_runs_the_python_tests() -> None:
    read = _files_python_tests_read()
    assert "apps/spot64-web/src/api/openapi.json" in read
    assert "apps/spot64-desktop/src-tauri/src/control.rs" in read
    assert [path for path in sorted(read) if "python" not in ci_areas.areas_for(path)] == []


# Evaluation tools that run only from a developer's shell, not in the app.
DEVELOPER_TOOLS = {
    "src/spot64/learning/evaluation/motif_holdout_protocol.py",
    "src/spot64/learning/evaluation/public_benchmark.py",
}
OS_CALLS = re.compile(
    r"subprocess|popen_uci|create_subprocess|os\.replace|shutil\.|tempfile|zipfile|sqlite3|fcntl"
)


def test_every_module_that_touches_the_operating_system_runs_on_macos() -> None:
    root = SCRIPT.parents[1]
    missed = [
        path
        for file in sorted((root / "src/spot64").rglob("*.py"))
        if (path := file.relative_to(root).as_posix()) not in DEVELOPER_TOOLS
        and OS_CALLS.search(file.read_text(encoding="utf-8"))
        and "macos" not in ci_areas.areas_for(path)
    ]
    assert missed == []


def test_output_names_every_area_for_github_outputs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", ["docs/engines.md\n", "src/spot64/api/play.py\n"])
    assert ci_areas.main([]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "python=true",
        "macos=false",
        "web=false",
        "ui=true",
        "desktop=false",
    ]


def test_every_run_outside_a_pull_request_selects_every_area(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert ci_areas.main(["--all"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"{area}=true" for area in ci_areas.AREAS]


@pytest.mark.parametrize(
    ("paths", "sections"),
    [
        # The local run covers what CI's jobs would: ui and ui-access run for the ui area.
        (["src/spot64/api/reports.py"], "python-tests python-static ui ui-access"),
        (["apps/spot64-web/src/App.tsx"], "web ui ui-access"),
        (["scripts/release/preview.py"], "python-tests python-static"),
        (["apps/spot64-desktop/src-tauri/src/feedback.rs"], "desktop"),
        (["src/spot64/desktop_server.py"], "python-tests python-static ui ui-access desktop"),
        (["scripts/check.sh"], "python-tests python-static web ui ui-access desktop"),
        (["docs/engines.md"], ""),
    ],
)
def test_sections_name_the_local_checks_ci_would_run(
    paths: list[str],
    sections: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.stdin", [f"{path}\n" for path in paths])
    assert ci_areas.main(["--sections"]) == 0
    assert capsys.readouterr().out == f"{sections}\n"


def test_unknown_option_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert ci_areas.main(["--changed"]) == 2
    assert "usage" in capsys.readouterr().err


def test_empty_change_list_fails_instead_of_skipping_everything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", [])
    assert ci_areas.main([]) == 1
