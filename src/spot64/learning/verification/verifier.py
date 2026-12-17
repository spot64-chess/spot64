from __future__ import annotations

import chess
from chess_lesson_spec import (
    DrawArrowCommand,
    DrawAttackMapCommand,
    DrawDefenceMapCommand,
    HighlightPieceCommand,
    HighlightRegionCommand,
    HighlightSquareCommand,
    LessonSpec,
    ShowGhostPieceCommand,
    VisualizationCommand,
)

from spot64.chess.analysis.exact_lesson_moves import EXACT_MOVE_REASON, exact_lesson_moves
from spot64.chess.analysis.models import EngineAnalysis
from spot64.content.validate import validate_solution_line
from spot64.learning.exercises.sound_moves import sound_moves


class LessonVerificationError(Exception):
    pass


class ExactProofUnavailable(LessonVerificationError):
    """The endgame tables proved this lesson's answers but cannot be read now.

    The lesson is not wrong: it waits for the tables instead of being judged
    by the engine, whose tolerance its proved answers need not meet.
    """


def _verify_accepted_moves(
    spec: LessonSpec, board: chess.Board, moves: list[chess.Move], *, criterion: str
) -> None:
    if not spec.interaction.accepted_moves:
        raise LessonVerificationError("Lesson must define at least one accepted move")
    for accepted_move in spec.interaction.accepted_moves:
        try:
            move = board.parse_san(accepted_move.san)
        except ValueError:
            raise LessonVerificationError(
                f"Accepted move {accepted_move.san} is illegal in the given position"
            ) from None
        if move not in moves:
            raise LessonVerificationError(
                f"Accepted move {accepted_move.san} does not match {criterion}"
            )


def verify_exact_lesson(spec: LessonSpec, board: chess.Board) -> list[chess.Move] | None:
    """Reject contradicted game lessons and return the current exact answers, if known."""
    if spec.source.kind != "player_game":
        return None
    moves = exact_lesson_moves(board)
    if moves is None:
        if any(move.reason == EXACT_MOVE_REASON for move in spec.interaction.accepted_moves):
            raise ExactProofUnavailable("The endgame tables that proved this lesson are missing")
        return None
    _verify_accepted_moves(spec, board, moves, criterion="the best exact endgame result")
    return moves


def verify_lesson(spec: LessonSpec, objective_analysis: EngineAnalysis | None = None) -> None:
    """
    Verify that a LessonSpec adheres to §7.7 rules.
    """
    # 1. FEN validity
    try:
        board = chess.Board(spec.source.fen)
    except ValueError as e:
        raise LessonVerificationError(f"Invalid FEN: {e}")

    if spec.verification.status == "source_verified":
        if spec.source.kind != "external":
            raise LessonVerificationError("Source verification requires an external source")
        if spec.interaction.accepted_moves or spec.mastery is not None:
            raise LessonVerificationError(
                "Source verification cannot claim accepted moves or mastery"
            )
        if any(
            value is not None
            for value in (
                spec.verification.engine,
                spec.verification.engine_binary_digest,
                spec.verification.nodes,
                spec.verification.multipv,
            )
        ):
            raise LessonVerificationError("Source verification cannot claim engine provenance")
        error = validate_solution_line(spec.source.fen, spec.interaction.solution)
        if error is not None:
            raise LessonVerificationError(error)
        if len(spec.interaction.solution) % 2 != 1:
            raise LessonVerificationError("Solution line must end on a solver move")
    elif verify_exact_lesson(spec, board) is None:
        if objective_analysis is None:
            raise LessonVerificationError("Engine verification requires objective analysis")
        if not spec.interaction.accepted_moves:
            raise LessonVerificationError("Lesson must define at least one accepted move")
        try:
            objective_moves = sound_moves(
                board,
                objective_analysis,
                avoid_mate=(
                    spec.diagnosis is not None
                    and spec.diagnosis.primary == "threat_processing.allowed_mate"
                ),
            )
        except ValueError as error:
            raise LessonVerificationError(str(error)) from error
        _verify_accepted_moves(
            spec, board, objective_moves, criterion="an engine-confirmed sound move"
        )

    if spec.source.kind == "player_game" and (spec.diagnosis is None or not spec.diagnosis.primary):
        raise LessonVerificationError("Lesson must retain source FEN and primary diagnosis")

    # 5. Overlay square validity
    for hint in spec.hints:
        for sq in hint.squares:
            if not chess.SQUARE_NAMES.count(sq) and not sq == "":
                raise LessonVerificationError(f"Invalid square {sq} in hint")

        for vis in hint.visualizations:
            _verify_visualization(vis)

    if spec.explanation:
        for vis in spec.explanation.visualizations:
            _verify_visualization(vis)

    if spec.verification.status != "source_verified":
        spec.verification.status = "verified"


def _verify_visualization(vis: VisualizationCommand) -> None:
    squares_to_check = []

    if isinstance(vis, HighlightSquareCommand):
        squares_to_check.append(vis.square)
    elif isinstance(vis, HighlightRegionCommand):
        squares_to_check.extend(vis.squares)
    elif isinstance(vis, HighlightPieceCommand):
        squares_to_check.append(vis.square)
    elif isinstance(vis, DrawArrowCommand):
        squares_to_check.extend([vis.origin, vis.target])
    elif isinstance(vis, DrawAttackMapCommand):
        squares_to_check.append(vis.square)
    elif isinstance(vis, DrawDefenceMapCommand):
        squares_to_check.append(vis.square)
    elif isinstance(vis, ShowGhostPieceCommand):
        squares_to_check.append(vis.square)

    for sq in squares_to_check:
        if not chess.SQUARE_NAMES.count(sq) and not sq == "":
            raise LessonVerificationError(f"Invalid square {sq} in visualization command")
