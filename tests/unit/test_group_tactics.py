import json
import os
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import chess
import pytest

from spot64.api.review_move import Branch, ReviewComparison, explain_review_comparison
from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import reviewed_tactics, reviewed_theme
from spot64.explanations.board_lines import (
    build_board_lines_facts,
    resolve_board_lines_explanation,
    scored_legal_lines,
)
from spot64.explanations.group_lines import idea_for_group
from spot64.explanations.reviewed_groups import Assessment, assessment
from spot64.explanations.reviewed_voice import reviewed_claim
from spot64.explanations.sentence_evidence import joined_sentence_text

ROOT = Path(__file__).parents[2] / "benchmarks/factor_calibration"
CASES = json.loads((ROOT / "group-tactic-cases.json").read_text())["cases"]
BEFORE = json.loads((ROOT / "group-line-coverage.json").read_text())["groups"]
# The first #228 replay stays as recorded; the review round replays at the fixed head.
AFTER = json.loads((ROOT / "group-line-coverage-228-r2.json").read_text())["groups"]
AFTER_MATCHED, AFTER_SEPARATE = 2_247, 327


def _boards(fen: str, line: list[str]) -> list[chess.Board]:
    board = chess.Board(fen)
    boards = [board.copy()]
    for uci in line:
        board.push_uci(uci)
        boards.append(board.copy())
    return boards


def test_replay_keeps_every_earlier_explanation_and_only_tactic_groups_change() -> None:
    assert [g["positions"] for g in BEFORE] == [g["positions"] for g in AFTER]
    for before, after in zip(BEFORE, AFTER, strict=True):
        assert set(before["matched_position_ids"]) <= set(after["matched_position_ids"])
        if before["group"] not in reviewed_tactics.GROUPS:
            assert before == after
    assert sum(g["matched"] for g in AFTER) == AFTER_MATCHED
    assert sum(g["separate_family_matches"] for g in AFTER) == AFTER_SEPARATE


def test_cases_come_from_several_games_and_include_a_defence_that_works() -> None:
    games = {(n["white"], n["black"], n["date"]) for c in CASES for n in c["book_notes"]}
    assert len(games) >= 4
    assert {c["outcome"] for c in CASES} == {"works", "fails"}
    for case in CASES:
        idea = idea_for_group(chess.Board(case["fen"]), case["pv"], case["group"], case["cp_white"])
        assert idea is not None
        assert idea.explanation() == case["explanation"]
        assert list(idea.line) == case["evidence"] == case["pv"][: len(case["evidence"])]


@pytest.mark.parametrize("case", CASES, ids=lambda case: f"position-{case['position']}")
@pytest.mark.asyncio
async def test_board_and_review_show_the_tactic_with_playable_moves(
    case: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    fen = case["fen"]
    board = chess.Board(fen)
    line = tuple(case["pv"])
    score = case["cp_white"] if board.turn else -case["cp_white"]
    monkeypatch.setenv("SPOT64_COACH_STOCKFISH_PATH", "/recorded/sf11")
    monkeypatch.delenv("SPOT64_LLM_CONFIG", raising=False)
    monkeypatch.setattr(
        reviewed_theme,
        "assessment",
        AsyncMock(return_value=Assessment("assigned", case["cp_white"], group=case["group"])),
    )
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": list(line), "score_cp": score}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    resolved = await resolve_board_lines_explanation(facts)
    wording = resolved.sentence_claims[0]
    lead = wording.claim
    sentences = wording.evidence(fen)
    assert joined_sentence_text(sentences) == lead.text
    assert lead.text == case["explanation"]
    assert lead.line == tuple(case["evidence"])

    branch = Branch(uuid4(), line, score)
    review = await explain_review_comparison(ReviewComparison(fen, uuid4(), branch, None), None)
    assert review.played.explanation.endswith(lead.text)
    assert review.played.sentences[-len(sentences) :] == sentences
    assert joined_sentence_text(review.played.sentences) == review.played.explanation
    assert tuple(step.uci for step in review.played.moves) == lead.line
    for step in review.played.moves:
        move = board.parse_uci(step.uci)
        assert board.san(move) == step.san
        board.push(move)


def test_fork_names_both_targets_and_the_capture_that_follows() -> None:
    # Greco: 15...Ne2+ 16. Kh1 Nxc3 17. Nxc3
    fen = "r3kb2/ppp2r2/4b1p1/3Np3/2Pnp1q1/2Q4N/PP1P1PPP/R1B2RK1 b q - 4 15"
    boards = _boards(fen, ["d4e2", "g1h1", "e2c3", "d5c3"])
    evidence = reviewed_tactics.double_attack(boards, chess.BLACK)
    assert evidence is not None
    assert evidence.ply == 4
    assert "attacks the king and the queen on c3" in evidence.observation
    assert evidence.consequence.endswith("16...Nxc3.")
    assert evidence.recapture == "White takes back with 17. Nxc3."
    line = ["d4e2", "g1h1", "e2c3", "d5c3"]
    idea = idea_for_group(chess.Board(fen), line, 24, -100)
    assert idea is not None
    attack, capture, recapture = reviewed_claim(idea, "line-1").evidence(fen)
    # Both captures are spelled Nxc3. Their producers know which move each means.
    assert capture.detail == "Ne2+ Kh1 Nxc3"
    assert recapture.detail == "Ne2+ Kh1 Nxc3 Nxc3"
    assert [attack.moves, capture.moves, recapture.moves] == [line[:1], line[:3], line]


def test_fork_is_not_a_gain_when_the_line_gives_the_material_back() -> None:
    fen = "r3kb2/ppp2r2/4b1p1/3Np3/2Pnp1q1/2Q4N/PP1P1PPP/R1B2RK1 b q - 4 15"
    kept = _boards(fen, ["d4e2", "g1h1", "e2c3", "d5c3", "e6c4"])
    assert reviewed_tactics.double_attack(kept, chess.BLACK) is not None
    # 17...Qxg2+ 18. Kxg2 hands the queen back on a displayed ply.
    returned = _boards(fen, ["d4e2", "g1h1", "e2c3", "d5c3", "g4g2", "h1g2"])
    assert reviewed_tactics.double_attack(returned, chess.BLACK) is None


def test_exchange_and_trade_are_not_failed_double_attacks() -> None:
    # 26. Qe6+ checks and attacks the queen, which simply takes back: a trade.
    fen = "r5k1/p3q1pp/1p1p1rb1/2pPp1P1/4P1QP/2PB1P2/P1P3K1/1R2R3 w - - 1 26"
    boards = _boards(fen, ["g4e6", "e7e6"])
    assert reviewed_tactics.double_attack(boards, chess.BLACK) is None


def test_loose_piece_is_not_a_recapture() -> None:
    # After 1...Nxe4 2. Bxe4 White only takes back, so no loose-piece reading.
    fen = "rnbqkb1r/pppp1ppp/5n2/4p3/2B1P3/3P4/PPP2PPP/RNBQK1NR b KQkq - 0 3"
    boards = _boards(fen, ["f6e4", "d3e4"])
    assert reviewed_tactics.loose_piece(boards, chess.WHITE) is None


def test_ordinary_explanation_stays_for_groups_without_tactics_and_for_small_scores() -> None:
    case = CASES[0]
    board = chess.Board(case["fen"])
    assert reviewed_tactics.find(17, _boards(case["fen"], case["pv"]), case["cp_white"]) is None
    assert idea_for_group(board, case["pv"], case["group"], 40) is None


@pytest.mark.asyncio
async def test_live_stockfish_assigns_each_case_to_its_group_and_keeps_the_reading() -> None:
    binary = os.environ.get("SPOT64_COACH_STOCKFISH_PATH")
    if not binary:
        pytest.skip("Set SPOT64_COACH_STOCKFISH_PATH to check the cases against Stockfish 11")
    for case in CASES:
        board = chess.Board(case["fen"])
        result = await assessment(binary, board)
        assert result.group == case["group"], (case["position"], result)
        assert result.score_cp_white is not None
        idea = idea_for_group(board, result.line, result.group, result.score_cp_white)
        assert idea is not None, (case["position"], result.line)


def _text(fen: str, line: str, group: int, cp_white: int) -> str | None:
    idea = idea_for_group(chess.Board(fen), line.split(), group, cp_white)
    return idea.explanation() if idea else None


def test_discovered_check_says_must_only_when_one_reply_is_legal() -> None:
    # PR #289 review: after 32. Nb7+ Black has seven legal replies.
    fen = "b2qrr2/4knpp/p7/2N1p3/1BPb2PP/1P3B2/P3Q1K1/3R1R2 b - - 2 31"
    line = "a6a5 c5b7 a5b4 b7d8 a8f3 e2f3 f7d8 f3d5 f8f6 d1e1 d8e6 d5b7"
    text = _text(fen, line, 12, 723)
    assert text is not None
    assert "Black answers the check with 32...axb4" in text
    assert "must" not in text


def test_loose_piece_is_true_on_the_board_the_text_names() -> None:
    # PR #289 review: the rook was on d1, not f1, on the shown board.
    fen = "5k2/p4pp1/1q5p/4PN1n/1p5Q/1PP4P/1P2R1PK/3r4 w - - 1 39"
    line = "h4h5 b6g1 h2g3 d1d3 g3h4 g1c1 h5g4 c1g5 g4g5 h6g5 h4g5 b4c3"
    text = _text(fen, line, 12, 548)
    assert text is not None and text.startswith("Black’s knight on h5 has no defender.")
    # The queen on h8 guards d8 on the shown board; 31...Kg8 cuts it off.
    fen = "3r3q/pp6/2p2kp1/4Nb2/6p1/1P1PQ3/1P1K1P1P/4R3 w - - 1 29"
    line = "e5g4 f5g4 e3e5 f6f7 e5e7 f7g8 e7d8 g8h7 e1e7 h8g7 e7g7 h7g7"
    text = _text(fen, line, 12, 1426)
    assert text is not None
    assert text.startswith("After 31...Kg8, Black’s rook on d8 has no defender.")


def test_gain_counts_from_the_shown_board() -> None:
    # PR #289 review: a queen trade earlier in the line is not a won piece later.
    fen = "5rk1/2p2ppp/1q3n2/1pb1N1Q1/3p2P1/1B1P3P/1PP2P2/R5K1 b - - 0 22"
    line = "c5e7 g5f5 b6b7 g4g5 g7g6 g5f6 g6f5 f6e7 f8c8 b3f7 g8g7 e7e8q"
    assert _text(fen, line, 12, 272) is None
    fen = "5r1k/1p4pp/pNp3q1/2Pp4/3Q1n2/5p1b/PP1B1P1P/6RK w - - 6 29"
    line = "g1g6 h3g2 g6g2 f3g2 h1g1 f4e2 g1g2 e2d4 d2c3 d4e6 b6d7 f8f5"
    assert _text(fen, line, 12, -536) is None


def test_defence_that_works_is_not_a_trade() -> None:
    # PR #289 review: 24. Qxg5+ hxg5 trades queens.
    fen = "r2k3r/pb1p1qp1/1pn1P2p/1B3p2/5N2/8/PP1Q1P1P/R3R1K1 b - - 0 21"
    line = "f7e7 a1d1 d7d5 f4g6 e7g5 d2g5 h6g5 d1d5 d8e8 g6h8 a8d8 d5f5"
    assert _text(fen, line, 24, 938) is None
