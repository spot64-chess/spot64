from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import chess
import pytest

from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.evaluation.deep_reference import (
    missed_check_corrected_reference_labels,
    recapture_corrected_reference_labels,
)
from spot64.learning.evidence.composer import compose_candidate_evidence

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/real_games/recorded.json"


def _missed_types(before: chess.Board, move: chess.Move, fast: EngineAnalysis) -> list[Any]:
    san = before.san(move)
    after = before.copy()
    after.push(move)
    return [
        evidence.payload.get("missed_type")
        for evidence in compose_candidate_evidence(
            before_board=before,
            after_board=after,
            history_san=[san],
            initial_fen=before.fen(),
            position_id="regression",
            fast_analysis=fast,
            reply_analysis=EngineAnalysis(raw_result=[]),
            focused_analysis=EngineAnalysis(raw_result=[]),
            mate_source_analysis=None,
            played_move=san,
            swing_cp=587,
            stockfish_swing_cp=587,
        )
    ]


def test_playing_the_recommended_check_is_not_a_missed_check() -> None:
    # recorded:https://lichess.org/ui2g2idg:59 (#316): Black played Qc2+, the
    # fast pass's own first move, and a 587 cp swing still labelled it missed.
    corpus: dict[str, Any] = json.loads(FIXTURE.read_text())
    game = next(game for game in corpus["games"] if game["id"].endswith("ui2g2idg"))
    index = 59
    before = chess.Board()
    for san in game["moves"][:index]:
        before.push_san(san)
    played = before.parse_san(game["moves"][index])
    fast = EngineAnalysis(raw_result=game["fast"][index])
    assert played.uci() == fast.raw_result[0]["pv"][0]
    assert before.gives_check(played)

    assert "check" not in _missed_types(before, played, fast)
    other = next(
        move for move in before.legal_moves if move != played and not before.gives_check(move)
    )
    assert "check" in _missed_types(before, other, fast)


@pytest.mark.parametrize("trust_holdout", [False, True])
@pytest.mark.parametrize("played", ["Qc2+", "Kf6"])
def test_reference_requires_the_recommended_check_to_be_omitted(
    played: str, trust_holdout: bool
) -> None:
    corpus = json.loads(FIXTURE.read_text())
    game = next(game for game in corpus["games"] if game["id"] == "https://lichess.org/ui2g2idg")
    before = chess.Board()
    for san in game["moves"][:59]:
        before.push_san(san)
    assert before.fen() == "1Q6/4ppkp/3p2p1/3Pb3/qP2P3/P2nB2P/4KPP1/8 b - - 2 30"
    source = game["deep_before"]["59"]
    assert game["moves"][59] == "Qc2+"
    assert source[0]["pv"][0] == "a4c2"
    after = before.copy()
    after.push_san(played)
    # The recorded reply is evidence only for the move actually played.
    reply = game["focused"]["59"] if played == "Qc2+" else []
    historical = recapture_corrected_reference_labels(
        before, after, source, reply, played_move=played, trust_holdout=trust_holdout
    )
    corrected = missed_check_corrected_reference_labels(
        before, after, source, reply, played_move=played, trust_holdout=trust_holdout
    )

    code = "threat_processing.missed_check"
    assert code in historical
    assert corrected == (historical - {code} if played == "Qc2+" else historical)
