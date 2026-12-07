"""Reference validator for LessonSpec documents (SPEC.md sections 3 and 9)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

import chess
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from chess_lesson_spec.models import (
    AnimateLineCommand,
    ComparePositionsCommand,
    DrawArrowCommand,
    DrawAttackMapCommand,
    DrawDefenceMapCommand,
    HighlightPieceCommand,
    HighlightRegionCommand,
    LessonSpec,
    TemporarilyHidePiecesCommand,
    VisualizationCommand,
)

type ReasonCode = Literal[
    "malformed",
    "unsupported_version",
    "unknown_command",
    "invalid_square",
    "illegal_position",
    "illegal_move",
    "no_answer",
    "inconsistent_verification",
]

REASON_CODES: tuple[ReasonCode, ...] = (
    "malformed",
    "unsupported_version",
    "unknown_command",
    "invalid_square",
    "illegal_position",
    "illegal_move",
    "no_answer",
    "inconsistent_verification",
)

_SUPPORTED_MINORS = frozenset({(0, 1), (0, 2), (1, 0)})
_SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_SQUARE_FIELDS = frozenset({"square", "squares", "origin", "target"})
_CUSTOM_CODES: frozenset[str] = frozenset(REASON_CODES)


@dataclass(frozen=True)
class Problem:
    """One reason a lesson must be refused, with the JSON path it was found at."""

    code: ReasonCode
    location: str
    message: str


def check_lesson(document: object) -> list[Problem]:
    """Return every problem that makes ``document`` an invalid lesson; empty means valid.

    The version is checked first: a lesson from an unknown major or a newer minor
    version is refused as a whole. Then the structure is checked against the models,
    then the chess rules the JSON schema cannot express.
    """
    if not isinstance(document, dict):
        return [Problem("malformed", "", "A lesson is a JSON object")]
    version = document.get("schema_version")
    if not isinstance(version, str) or _SEMVER.fullmatch(version) is None:
        return [Problem("malformed", "schema_version", "schema_version must be MAJOR.MINOR.PATCH")]
    major, minor, _patch = (int(part) for part in version.split("."))
    if (major, minor) not in _SUPPORTED_MINORS:
        return [
            Problem(
                "unsupported_version",
                "schema_version",
                f"Lesson version {version} is not supported; this reader handles 0.1, 0.2 and 1.0",
            )
        ]
    try:
        lesson = LessonSpec.model_validate(document)
    except ValidationError as error:
        return [_structural_problem(detail) for detail in error.errors()]
    return list(_chess_problems(lesson, (major, minor) >= (1, 0)))


def _structural_problem(detail: ErrorDetails) -> Problem:
    location = _path(detail["loc"])
    error_type = detail["type"]
    if error_type in _CUSTOM_CODES:
        code: ReasonCode = _reason(error_type)
    elif error_type == "union_tag_invalid":
        code = "unknown_command"
    elif error_type == "string_pattern_mismatch" and _is_square(detail["loc"]):
        code = "invalid_square"
    else:
        code = "malformed"
    return Problem(code, location, detail["msg"])


def _reason(error_type: str) -> ReasonCode:
    for code in REASON_CODES:
        if code == error_type:
            return code
    raise ValueError(f"Unknown reason code {error_type!r}")


def _is_square(location: Sequence[int | str]) -> bool:
    names = [part for part in location if isinstance(part, str)]
    return bool(names) and names[-1] in _SQUARE_FIELDS


def _path(location: Iterable[int | str]) -> str:
    path = ""
    for part in location:
        if isinstance(part, int):
            path += f"[{part}]"
        elif part in _COMMAND_TAGS:
            continue
        else:
            path += f".{part}" if path else part
    return path


_COMMAND_TAGS = frozenset(
    {
        "highlight_square",
        "highlight_region",
        "highlight_piece",
        "dim_irrelevant_pieces",
        "draw_arrow",
        "draw_attack_map",
        "draw_defence_map",
        "show_ghost_piece",
        "animate_line",
        "flip_board",
        "hide_coordinates",
        "temporarily_hide_pieces",
        "compare_positions",
    }
)


def _chess_problems(lesson: LessonSpec, stable: bool) -> Iterator[Problem]:
    board = _legal_board(lesson.source.fen)
    if board is None:
        yield Problem("illegal_position", "source.fen", "source.fen is not a legal chess position")
        return

    interaction = lesson.interaction
    if interaction.input == "none":
        if interaction.maximum_attempts != 0 or interaction.accepted_moves or interaction.solution:
            yield Problem(
                "malformed",
                "interaction",
                "A lesson with input none has maximum_attempts 0 and no answer",
            )
    else:
        if interaction.maximum_attempts < 1:
            yield Problem(
                "malformed",
                "interaction.maximum_attempts",
                "A move lesson allows at least one attempt",
            )
        if not interaction.accepted_moves and not interaction.solution:
            yield Problem("no_answer", "interaction", "A move lesson needs an answer")
        elif stable and interaction.accepted_moves and interaction.solution:
            yield Problem(
                "malformed",
                "interaction",
                "A 1.0 move lesson has accepted_moves or a solution, not both",
            )

    for index, accepted in enumerate(interaction.accepted_moves):
        yield from _accepted_move_problems(board, accepted.san, accepted.lan, index)

    if interaction.solution:
        yield from _line_problems(board, interaction.solution, "interaction.solution", san=False)
        if len(interaction.solution) % 2 == 0:
            yield Problem(
                "malformed",
                "interaction.solution",
                "A solution ends on a solver move, so it has an odd number of plies",
            )

    levels = [hint.level for hint in lesson.hints]
    if levels != sorted(set(levels)):
        yield Problem("malformed", "hints", "Hint levels are unique and in ascending order")

    for hint_index, hint in enumerate(lesson.hints):
        for index, command in enumerate(hint.visualizations):
            location = f"hints[{hint_index}].visualizations[{index}]"
            yield from _command_problems(board, command, location, stable)

    explanation = lesson.explanation
    if explanation is None:
        return
    for index, command in enumerate(explanation.visualizations):
        location = f"explanation.visualizations[{index}]"
        yield from _command_problems(board, command, location, stable)
    for index, claim in enumerate(explanation.claims):
        yield from _line_problems(board, claim.line, f"explanation.claims[{index}].line", san=False)
    if stable and interaction.input == "move" and explanation.deterministic_text is None:
        yield Problem(
            "malformed",
            "explanation.deterministic_text",
            "A 1.0 move lesson with an explanation keeps its deterministic_text",
        )


def _legal_board(fen: str) -> chess.Board | None:
    try:
        board = chess.Board(fen)
    except ValueError:
        return None
    return board if board.is_valid() else None


def _accepted_move_problems(
    board: chess.Board, san: str, lan: str | None, index: int
) -> Iterator[Problem]:
    location = f"interaction.accepted_moves[{index}]"
    try:
        move = board.parse_san(san)
    except ValueError:
        yield Problem("illegal_move", f"{location}.san", f"{san!r} is not a legal move")
        return
    canonical = board.san(move)
    if canonical != san:
        yield Problem(
            "illegal_move", f"{location}.san", f"{san!r} is not canonical SAN; use {canonical!r}"
        )
    if lan is not None and lan != move.uci():
        yield Problem("illegal_move", f"{location}.lan", f"lan {lan!r} is not the move {san!r}")


def _line_problems(
    board: chess.Board, moves: Sequence[str], location: str, *, san: bool
) -> Iterator[Problem]:
    position = board.copy(stack=False)
    for index, text in enumerate(moves):
        move = _parse_move(position, text, san=san)
        if move is None:
            yield Problem("illegal_move", f"{location}[{index}]", f"{text!r} is not a legal move")
            return
        position.push(move)


def _parse_move(position: chess.Board, text: str, *, san: bool) -> chess.Move | None:
    try:
        move = chess.Move.from_uci(text)
    except ValueError:
        move = None
    if move is not None and move in position.legal_moves:
        return move
    if not san:
        return None
    try:
        return position.parse_san(text)
    except ValueError:
        return None


def _command_problems(
    board: chess.Board, command: VisualizationCommand, location: str, stable: bool
) -> Iterator[Problem]:
    if isinstance(command, HighlightPieceCommand | DrawAttackMapCommand | DrawDefenceMapCommand):
        if board.piece_at(chess.parse_square(command.square)) is None:
            yield Problem(
                "invalid_square",
                f"{location}.square",
                f"{command.command} needs a piece on {command.square}",
            )
    elif isinstance(command, DrawArrowCommand):
        if command.origin == command.target:
            yield Problem("malformed", location, "An arrow joins two different squares")
    elif isinstance(command, HighlightRegionCommand | TemporarilyHidePiecesCommand):
        if not command.squares:
            yield Problem("malformed", f"{location}.squares", f"{command.command} needs squares")
    elif isinstance(command, AnimateLineCommand):
        if not command.moves:
            yield Problem("malformed", f"{location}.moves", "animate_line needs moves")
        # Lessons before 1.0 may write the line in SAN (SPEC.md section 7).
        yield from _line_problems(board, command.moves, f"{location}.moves", san=not stable)
    elif isinstance(command, ComparePositionsCommand):
        for name, fen in (("fen_a", command.fen_a), ("fen_b", command.fen_b)):
            if _legal_board(fen) is None:
                yield Problem(
                    "illegal_position", f"{location}.{name}", f"{name} is not a legal position"
                )
