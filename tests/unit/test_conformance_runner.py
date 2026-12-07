from __future__ import annotations

from pathlib import Path

import pytest
from chess_lesson_spec.conformance import PROFILES, Profile, RendererLoadError, run_conformance

REFERENCE = (
    Path(__file__).resolve().parents[2]
    / "packages/chess-lesson-spec/examples/reference-renderer/renderer.py"
)

# A broken adapter wraps the reference renderer and changes one behaviour.
PREAMBLE = f"""
import importlib.util
import sys

import chess

_spec = importlib.util.spec_from_file_location("reference_renderer", {str(REFERENCE)!r})
reference = importlib.util.module_from_spec(_spec)
sys.modules["reference_renderer"] = reference
_spec.loader.exec_module(reference)
open_lesson = reference.open_lesson
act = reference.act
"""


def adapter(tmp_path: Path, body: str) -> Path:
    (tmp_path / "renderer.py").write_text(PREAMBLE + body, encoding="utf-8")
    return tmp_path


def failed_cases(directory: Path, profile: Profile) -> set[str]:
    report = run_conformance(directory, profile)
    assert not report.passed
    return {failure.case for failure in report.failures}


@pytest.mark.parametrize("profile", PROFILES)
def test_reference_renderer_passes_every_profile(profile: Profile) -> None:
    report = run_conformance(REFERENCE.parent, profile)
    assert report.failures == ()
    assert report.summary().startswith(f"Conformance passed: LessonSpec 1.0, {profile} profile")


def test_renderer_that_does_nothing_fails(tmp_path: Path) -> None:
    directory = tmp_path
    (directory / "renderer.py").write_text(
        "def open_lesson(lesson):\n    return {'status': 'open'}\n\n"
        "def act(action):\n    return {}\n",
        encoding="utf-8",
    )
    failed = failed_cases(directory, "core")
    assert {"refuses invalid/unknown_command.json", "answers/wrong_then_right"} <= failed


def test_echoing_command_fields_fails_derived_marks(tmp_path: Path) -> None:
    body = """
_marks = reference._marks
reference._marks = lambda lesson, command: (
    [{"mark": "attack", "square": command["square"]}]
    if command["command"] == "draw_attack_map"
    else _marks(lesson, command)
)
"""
    assert "commands/draw_attack_map/full" in failed_cases(adapter(tmp_path, body), "full")


def test_grading_by_prose_fails(tmp_path: Path) -> None:
    body = """
def act(action):
    lesson = reference._current
    if action["do"] == "move" and lesson is not None:
        san = lesson.board.san(chess.Move.from_uci(action["uci"]))
        prose = [lesson.document["objective"]["instruction"]]
        prose += [hint["text"] for hint in lesson.document.get("hints", [])]
        if any(san in text for text in prose):
            observation = reference._observe(lesson)
            observation.update(verdict="complete", state="complete")
            return observation
    return reference.act(action)
"""
    assert "answers/prose_does_not_grade" in failed_cases(adapter(tmp_path, body), "core")


def test_accepting_an_unknown_command_fails(tmp_path: Path) -> None:
    body = """
def open_lesson(lesson):
    observation = reference.open_lesson(lesson)
    if observation.get("reason") == "unknown_command":
        explanation = lesson["explanation"]
        explanation["visualizations"] = [
            command for command in explanation["visualizations"]
            if command["command"] in reference._COMMANDS
        ]
        return reference.open_lesson(lesson)
    return observation
"""
    failed = failed_cases(adapter(tmp_path, body), "core")
    assert failed == {"refuses invalid/unknown_command.json"}


def test_ignoring_the_attempt_limit_fails(tmp_path: Path) -> None:
    body = """
def act(action):
    lesson = reference._current
    if action["do"] == "move" and lesson is not None:
        lesson.maximum = 1000
    return reference.act(action)
"""
    assert "answers/attempt_limit" in failed_cases(adapter(tmp_path, body), "core")


def test_showing_the_explanation_early_fails(tmp_path: Path) -> None:
    body = """
def act(action):
    lesson = reference._current
    if action["do"] == "show_explanation" and lesson is not None and lesson.state == "active":
        explanation = lesson.document["explanation"]
        reference._show(lesson, [explanation["text"]], explanation.get("visualizations", []))
        return reference._observe(lesson)
    return reference.act(action)
"""
    failed = failed_cases(adapter(tmp_path, body), "core")
    assert failed == {"explanation/not_before_completion"}


def test_showing_the_explanation_drawings_early_fails(tmp_path: Path) -> None:
    # Only the drawings, not the text: their descriptions and lines still give the answer away.
    body = """
def act(action):
    lesson = reference._current
    if action["do"] == "show_explanation" and lesson is not None and lesson.state == "active":
        reference._show(lesson, [], lesson.document["explanation"].get("visualizations", []))
        return reference._observe(lesson)
    return reference.act(action)
"""
    for profile in ("core", "full"):
        failed = failed_cases(adapter(tmp_path, body), profile)
        assert failed == {"explanation/not_before_completion"}


def test_drawing_on_the_current_position_fails(tmp_path: Path) -> None:
    body = """
_marks = reference._marks

def _marks_on_current_position(lesson, command):
    start = lesson.start
    lesson.start = lesson.board
    try:
        return _marks(lesson, command)
    finally:
        lesson.start = start

reference._marks = _marks_on_current_position
"""
    failed = failed_cases(adapter(tmp_path, body), "full")
    assert failed == {"drawing_position/marks_use_source_position"}


def test_showing_a_newer_minor_version_fails(tmp_path: Path) -> None:
    body = """
def open_lesson(lesson):
    if lesson.get("schema_version") == "1.1.0":
        lesson["schema_version"] = "1.0.0"
    return reference.open_lesson(lesson)
"""
    failed = failed_cases(adapter(tmp_path, body), "core")
    assert failed == {"refuses invalid/newer_minor.json"}


def test_text_only_renderer_passes_core_but_not_board(tmp_path: Path) -> None:
    body = """
def _text_only(observation):
    if observation.get("status") == "open":
        lesson = reference._current
        observation.update(
            marks=[],
            coordinates=True,
            orientation="white" if lesson.start.turn else "black",
            position=lesson.board.fen(),
        )
    return observation

def open_lesson(lesson):
    return _text_only(reference.open_lesson(lesson))

def act(action):
    if action["do"] in ("step_line", "reset_line"):
        return _text_only(reference._observe(reference._current))
    return _text_only(reference.act(action))
"""
    directory = adapter(tmp_path, body)
    assert run_conformance(directory, "core").passed
    failed = failed_cases(directory, "board")
    assert {"commands/highlight_square/board", "commands/animate_line/board"} <= failed


def test_runner_refuses_a_0x_adapter(tmp_path: Path) -> None:
    (tmp_path / "renderer.py").write_text(
        "def render_visualization(command):\n    pass\n", encoding="utf-8"
    )
    with pytest.raises(RendererLoadError, match="open_lesson.*render_visualization is the 0.x"):
        run_conformance(tmp_path, "core")


def test_runner_requires_renderer_adapter(tmp_path: Path) -> None:
    (tmp_path / "renderer.py").write_text("value = 1\n", encoding="utf-8")

    with pytest.raises(RendererLoadError, match="open_lesson"):
        run_conformance(tmp_path, "core")
