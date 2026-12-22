"""A lesson explanation's moves and pieces must hold in a position it describes."""

from __future__ import annotations

import pytest

from spot64.lesson_packs.explanation_check import explanation_problem
from spot64.lesson_packs.schema import line_positions

# Shipped foundations positions, with their answers.
BACK_RANK = "4k2N/1p1nr3/p1RR4/1r2p3/1P1p1p2/2PP4/7P/5K2 w - - 0 1"
MATE_THREAT = "nk4N1/2p4p/8/8/2NP4/q7/P7/K3n3 w - - 0 24"
CHASE = "8/QB1k3b/6p1/8/2p5/P3r3/P5q1/K5R1 b - - 0 24"
TWO_PAWNS = "4k3/6p1/4p3/3n4/p1P1P3/P7/1P3P2/5K2 w - - 0 1"


def shown(fen: str, answers: list[str]) -> list[str]:
    """What a checkpoint position shows: its board, and the board after each answer."""
    return [key for answer in answers for key in line_positions(fen, [answer])]


@pytest.mark.parametrize(
    ("fen", "answers", "text"),
    [
        # The answer, with its mate mark, and pieces of a named side.
        (
            BACK_RANK,
            ["c6c8"],
            "Rc8# closes the back rank. Black’s own rook and knight occupy e7 and d7, "
            "the White knight on h8 covers f7, and nothing can take the rook or block.",
        ),
        # A mark-less move may give check: no mark claims nothing.
        (BACK_RANK, ["c6c8"], "Rc8 closes the back rank."),
        # A threat the other side makes, with the turn passed.
        (MATE_THREAT, ["c4a3"], "Black threatens Qc1#. Nxa3 removes the queen first."),
        # Moves in order, one reply given in words between two of them.
        (
            CHASE,
            ["g2g1"],
            "Qxg1+ takes a rook and makes White answer check. After Kb2, Qf2+ drives the "
            "king back to a1 and Re1# ends the game.",
        ),
        # Numbered moves stay in one sentence, so each follows the one before.
        (CHASE, ["g2g1"], "1... Qxg1+ 2. Kb2 Qf2+ 3. Ka1 Re1# ends the game."),
        (CHASE, ["g2g1"], "1...Qxg1+ 2.Kb2 Qf2+ 3.Ka1 Re1# ends the game."),
        # Pieces before the answer, and a pawn named by its square.
        (
            TWO_PAWNS,
            ["e4d5", "c4d5"],
            "Both White pawns attack d5, but only the pawn on e6 defends it. The a3-pawn "
            "and the White a3-pawn stay home.",
        ),
        # An illegal answer is the engine check's to reject, not this one's.
        (TWO_PAWNS, ["e4e6", "e4d5"], "exd5 takes the knight on d5."),
    ],
)
def test_statements_a_described_position_supports_pass(
    fen: str, answers: list[str], text: str
) -> None:
    assert explanation_problem(shown(fen, answers), text) is None


@pytest.mark.parametrize(
    ("fen", "answers", "text", "reason"),
    [
        (
            BACK_RANK,
            ["c6c8"],
            "Rc7# closes the back rank.",
            "The explanation names Rc7#, but that move is not legal, or does not give that "
            "check or mate, in any position it describes",
        ),
        # A mate is not written as a check.
        (BACK_RANK, ["c6c8"], "Rc8+ closes the back rank.", "names Rc8+"),
        # A move two unnamed plies away is not one the sentence describes.
        (CHASE, ["g2g1"], "Qxg1+ wins a rook, and Re1# ends the game.", "names Re1#"),
        # A move belongs to the sentence that names the move before it.
        (CHASE, ["g2g1"], "Qxg1+ takes a rook. Qf2+ follows.", "names Qf2+"),
        (
            BACK_RANK,
            ["c6c8"],
            "Black’s own bishop on e7 is in the way.",
            "The explanation puts a Black bishop on e7, but no position it describes has one there",
        ),
        (BACK_RANK, ["c6c8"], "White’s rook on e7 is in the way.", "a White rook on e7"),
        (TWO_PAWNS, ["e4d5", "c4d5"], "The b3-pawn defends nothing.", "a pawn on b3"),
    ],
)
def test_a_move_or_piece_no_described_position_supports_is_named(
    fen: str, answers: list[str], text: str, reason: str
) -> None:
    problem = explanation_problem(shown(fen, answers), text)
    assert problem is not None and reason in problem
