"""CI may skip a job only when no changed file can affect it."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci_areas.py"
spec = importlib.util.spec_from_file_location("ci_areas", SCRIPT)
assert spec is not None and spec.loader is not None
ci_areas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_areas)


EVERY_AREA = {"python", "macos", "web", "desktop"}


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
        (["docs/lesson-packs-example.json"], {"python"}),
        # Fixture READMEs belong to the tests that read them.
        (["tests/fixtures/engine_traces/README.md"], {"python"}),
        (["apps/spot64-web/src/App.tsx"], {"web"}),
        (["apps/spot64-web/README.md"], {"web"}),
        (["schemas/board-lines-facts.schema.json"], {"python", "web"}),
        (["src/spot64/desktop_server.py"], {"python", "macos", "desktop"}),
        (["uv.lock"], {"python", "macos", "desktop"}),
        # Code that touches the operating system also runs the macOS suite.
        (["src/spot64/persistence/migrations/versions/0001.py"], {"python", "macos"}),
        (["src/spot64/providers/stockfish/adapter.py"], {"python", "macos"}),
        (["src/spot64/api/data_lifecycle.py"], {"python", "macos"}),
        (["src/spot64/puzzle_import_job.py"], {"python", "macos"}),
        (["src/spot64/cli/main.py"], {"python", "macos"}),
        # Other backend code and tests run on Linux only in a pull request.
        (["src/spot64/api/reports.py", "tests/integration/test_reports.py"], {"python"}),
        # Changing the gate itself runs the whole gate.
        ([".github/workflows/ci.yml"], EVERY_AREA),
        (["scripts/check.sh"], EVERY_AREA),
        ([".github/actions/nightly-failure-issue/action.yml"], EVERY_AREA),
        ([".github/workflows/release.yml", ".github/CODEOWNERS"], set()),
        ([".github/workflows/retry-unacquired.yml"], set()),
        (["src/spot64/api/play.py", "apps/spot64-web/src/App.tsx"], {"python", "web"}),
    ],
)
def test_changed_paths_select_every_area_they_can_affect(
    paths: list[str], expected: set[str]
) -> None:
    assert ci_areas.select(paths) == expected


def test_output_names_every_area_for_github_outputs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", ["docs/engines.md\n", "src/spot64/api/play.py\n"])
    assert ci_areas.main([]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "python=true",
        "macos=false",
        "web=false",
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
        # The local run covers what CI's jobs would: ui runs for web and Python alike.
        (["src/spot64/api/reports.py"], "python-tests python-static ui"),
        (["apps/spot64-web/src/App.tsx"], "web ui"),
        (["apps/spot64-desktop/src-tauri/src/main.rs"], "desktop"),
        (["src/spot64/desktop_server.py"], "python-tests python-static ui desktop"),
        (["scripts/check.sh"], "python-tests python-static web ui desktop"),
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
