"""Attach source-position hints without an engine search."""

from __future__ import annotations

import re

import chess
from chess_lesson_spec import (
    AnimateLineCommand,
    Explanation,
    HighlightPieceCommand,
    Hint,
    LessonSpec,
)

from spot64.chess.analysis.exact_lesson_moves import exact_lesson_moves
from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.insights import GOOD_MOVE, IDEAS, insight_step, position_insight

NO_REASON = "one of the best moves here"
# Lessons made before 0.3.18 keep these two forms: "Look for <idea> with your <piece>."
# and, in the list of moves, "1. Nf3: engine preference".
_OLD_IDEA = re.compile(r"Look for ([a-z ]+) with your ([a-z]+)\.")
_OLD_NO_REASON = re.compile(r": engine preference$", re.MULTILINE)
_OLD_IDEAS = {kind.replace("_", " "): text for kind, text in IDEAS.items()} | {
    "king safety": IDEAS["castling"],
    "engine preference": GOOD_MOVE,
}


def reword_old_hints(spec: LessonSpec) -> None:
    """Say a saved lesson's hints in today's words. Only for a copy that is shown, never saved."""
    for hint in spec.hints:
        old = _OLD_IDEA.fullmatch(hint.text)
        if old is not None and old[1] in _OLD_IDEAS:
            hint.text = _OLD_IDEAS[old[1]].format(piece=old[2])
        else:
            hint.text = _OLD_NO_REASON.sub(f": {NO_REASON}", hint.text)


def fill_lesson_hints(spec: LessonSpec, analysis: EngineAnalysis) -> None:
    if spec.hints:
        return
    board = chess.Board(spec.source.fen)
    accepted = {board.parse_san(move.san).uci() for move in spec.interaction.accepted_moves}
    accepted_lines = [raw for raw in analysis.raw_result if raw.get("pv", [None])[0] in accepted]
    insight = (
        position_insight(board, analysis.model_copy(update={"raw_result": accepted_lines}))
        if accepted_lines
        else None
    )
    if insight is None or not insight.candidates:
        if spec.source.kind != "player_game" or not accepted or exact_lesson_moves(board) is None:
            raise ValueError("No accepted engine line for lesson hints")
        # The tables can prove a move that isn't in any saved engine line.
        san = spec.interaction.accepted_moves[0].san
        move = board.parse_san(san)
        piece = board.piece_at(move.from_square)
        assert piece is not None  # A legal SAN move starts on an occupied square.
        name = chess.piece_name(piece.piece_type)
        spec.hints = [
            Hint(level=1, kind="nudge", text=f"Look for a move with your {name}."),
            Hint(
                level=2,
                kind="idea",
                text=f"Try moving the marked {name}.",
                visualizations=[
                    HighlightPieceCommand(
                        square=chess.square_name(move.from_square),
                        description=f"Consider the {name} on this square",
                    )
                ],
            ),
            Hint(level=3, kind="moves", text=f"One good move is {san}."),
        ]
        return
    for level, kind in ((1, "nudge"), (2, "idea"), (3, "moves")):
        step = insight_step(board, insight, level, accepted_moves=accepted)
        text = (
            step.text
            if step.step != 3
            else "\n".join(
                f"{candidate.number}. {candidate.san}: "
                + (
                    " ".join(
                        f"{'Principle' if reason.tier == 'principle' else 'Tactical'}: "
                        f"{reason.description}"
                        for reason in candidate.reasons
                    )
                    or NO_REASON
                )
                for candidate in insight.candidates
            )
        )
        # Round-trip into the discriminated command types used by LessonSpec.
        spec.hints.append(
            Hint.model_validate(
                {
                    "level": level,
                    "kind": kind,
                    "text": text,
                    "visualizations": [drawing.model_dump() for drawing in step.visualizations],
                }
            )
        )
    if spec.explanation is None:
        fallback = "Review the accepted moves and their engine lines."
        spec.explanation = Explanation(text=fallback, deterministic_text=fallback)
    spec.explanation.visualizations = [
        drawing for hint in spec.hints if hint.level == 3 for drawing in hint.visualizations
    ]
    spec.explanation.visualizations.extend(
        AnimateLineCommand(moves=candidate.line, description=f"{candidate.san}: engine line")
        for candidate in insight.candidates
    )
