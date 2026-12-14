"""Key-moment templates name moves as players write them and avoid engine jargon (#43)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.templates import provider
from spot64.learning.evidence.composer import compose_candidate_evidence, knight_fork_targets
from spot64.learning.evidence.models import Evidence
from spot64.learning.exercises.sound_moves import sound_moves

# 1.e4 d5: White can take on d5.
BEFORE = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2"
# 1.e4 d5 2.Nf3: Black can take on e4.
AFTER = "rnbqkbnr/ppp1pppp/8/3p4/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"
UCI = re.compile(r"\b[a-h][1-8][a-h][1-8][qrbn]?\b")
JARGON = ("principal line", "net of exchanges", "incoming threat")


def _payload(**fields: Any) -> dict[str, Any]:
    return {"played_move": "Nf3", "before_fen": BEFORE, "after_fen": AFTER, **fields}


async def _explain(
    code: str, payload: dict[str, Any], accepted: list[chess.Move] | None = None
) -> str:
    evidence = Evidence(
        evidence_id="e1",
        kind="motif",
        position_id="p1",
        engine_analysis_id="a1",
        claim="claim",
        payload=payload,
    )
    diagnosis = Diagnosis(primary=code, confidence=1, evidence_refs=["e1"])
    explanation = await provider.TemplateExplanationProvider().explain(
        diagnosis, [evidence], accepted_moves=accepted
    )
    return explanation.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "fields", "expected"),
    [
        (
            "threat_processing.missed_capture",
            {"best_move": "e4d5", "captured_square": "d5", "captured_piece": "p"},
            "Instead of Nf3, exd5 captures the pawn on d5.",
        ),
        (
            "threat_processing.missed_check",
            {"best_move": "f1b5"},
            "You played Nf3. Look for Bb5+ instead",
        ),
        (
            "threat_processing.missed_direct_threat",
            {"threat_move": "d5e4", "threatened_square": "e4", "threatened_piece": "P"},
            "your opponent can play dxe4 to capture your pawn on e4.",
        ),
    ],
)
async def test_trusted_templates_name_moves_in_algebraic_notation(
    code: str, fields: dict[str, Any], expected: str
) -> None:
    text = await _explain(code, _payload(**fields))
    assert expected in text
    assert UCI.search(text) is None


@pytest.mark.asyncio
async def test_older_evidence_with_algebraic_moves_is_shown_as_stored() -> None:
    fields = {"best_move": "exd5", "captured_square": "d5", "captured_piece": "p"}
    text = await _explain("threat_processing.missed_capture", _payload(**fields))
    assert text == "Instead of Nf3, exd5 captures the pawn on d5."
    no_board = {k: v for k, v in _payload(**fields).items() if k != "before_fen"}
    assert "exd5" in await _explain("threat_processing.missed_capture", no_board)


@pytest.mark.parametrize(
    ("code", "fields", "expected"),
    [
        (
            "tactics.pin",
            {"pinning_move": "f1b5", "pinned_square": "d7", "pinned_piece": "p"},
            "Bb5",
        ),
        (
            "tactics.overloaded_defender",
            {
                "defender_square": "d8",
                "defender_piece": "q",
                "defended_targets": [{"piece": "p", "square": "d5"}],
            },
            "Your queen on d8 has too much to defend: pawn on d5. After Nf3,",
        ),
        (
            "positional.king_safety_neglect",
            {"incoming_threat": "d5e4"},
            "After Nf3, your opponent's best line starts with dxe4, which exposes your king.",
        ),
    ],
)
def test_other_templates_avoid_engine_notation_and_jargon(
    code: str, fields: dict[str, Any], expected: str
) -> None:
    text = provider._TEMPLATES[code](_payload(**fields), code)
    assert expected in text
    assert UCI.search(text) is None
    assert not any(word in text for word in JARGON)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("top_ranks", "expected"),
    [
        ("4k2r/3q4/P2p1p2/2pNp3", "forks two pieces on f6: it attacks queen on d7, king on e8"),
        (
            "4k1rr/3q4/P2p1p2/2pNp3",
            "forks three pieces on f6: it attacks queen on d7, king on e8, rook on g8",
        ),
        (
            "4k1rr/3q4/P2p1p2/2pNp2r",
            "forks four pieces on f6: it attacks rook on h5, queen on d7, king on e8, rook on g8",
        ),
        (
            "4k1rr/3q3b/P2p1p2/2pNp2r",
            "makes a fork on f6: it attacks rook on h5, queen on d7, bishop on h7, "
            "king on e8, rook on g8",
        ),
    ],
)
async def test_knight_fork_template_names_the_targets_it_counts(
    top_ranks: str, expected: str
) -> None:
    board = chess.Board(f"{top_ranks}/1P2P2n/2NP2P1/2P2P2/1R3RK1 w - - 1 28")
    best = chess.Move.from_uci("d5f6")
    targets = knight_fork_targets(board, best)
    text = await _explain(
        "tactics.fork.knight",
        _payload(
            before_fen=board.fen(),
            played_move="bxc5",
            best_move=best.uci(),
            fork_square="f6",
            targets=targets,
        ),
    )
    assert text == f"Playing Nxf6+ {expected}, but you played bxc5 instead."


@pytest.mark.asyncio
async def test_a_won_piece_names_the_better_move_from_the_stored_engine_line() -> None:
    # #43: what the move loses, how, and what was better.
    fields = {"threat_move": "d5e4", "threatened_square": "e4", "threatened_piece": "P"}
    code = "threat_processing.missed_direct_threat"
    exd5 = [chess.Move.from_uci("e4d5")]
    text = await _explain(code, _payload(fast_line=["e4d5", "d8d5"], **fields), exd5)
    assert text.endswith("to capture your pawn on e4. A better move was exd5.")
    # No better move is named when the engine line is the played move, is not
    # legal before it, or is missing, or when the retry's accepted moves are unknown.
    for line in (["g1f3"], ["e2e4"], []):
        text = await _explain(code, _payload(fast_line=line, **fields), exd5)
        assert "better move" not in text
    assert "better move" not in await _explain(code, _payload(fast_line=["e4d5"], **fields))


def test_a_hanging_piece_names_the_better_move() -> None:
    # 1.e4 d5 2.Bc4?? dxc4 wins the bishop; the stored line starts with exd5.
    before = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2"
    after = "rnbqkbnr/ppp1pppp/8/3p4/2B1P3/8/PPPP1PPP/RNBQK1NR b KQkq - 1 2"
    payload = {
        "played_move": "Bc4",
        "before_fen": before,
        "after_fen": after,
        "hanging_square": "c4",
        "hanging_piece": "B",
        "proving_line": ["d5c4"],
        "fast_line": ["e4d5"],
        provider.ACCEPTED_MOVES_FIELD: frozenset({"e4d5"}),
    }
    code = "board_awareness.hanging_piece"
    text = provider._TEMPLATES[code](payload, code)
    assert "your bishop on c4 and come out ahead after the captures. A better move was exd5." in (
        text
    )


@pytest.mark.asyncio
async def test_an_allowed_mate_names_a_move_that_avoids_it() -> None:
    from tests.unit.test_allowed_mate import CASES, CODE, evidence_for

    for case in CASES[:3]:
        board, evidence = evidence_for(case)
        proof = next(e for e in evidence if e.payload.get("blunder_type") == "allowed_mate")
        accepted = sound_moves(board, EngineAnalysis(raw_result=case["source"]), avoid_mate=True)
        payload = {
            **proof.payload,
            provider.ACCEPTED_MOVES_FIELD: frozenset(move.uci() for move in accepted),
        }
        text = provider._TEMPLATES[CODE](payload, CODE)
        better = board.san(chess.Move.from_uci(case["mate_source"][0]["pv"][0]))
        assert text.endswith(f"A better move was {better}.")
        assert "keeps your king safe" not in text
        # The named move does not allow the mate the played move allows.
        assert better in {board.san(move) for move in accepted}


RECORDED = Path(__file__).resolve().parents[1] / "fixtures/real_games/fresh80_recorded.json"


@pytest.mark.asyncio
async def test_the_better_move_is_one_the_retry_accepts() -> None:
    # Review of #287: lichess uhzv1c29, ply 33 (17.Qd2). The 10,000-node line
    # starts with Ng5; the deep source search accepts only b4 on the retry.
    games = json.loads(RECORDED.read_text())["games"]
    game = next(game for game in games if game["id"].endswith("uhzv1c29"))
    index = 32
    before = chess.Board()
    for san in game["moves"][:index]:
        before.push_san(san)
    after = before.copy()
    after.push_san(game["moves"][index])
    evidence = compose_candidate_evidence(
        before_board=before,
        after_board=after,
        history_san=game["moves"][: index + 1],
        initial_fen=None,
        position_id="uhzv1c29-33",
        fast_analysis=EngineAnalysis(raw_result=game["fast"][index]),
        reply_analysis=EngineAnalysis(raw_result=game["fast"][index + 1]),
        focused_analysis=EngineAnalysis(raw_result=game["focused"][str(index + 1)]),
        mate_source_analysis=None,
        played_move="Qd2",
        swing_cp=300,
        stockfish_swing_cp=300,
    )
    proof = next(e for e in evidence if e.payload.get("blunder_type") == "missed_direct_threat")
    assert proof.payload["fast_line"][0] == before.parse_san("Ng5").uci()
    accepted = sound_moves(before, EngineAnalysis(raw_result=game["deep_before"][str(index)]))
    assert [before.san(move) for move in accepted] == ["b4"]

    code = "threat_processing.missed_direct_threat"
    text = await _explain(code, dict(proof.payload), accepted)
    assert "Ng5" not in text
    assert "better move" not in text
    # When the fast line's first move is accepted, it is named.
    with_ng5 = await _explain(code, dict(proof.payload), [*accepted, before.parse_san("Ng5")])
    assert with_ng5.endswith("A better move was Ng5.")
