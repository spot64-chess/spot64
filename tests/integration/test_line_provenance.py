"""Exercise the stored search links after losing the live adapter's private root."""

from dataclasses import replace
from uuid import UUID

import chess.variant
import pytest
from chess_lesson_spec import ExplanationClaim
from sqlmodel import Session

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.review import stage_position_analysis
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.chess.variants import board_variant
from spot64.explanations.board_lines import (
    BoardLinesError,
    board_lines_grounding,
    build_board_lines_facts,
    stored_legal_lines,
    template_board_claims,
    template_board_explanation,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board
from spot64.explanations.validator import (
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm.contracts import GeneratedExplanation


def _store(session: Session, board: chess.Board, move: str, *, linked: bool = True) -> UUID:
    game = Game(pgn="", headers={"Variant": board_variant(board)})
    position = Position(
        game_id=game.id if linked else None,
        fen=board.fen(),
        side_to_move="w",
        canonical_id=board.epd(),
    )
    search = EngineAnalysis.from_search(
        board, raw_result=[{"pv": ["0000"], "score_cp": 30}, {"pv": [move], "score_cp": 15}]
    )
    search.link_position(position, board_variant(board))
    key = search.id
    session.add_all([game, position, search])
    session.commit()
    session.expunge_all()
    return key


def test_same_legal_move_keeps_separate_roots_searches_and_original_ranks(
    db_session: Session,
) -> None:
    first = chess.Board()
    later = first.copy()
    later.push_san("a3")
    later.push_san("a6")
    assert first.parse_san("e4") == later.parse_san("e4")
    keys = [_store(db_session, board, "e2e4") for board in (first, later, first)]
    contexts = []
    for board, key in zip((first, later, first), keys, strict=True):
        lines = stored_legal_lines(db_session, board, key)
        assert len(lines) == 1 and lines[0].provenance == "available"
        citation = lines[0].citation
        assert citation is not None and citation.analysis_id == str(key)
        assert citation.root_fen == board.fen() and citation.rank == 1
        facts = build_board_lines_facts(board, lines)
        context = board_lines_grounding(facts)
        contexts.append(context)
        claims = template_board_claims(fact_sheet_from_board(facts))
        assert validate_generated_explanation(claims, context).claims[0].line == ("e2e4",)
    assert stored_legal_lines(db_session, later, keys[0]) == []
    assert stored_legal_lines(db_session, chess.variant.AtomicBoard(), keys[0]) == []
    original = contexts[0]
    for mismatch in (
        replace(original, fen=later.fen()),
        replace(original, citations=contexts[2].citations),
    ):
        with pytest.raises(GroundedExplanationValidationError, match="position and search"):
            validate_generated_explanation(claims, mismatch)


def test_saved_search_cannot_be_moved_after_reload(db_session: Session) -> None:
    key = _store(db_session, chess.Board(), "e2e4")
    saved = db_session.get(EngineAnalysis, key)
    assert saved is not None and saved.search_root is None
    with pytest.raises(ValueError, match="Cannot move"):
        stage_position_analysis(Game(pgn=""), chess.STARTING_FEN, saved, {}, {})


def test_wrong_root_cannot_be_staged() -> None:
    board = chess.Board()
    search = EngineAnalysis.from_search(board, raw_result=[{"pv": ["e2e4"], "score_cp": 15}])
    game = Game(pgn="")
    board.push_san("a3")
    board.push_san("a6")
    with pytest.raises(ValueError, match="different position"):
        stage_position_analysis(game, board.fen(), search, {}, {})
    with pytest.raises(ValueError, match="variant"):
        stage_position_analysis(
            Game(pgn="", headers={"Variant": "Atomic"}), chess.STARTING_FEN, search, {}, {}
        )
    assert search.position_id is None


@pytest.mark.parametrize("linked", [True, False])
def test_built_in_board_wording_refuses_a_saved_crazyhouse_drop(
    db_session: Session, linked: bool
) -> None:
    # The line replays under Crazyhouse rules either way; only a linked game
    # gives it a citation. Built-in wording does not cover drops or pockets, so
    # the facts builder refuses the board instead of misreading the drop (#399).
    board = chess.variant.CrazyhouseBoard("4k3/8/8/8/8/8/8/4K3[N] w - - 0 1")
    key = _store(db_session, board, "N@c3", linked=linked)
    (line,) = stored_legal_lines(db_session, board, key)
    assert line.uci == ("N@c3",)
    assert line.provenance == ("available" if linked else "unavailable")
    assert (line.citation is not None) is linked
    with pytest.raises(BoardLinesError, match="does not cover Crazyhouse"):
        build_board_lines_facts(board, [line])


def test_saved_drop_is_validated_with_the_game_rules(db_session: Session) -> None:
    board = chess.variant.CrazyhouseBoard("4k3/8/8/8/8/8/8/4K3[N] w - - 0 1")
    key = _store(db_session, board, "N@c3")
    (line,) = stored_legal_lines(db_session, board, key)
    source = line.citation
    assert source is not None and source.variant == "crazyhouse"
    evidence = Evidence(
        evidence_id="drop",
        kind="engine_line",
        position_id=board.fen(),
        engine_analysis_id=str(key),
        claim="The engine line",
    )
    context = GroundedExplanationContext(
        fen=board.fen(),
        variant=source.variant,
        evidence=(evidence,),
        requested_hint_level=1,
        verified_lines={"drop": (line.uci,)},
        citations={"drop": (source,)},
    )
    claim = ExplanationClaim(
        text="The verified move develops central control.",
        evidence_ref="drop",
        line=line.uci,
        disclosure_level=1,
    )
    generated = GeneratedExplanation(claims=(claim,))
    assert validate_generated_explanation(generated, context).claims[0].line == ("N@c3",)
    wrong = replace(context, citations={"drop": (replace(source, variant="chess"),)})
    with pytest.raises(GroundedExplanationValidationError, match="position and search"):
        validate_generated_explanation(generated, wrong)


@pytest.mark.parametrize("legacy", ["no_game", "unranked"])
def test_unavailable_provenance_keeps_only_builtin_wording_across_reads(
    db_session: Session, legacy: str
) -> None:
    board = chess.Board()
    key = _store(db_session, board, "e2e4", linked=legacy != "no_game")
    if legacy == "unranked":
        saved = db_session.get(EngineAnalysis, key)
        assert saved is not None
        saved.raw_result = saved.raw_result[1]  # type: ignore[assignment]
        db_session.commit()
        db_session.expunge_all()
        assert stored_legal_lines(db_session, chess.variant.AtomicBoard(), key) == []
    for _ in range(2):
        lines = stored_legal_lines(db_session, board, key)
        assert lines[0].provenance == "unavailable" and lines[0].citation is None
        facts = build_board_lines_facts(board, lines)
        explanation = template_board_explanation(facts)
        assert "e4" in explanation.text and not explanation.claims
        with pytest.raises(GroundedExplanationValidationError, match="position and search"):
            validate_generated_explanation(
                template_board_claims(fact_sheet_from_board(facts)), board_lines_grounding(facts)
            )
        db_session.expunge_all()
