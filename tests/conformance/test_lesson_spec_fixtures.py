import json
import sys

import pytest
from chess_lesson_spec import REASON_CODES, LessonSpec, check_lesson
from chess_lesson_spec.cli import main
from chess_lesson_spec.fixtures import case_paths, fixture_paths, invalid_fixtures

FIXTURES = fixture_paths()
INVALID = invalid_fixtures()


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda p: p.name)
def test_fixture_roundtrip(fixture_path):
    with open(fixture_path) as f:
        data = json.load(f)

    # 1. Deserialize to Pydantic model (validates automatically)
    model = LessonSpec.model_validate(data)

    # 2. Serialize back to dictionary, excluding unset values so we can compare exactly
    dumped = model.model_dump(mode="json", exclude_unset=True)

    # 3. Assert round-trip fidelity
    # The dumped dictionary should match the original data exactly
    assert dumped == data


def test_visualizations_have_description():
    # Load the visualization fixture specifically
    viz_fixture = next(path for path in FIXTURES if path.name == "valid_visualizations.json")
    with open(viz_fixture) as f:
        data = json.load(f)

    model = LessonSpec.model_validate(data)

    assert model.explanation is not None
    # Ensure every visualization command has a description that is non-empty
    for viz in model.explanation.visualizations:
        assert hasattr(viz, "description")
        assert isinstance(viz.description, str)
        assert len(viz.description.strip()) > 0


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda p: p.name)
def test_valid_fixture_passes_reference_validator(fixture_path):
    assert check_lesson(json.loads(fixture_path.read_text())) == []


@pytest.mark.parametrize("fixture_path", FIXTURES, ids=lambda p: p.name)
def test_stored_dump_stays_valid(fixture_path):
    # Spot64 writes model_dump(mode="json") back after re-verification, adding nulls
    # and defaults; the stored lesson must still be valid under its own version.
    stored = LessonSpec.model_validate_json(fixture_path.read_text()).model_dump(mode="json")
    assert check_lesson(stored) == []


@pytest.mark.parametrize("invalid", INVALID, ids=lambda invalid: invalid.path.name)
def test_invalid_fixture_is_refused_for_its_reason(invalid):
    problems = check_lesson(json.loads(invalid.path.read_text()))
    assert invalid.reason in REASON_CODES
    assert [problem.code for problem in problems] == [invalid.reason]


def test_manifest_lists_every_invalid_fixture():
    directory = INVALID[0].path.parent
    on_disk = {path.name for path in directory.glob("*.json")} - {"manifest.json"}
    assert on_disk == {invalid.path.name for invalid in INVALID}


def test_case_lessons_are_valid():
    for path in case_paths():
        for case in json.loads(path.read_text())["cases"]:
            if isinstance(case["lesson"], dict):
                assert check_lesson(case["lesson"]) == [], f"{path.name}: {case['id']}"


@pytest.mark.parametrize(
    ("version", "code"),
    [("1.0", "malformed"), ("v1.0.0", "malformed"), ("0.3.0", "unsupported_version")],
)
def test_version_is_checked_before_structure(version, code):
    lesson = json.loads(next(p for p in FIXTURES if p.name == "valid_minimal.json").read_text())
    lesson["schema_version"] = version
    assert [problem.code for problem in check_lesson(lesson)] == [code]


def test_patch_versions_are_accepted():
    lesson = json.loads(next(p for p in FIXTURES if p.name == "valid_minimal.json").read_text())
    lesson["schema_version"] = "1.0.7"
    assert check_lesson(lesson) == []


def test_check_command_reports_reason_and_exit_code(monkeypatch, capsys):
    valid = next(p for p in FIXTURES if p.name == "valid_minimal.json")
    invalid = next(i for i in INVALID if i.path.name == "unknown_command.json")
    monkeypatch.setattr(sys, "argv", ["spot64-conformance", "check", str(valid), str(invalid.path)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    output = capsys.readouterr().out
    assert exit_info.value.code == 1
    assert f"{valid}: valid (schema_version 1.0.0)" in output
    assert f"{invalid.path}: refused: unknown_command at explanation.visualizations[0]" in output
