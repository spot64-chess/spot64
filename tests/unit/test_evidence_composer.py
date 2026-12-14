from __future__ import annotations

import chess
import pytest

from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.evidence.composer import (
    _opening_payload,
    compose_candidate_evidence,
    threshold_swing_cp,
)


def test_opening_payload_counts_a_minor_piece_across_squares() -> None:
    payload = _opening_payload(
        ["Nf3", "a6", "Ng1", "a5", "Nf3", "h6", "Ng1", "h5"],
        chess.WHITE,
        None,
    )

    assert payload == {
        "issue": "delayed_development",
        "tempo_loss": 2.0,
        "pawn_moves": 0,
        "repeated_piece_moves": 3,
        "minor_pieces_developed": 1,
    }


@pytest.mark.parametrize(
    ("fen", "fast_line", "tactic"),
    [
        pytest.param(
            "1q3k2/8/8/4N3/8/8/8/K7 w - - 0 1",
            ["e5d7", "f8e8", "d7b8"],
            "knight_fork",
            id="knight-fork",
        ),
        pytest.param(
            "4k3/4n3/8/8/8/8/8/KR6 w - - 0 1",
            ["b1e1"],
            "pin",
            id="pin",
        ),
        pytest.param(
            "1n1r1n1k/8/8/4N3/8/8/8/K7 w - - 0 1",
            ["e5d7"],
            "overloaded_defender",
            id="overloaded-defender",
        ),
    ],
)
def test_only_an_unplayed_recommended_tactic_is_missed(
    fen: str, fast_line: list[str], tactic: str
) -> None:
    before = chess.Board(fen)
    recommended = before.san(chess.Move.from_uci(fast_line[0]))

    def missed_tactics(played: str) -> set[str]:
        after = before.copy()
        after.push_san(played)
        return {
            item.payload["tactic_type"]
            for item in compose_candidate_evidence(
                before_board=before,
                after_board=after,
                history_san=[played],
                initial_fen=fen,
                position_id="regression",
                fast_analysis=EngineAnalysis(raw_result=[{"pv": fast_line, "score_cp": 200}]),
                reply_analysis=EngineAnalysis(raw_result=[]),
                focused_analysis=EngineAnalysis(raw_result=[]),
                mate_source_analysis=None,
                played_move=played,
                swing_cp=200,
                stockfish_swing_cp=200,
            )
            if item.kind == "missed_tactic"
        }

    assert tactic in missed_tactics("Ka2")
    assert not missed_tactics(recommended)


@pytest.mark.parametrize(
    ("swing_cp", "stockfish_swing_cp", "missed"),
    [(199, 199, False), (200, 200, True), (398, 199, False), (400, 200, True)],
)
def test_the_swing_thresholds_use_stockfish_s_scale(
    swing_cp: int, stockfish_swing_cp: int, missed: bool
) -> None:
    # An engine whose centipawns are twice Stockfish's (score_scale 2) loses 400
    # of them for 200 of Stockfish's; the 200 cp threshold reads that (#430).
    fen = "1q3k2/8/8/4N3/8/8/8/K7 w - - 0 1"
    before = chess.Board(fen)
    after = before.copy()
    after.push_san("Ka2")
    evidence = compose_candidate_evidence(
        before_board=before,
        after_board=after,
        history_san=["Ka2"],
        initial_fen=fen,
        position_id="regression",
        fast_analysis=EngineAnalysis(
            raw_result=[{"pv": ["e5d7", "f8e8", "d7b8"], "score_cp": 200}]
        ),
        reply_analysis=EngineAnalysis(raw_result=[]),
        focused_analysis=EngineAnalysis(raw_result=[]),
        mate_source_analysis=None,
        played_move="Ka2",
        swing_cp=swing_cp,
        stockfish_swing_cp=stockfish_swing_cp,
    )

    assert any(item.kind == "missed_tactic" for item in evidence) is missed
    record = next(item.payload for item in evidence if item.kind == "engine_analysis")
    # The recorded swing stays in the engine's own centipawns; the Stockfish
    # value is stored only when it differs, so payloads at scale 1 are unchanged.
    assert record["swing_cp"] == swing_cp
    assert threshold_swing_cp(record) == stockfish_swing_cp
    assert ("stockfish_swing_cp" in record) is (swing_cp != stockfish_swing_cp)
