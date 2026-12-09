"""Saved lessons show stored engine moves in algebraic notation (#251, note 1)."""

from __future__ import annotations

from typing import Any, cast

from chess_lesson_spec import LessonSpec

from spot64.explanations.citations import check_saved_replays
from spot64.learning.evidence.models import Evidence

# White's king on c2 can take the bishop on c3; the game went 34.Qxc3.
BEFORE = "r5k1/2p4p/1p1p2p1/1B1P4/2P2q2/2bQ1b2/2K2P2/1R4R1 w - - 0 34"
AFTER = "r5k1/2p4p/1p1p2p1/1B1P4/2P2q2/2Q2b2/2K2P2/1R4R1 b - - 0 34"
PAYLOAD = {
    "played_move": "Qxc3",
    "best_move": "c2c3",
    "before_fen": BEFORE,
    "after_fen": AFTER,
    "captured_square": "c3",
    "captured_piece": "b",
}


def _lesson(text: str, deterministic_text: str | None = None) -> LessonSpec:
    return LessonSpec.model_validate(
        {
            "schema_version": "0.2.0",
            "lesson_id": "00000000-0000-0000-0000-000000000251",
            "source": {"kind": "player_game", "fen": BEFORE},
            "diagnosis": {
                "primary": "threat_processing.missed_capture",
                "confidence": 1.0,
                "evidence_refs": ["e1"],
            },
            "objective": {"type": "exact_replay", "instruction": "Find a sound move."},
            "interaction": {
                "input": "move",
                "maximum_attempts": 3,
                "accepted_moves": [{"san": "Kxc3", "reason": "Within the engine tolerance"}],
            },
            "verification": {"status": "verified", "engine": "stockfish"},
            "explanation": {"text": text, "deterministic_text": deterministic_text},
        }
    )


def _show(spec: LessonSpec, payload: dict[str, Any] = PAYLOAD) -> LessonSpec:
    evidence = Evidence(
        evidence_id="e1",
        kind="blunder_analysis",
        position_id="p1",
        engine_analysis_id="a1",
        claim="claim",
        payload=payload,
    )
    # A lesson without claims or example lines never reads the database.
    check_saved_replays(spec, cast(Any, None), [evidence], cast(Any, None))
    return spec


def test_a_lesson_saved_with_a_uci_move_shows_the_move_in_algebraic_notation() -> None:
    spec = _show(_lesson("Instead of Qxc3, c2c3 captures the bishop on c3."))
    assert spec.explanation is not None
    assert spec.explanation.text == "Instead of Qxc3, Kxc3 captures the bishop on c3."


def test_the_deterministic_text_is_named_too() -> None:
    text = "Instead of Qxc3, c2c3 captures the bishop on c3."
    spec = _show(_lesson(text, text))
    assert spec.explanation is not None
    assert spec.explanation.deterministic_text == "Instead of Qxc3, Kxc3 captures the bishop on c3."


def test_text_without_the_stored_move_and_moves_that_do_not_replay_stay_as_saved() -> None:
    spec = _show(_lesson("Instead of Qxc3, Kxc3 captures the bishop on c3."))
    assert spec.explanation is not None
    assert spec.explanation.text == "Instead of Qxc3, Kxc3 captures the bishop on c3."
    # c2c4 is not a legal move on the saved position, so the text keeps it.
    spec = _show(_lesson("Instead of Qxc3, c2c4 is better."), {**PAYLOAD, "best_move": "c2c4"})
    assert spec.explanation is not None
    assert spec.explanation.text == "Instead of Qxc3, c2c4 is better."
