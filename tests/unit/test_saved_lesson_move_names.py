"""Saved lessons show stored engine moves in algebraic notation (#251, note 1)."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import Mock
from uuid import uuid4

import chess
import pytest
from chess_lesson_spec import LessonSpec
from sqlmodel import Session

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.explanations import citations
from spot64.explanations.citations import LineCitation, SavedLessonSources, check_saved_replays
from spot64.explanations.sentence_evidence import SentenceEvidence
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


def _lesson(
    text: str,
    deterministic_text: str | None = None,
    *,
    fen: str = BEFORE,
    code: str = "threat_processing.missed_capture",
    move: str = "Kxc3",
) -> LessonSpec:
    return LessonSpec.model_validate(
        {
            "schema_version": "0.2.0",
            "lesson_id": "00000000-0000-0000-0000-000000000251",
            "source": {"kind": "player_game", "fen": fen},
            "diagnosis": {
                "primary": code,
                "confidence": 1.0,
                "evidence_refs": ["e1"],
            },
            "objective": {"type": "exact_replay", "instruction": "Find a sound move."},
            "interaction": {
                "input": "move",
                "maximum_attempts": 3,
                "accepted_moves": [{"san": move, "reason": "Within the engine tolerance"}],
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
    opportunity = PersistedLessonOpportunity(
        game_id=uuid4(), source_position_id=uuid4(), lesson_spec=spec.model_dump(mode="json")
    )
    check_saved_replays(spec, opportunity, [evidence], cast(Any, None))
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


@pytest.mark.parametrize(
    ("count", "rook_square", "kind"),
    [("two", "g8", "line"), ("three", "g8", "line"), ("two", "h8", "unavailable")],
)
def test_saved_fork_wording_keeps_its_board_evidence(
    monkeypatch: pytest.MonkeyPatch, count: str, rook_square: str, kind: str
) -> None:
    fen = "4k1rr/3q4/P2p1p2/2pNp3/1P2P2n/2NP2P1/2P2P2/1R3RK1 w - - 1 28"
    board = chess.Board(fen)
    board.push_san("bxc5")
    text = (
        f"Playing Nxf6+ forks {count} pieces on f6: it attacks queen on d7, king on e8, "
        f"rook on {rook_square}, but you played bxc5 instead."
    )
    spec = _lesson(text, text, fen=fen, code="tactics.fork.knight", move="Nxf6+")
    evidence = Evidence(
        evidence_id="e1",
        kind="missed_tactic",
        position_id="p1",
        engine_analysis_id="a1",
        claim="Missed knight fork",
        payload={
            "before_fen": fen,
            "after_fen": board.fen(),
            "played_move": "bxc5",
            "best_move": "d5f6",
            "fork_square": "f6",
            "targets": [
                {"piece": "q", "square": "d7"},
                {"piece": "k", "square": "e8"},
                {"piece": "r", "square": "g8"},
            ],
        },
    )
    source = LineCitation(fen, "fast", ("d5f6",), analysis_field="fast_analysis_id")
    sources = SavedLessonSources((source,), (source,))
    monkeypatch.setattr(citations, "saved_lesson_citations", lambda *args: sources)
    game = Game(pgn="")
    session = Mock(spec=Session)
    session.get.return_value = game
    opportunity = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=uuid4(),
        lesson_spec=spec.model_dump(mode="json"),
    )

    sentences: list[SentenceEvidence] = []
    check_saved_replays(spec, opportunity, [evidence], session, sentences=sentences)

    assert spec.explanation is not None and spec.explanation.text == text
    (sentence,) = sentences
    assert sentence.text == text
    assert sentence.kind == kind
    assert sentence.moves == (["d5f6"] if kind == "line" else [])
