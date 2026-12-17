from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import chess
import pytest
from chess_lesson_spec import ExplanationClaim
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import spot64.chess.analysis.jobs as jobs
import spot64.learning.tolerance as policy
from spot64.api.review_move import (
    Branch,
    ReviewComparison,
    explain_review_comparison,
    review_comparison,
)
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.analysis.review import stage_game_review
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import LessonAttempt, StudySession
from spot64.explanations import reviewed_groups, reviewed_theme
from spot64.explanations.assembly import ExplanationOutcome
from spot64.explanations.weak_squares import WeakSquare
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES
from spot64.learning.evidence.composer import DIAGNOSIS_RULE_VERSION
from spot64.learning.evidence.models import Evidence
from spot64.learning.plugins.registry import PluginRegistry
from spot64.learning.profiling.models import ProfileObservation, SkillState
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation, LLMProviderError
from spot64.providers.stockfish.pool import PoolBoundAdapter


def _register(client: TestClient, name: str = "review-owner") -> dict[str, str]:
    player = client.post("/v1/players", json={"id": name})
    assert player.status_code == 200
    return {"Authorization": f"Bearer {player.json()['access_token']}"}


def _stage(session: Session, game: Game, evaluations: list[EngineAnalysis]) -> list[GameMoveReview]:
    session.add(game)
    positions = {}
    analyses = {}
    rows = stage_game_review(game, evaluations, positions, analyses, set())
    session.add_all(positions.values())
    session.add_all(analyses.values())
    session.add_all(rows)
    session.commit()
    return rows


_LIPSCHUETZ_FEN = "rnb1k2r/pp3ppp/8/3pP3/1b1P3q/8/P1P1KQPP/R1B2BNR b kq - 4 10"


@pytest.fixture
def lipschuetz_assessment(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    monkeypatch.delenv("SPOT64_LLM_CONFIG", raising=False)
    monkeypatch.setenv("SPOT64_COACH_STOCKFISH_PATH", "/recorded/sf11")
    assessment = AsyncMock(return_value=reviewed_groups.Assessment("assigned", -188, group=25))
    monkeypatch.setattr(reviewed_theme, "assessment", assessment)
    return assessment


@pytest.mark.asyncio
@pytest.mark.parametrize("stall_on", [1, 2], ids=["played-times-out", "preferred-times-out"])
async def test_supported_review_branches_share_one_narrator_deadline(
    monkeypatch: pytest.MonkeyPatch, lipschuetz_assessment: AsyncMock, stall_on: int
) -> None:
    comparison = ReviewComparison(
        _LIPSCHUETZ_FEN,
        uuid4(),
        Branch(uuid4(), ("h4f2", "e2f2", "b4c3"), 124),
        Branch(uuid4(), ("h4e4", "e2d1"), 188),
    )
    # The shared budget is far longer than any machine needs for the rest of the
    # review, and the stalled call moves the loop clock past it, so which call
    # runs out of time never depends on how fast the machine is.
    budget = 60.0
    monkeypatch.setenv("SPOT64_LOCAL_LLM_TIMEOUT_SECONDS", str(budget))
    template = await explain_review_comparison(comparison, None)
    assert template.preferred is not None
    assert "attacks the rook on a1" in template.played.explanation
    assert "checks the king on e2" in template.preferred.explanation
    assert (
        template.played.outcome == template.preferred.outcome == ExplanationOutcome("not_attempted")
    )
    lipschuetz_assessment.reset_mock()
    searches_before_dispatch = []
    loop = asyncio.get_running_loop()
    real_time = loop.time
    skipped = 0.0
    monkeypatch.setattr(loop, "time", lambda: real_time() + skipped)

    async def generate(request: ExplanationRequest) -> GeneratedExplanation:
        nonlocal skipped
        searches_before_dispatch.append(lipschuetz_assessment.await_count)
        if len(searches_before_dispatch) >= stall_on:
            # The deadline was set before this call started, so moving the clock by
            # the whole budget always passes it. Keep the hang guard two seconds out.
            skipped += budget
            guard.reschedule(loop.time() + 2)
            await asyncio.Event().wait()
        return GeneratedExplanation(
            claims=(
                ExplanationClaim(
                    text=request.claim_text_choices[0],
                    evidence_ref="idea",
                    line=(),
                    disclosure_level=1,
                ),
            )
        )

    provider = AsyncMock()
    provider.model_identity = "ollama/test-narrator"
    provider.generate.side_effect = generate
    guard = asyncio.timeout(2)
    async with guard:
        result = await explain_review_comparison(comparison, provider)
    assert provider.generate.await_count == stall_on
    assert searches_before_dispatch == [1] * stall_on
    assert result.preferred is not None
    timeout = ExplanationOutcome("timeout", provider.model_identity)
    assert result.preferred.outcome == timeout
    assert result.preferred.explanation == template.preferred.explanation
    assert result.preferred.moves == template.preferred.moves
    assert result.preferred.analysis_id == template.preferred.analysis_id
    if stall_on == 1:
        assert result.played.outcome == timeout
        assert result.played.explanation == template.played.explanation
        assert result.played.moves == template.played.moves
        assert result.played.analysis_id == template.played.analysis_id
    else:
        assert result.played.outcome == ExplanationOutcome("accepted", provider.model_identity)
        assert result.played.analysis_id == template.played.analysis_id
        assert result.played.moves == template.played.moves
        assert "White’s king takes back. Follow Black’s bishop" in result.played.explanation
        assert "attacks the rook on a1" in result.played.explanation
        first, reply, follow, entry, cover = result.played.sentences
        assert [s.moves for s in (first, reply, entry, cover)] == [
            ["h4f2"],
            ["h4f2", "e2f2"],
            ["h4f2", "e2f2", "b4c3"],
            ["h4f2", "e2f2", "b4c3"],
        ]
        # The piece on its origin and the weak entry square hold just before the entry
        # move, after the two plies that come first in this line.
        assert follow.kind == "line" and follow.moves == ["h4f2", "e2f2"]
        assert follow.detail is not None and follow.detail != follow.text
        assert " ".join(s.text for s in result.played.sentences) == result.played.explanation


@pytest.mark.asyncio
async def test_review_branch_failures_preserve_individual_template_wording(
    lipschuetz_assessment: AsyncMock,
) -> None:
    comparison = ReviewComparison(
        _LIPSCHUETZ_FEN,
        uuid4(),
        Branch(uuid4(), ("h4f2", "e2f2", "b4c3"), 124),
        Branch(uuid4(), ("h4e4", "e2d1"), 188),
    )
    template = await explain_review_comparison(comparison, None)
    provider = AsyncMock()
    provider.model_identity = "ollama/test-narrator"
    provider.generate.side_effect = [
        GeneratedExplanation(
            claims=(
                ExplanationClaim(
                    text="Unverified prose.", evidence_ref="idea", line=(), disclosure_level=1
                ),
            ),
        ),
        LLMProviderError("Model unavailable"),
    ]

    result = await explain_review_comparison(comparison, provider)

    assert result.preferred is not None and template.preferred is not None
    assert result.played.explanation == template.played.explanation
    assert result.played.outcome == ExplanationOutcome(
        "rejected", provider.model_identity, "unsupported_claim"
    )
    assert result.preferred.explanation == template.preferred.explanation
    assert result.preferred.outcome == ExplanationOutcome("provider_error", provider.model_identity)


@pytest.mark.parametrize("broken_config", [False, True], ids=["no-model", "broken-config"])
def test_explain_historical_black_move_uses_only_the_referenced_branches(
    client: TestClient,
    db_session: Session,
    lipschuetz_assessment: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    broken_config: bool,
) -> None:
    if broken_config:
        config = tmp_path / "narrator.toml"
        config.write_text("[llm\n", encoding="utf-8")
        monkeypatch.setenv("SPOT64_LLM_CONFIG", str(config))
    # Lipschuetz–Weiss, before the played 10...Qxf2+. The engine preferred 10...Qe4+.
    fen = _LIPSCHUETZ_FEN
    auth = _register(client)
    game = Game(
        pgn="",
        headers={"FEN": fen},
        moves=["h4f2"],
        owner_color="black",
        owner_player_id="review-owner",
    )
    before = EngineAnalysis(
        raw_result=[
            {"score_cp": 999, "pv": ["h4f2", "0000"]},
            {"score_cp": 188, "pv": ["h4e4", "e2d1"]},
            {"score_cp": 100, "pv": ["b4c3"]},
        ]
    )
    after = EngineAnalysis(raw_result=[{"score_cp": -124, "pv": ["e2f2", "b4c3"]}])
    (row,) = _stage(db_session, game, [before, after])
    db_session.add(
        EngineAnalysis(
            position_id=row.source_position_id, raw_result=[{"score_cp": 650, "pv": ["h4f2"]}]
        )
    )
    db_session.commit()
    endpoint = f"/v1/games/{game.id}/review/1/explanation"
    assert client.post(endpoint, headers=_register(client, "other-owner")).status_code == 404
    response = client.post(endpoint, headers=auth)
    assert response.status_code == 200
    lipschuetz_assessment.assert_awaited_once_with("/recorded/sf11", chess.Board(fen))
    explanation = response.json()
    assert explanation["source_fen"] == fen and explanation["review_id"] == str(row.id)
    assert explanation["played"]["analysis_id"] == str(after.id)
    assert explanation["preferred"]["analysis_id"] == str(before.id)
    assert "takes the queen on f2" in explanation["played"]["explanation"]
    assert "White’s king takes back." in explanation["played"]["explanation"]
    assert "attacks the rook on a1" in explanation["played"]["explanation"]
    assert "checks the king on e2" in explanation["preferred"]["explanation"]
    assert [step["uci"] for step in explanation["played"]["moves"]] == ["h4f2", "e2f2", "b4c3"]
    assert [step["uci"] for step in explanation["preferred"]["moves"]] == ["h4e4"]
    for branch, prefixes in (
        (
            "played",
            [["h4f2"], ["h4f2", "e2f2"], ["h4f2", "e2f2", "b4c3"], ["h4f2", "e2f2", "b4c3"]],
        ),
        ("preferred", [["h4e4"], ["h4e4"]]),
    ):
        reading = explanation[branch]
        sentences = reading["sentences"]
        assert " ".join(s["text"] for s in sentences) == reading["explanation"]
        assert [s["moves"] for s in sentences] == prefixes
        for sentence in sentences:
            assert sentence["kind"] == "line"
            assert sentence["origin_fen"] == fen  # Even when playing the after-search.
            assert reading["analysis_id"] not in sentence["detail"]
        assert explanation[branch]["outcome"] == {
            "kind": "not_attempted",
            "model": None,
            "reason": None,
        }
        board = chess.Board(fen)
        for step in explanation[branch]["moves"]:
            assert board.san(board.parse_uci(step["uci"])) == step["san"]
            board.push_uci(step["uci"])
    # A different legal move from a newer analysis is never substituted for the
    # missing evidence, even when it is legal here.
    row.after_analysis_id = before.id
    db_session.add(row)
    db_session.commit()
    assert client.post(endpoint, headers=auth).json() is None


@pytest.mark.parametrize("same_search", [True, False], ids=["same-search", "reached-position"])
@pytest.mark.parametrize(
    ("fen", "moves", "owner", "alternative", "reply", "termination"),
    [
        (
            "7k/8/8/8/8/8/P5K1/R7 w - - 149 80",
            ["g2h2"],
            "white",
            "a2a3",
            "h8h7",
            "seventyfive_moves",
        ),
        (
            chess.STARTING_FEN,
            ["g1f3", "g8f6", "f3g1", "f6g8"] * 4,
            "black",
            "d7d6",
            "g1f3",
            "fivefold_repetition",
        ),
    ],
    ids=["75-move-rule", "fivefold-repetition"],
)
def test_review_line_stops_at_automatic_draw(
    client: TestClient,
    db_session: Session,
    same_search: bool,
    fen: str,
    moves: list[str],
    owner: str,
    alternative: str,
    reply: str,
    termination: str,
) -> None:
    auth = _register(client)
    game = Game(
        pgn="", headers={"FEN": fen}, moves=moves, owner_color=owner, owner_player_id="review-owner"
    )
    played = moves[-1]
    before = EngineAnalysis(raw_result=[{"score_cp": 50, "pv": [alternative]}])
    if same_search:
        before.raw_result.append({"score_cp": 0, "pv": [played, reply]})
    after = EngineAnalysis(raw_result=[{"score_cp": 0, "pv": [reply]}])
    history = [EngineAnalysis(raw_result=[]) for _ in moves[:-1]]
    row = _stage(db_session, game, [*history, before, after])[-1]
    assert row.after_terminal == termination
    response = client.post(f"/v1/games/{game.id}/review/{len(moves)}/explanation", headers=auth)
    assert response.status_code == 200
    branch = response.json()["played"]
    assert branch["analysis_id"] == str(before.id if same_search else after.id)
    assert branch["moves"] == [{"uci": played, "san": row.san}]
    assert branch["outcome"]["kind"] == "not_attempted"


@pytest.mark.parametrize("preferred", [True, False], ids=["preferred-line", "saved-reply"])
def test_fifth_repetition_inside_review_variation(db_session: Session, preferred: bool) -> None:
    cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
    history = cycle * 3 + cycle[:2]
    # Returning both knights to their starting squares would end the game on Black's reply.
    line = ["f3g1", "f6g8", "g1f3"]
    game = Game(pgn="", moves=[*history, "e2e4" if preferred else line[0]], owner_color="white")
    before = EngineAnalysis(raw_result=[{"score_cp": 50, "pv": line if preferred else ["e2e4"]}])
    after = EngineAnalysis(raw_result=[{"score_cp": 0, "pv": ["f6g8"] if preferred else line[1:]}])
    _stage(db_session, game, [*(EngineAnalysis(raw_result=[]) for _ in history), before, after])

    comparison = review_comparison(db_session, game, len(game.moves))
    assert comparison is not None
    branch = comparison.preferred if preferred else comparison.played
    assert branch is not None and branch.moves == ("f3g1", "f6g8")


@pytest.mark.parametrize("wrong_ref", [True, False])
@pytest.mark.usefixtures("lipschuetz_assessment")
def test_explain_agreement_and_reject_an_unreferenced_theme(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, wrong_ref: bool
) -> None:
    auth = _register(client)
    game = Game(
        pgn="",
        headers={"FEN": _LIPSCHUETZ_FEN},
        moves=["h4e4"],
        owner_color="black",
        owner_player_id="review-owner",
    )
    before = EngineAnalysis(raw_result=[{"score_cp": 188, "pv": ["h4e4", "e2d1"]}])
    _stage(db_session, game, [before, EngineAnalysis(raw_result=[])])

    from spot64.explanations.sentence_evidence import SentenceClaim, SentenceProof

    def bad_claim(idea: WeakSquare, ref: str) -> SentenceClaim:
        return SentenceClaim(
            ExplanationClaim(
                text="Incorrect branch.",
                evidence_ref="unrelated" if wrong_ref else ref,
                line=idea.line if wrong_ref else ("h4f2",),
                disclosure_level=1,
            ),
            (SentenceProof("Incorrect branch.", 1),),
        )

    monkeypatch.setattr("spot64.api.review_move.reviewed_claim", bad_claim)
    result = client.post(f"/v1/games/{game.id}/review/1/explanation", headers=auth).json()
    assert result["preferred"] is None
    assert "Incorrect branch" not in result["played"]["explanation"]
    assert [move["san"] for move in result["played"]["moves"]] == ["Qe4+", "Kd1"]
    assert [s["moves"] for s in result["played"]["sentences"]] == [
        ["h4e4"],
        ["h4e4", "e2d1"],
    ]


@pytest.mark.parametrize(
    ("loss", "band"),
    [
        (None, "unscored"),
        (0.0, "sound"),
        (0.08, "sound"),
        (0.0800001, "inaccuracy"),
        (0.15, "inaccuracy"),
        (0.1500001, "mistake"),
        (0.30, "mistake"),
        (0.3000001, "blunder"),
    ],
)
def test_spot64_policy_boundaries(loss: float | None, band: str) -> None:
    assert policy.review_band(loss) == band
    assert policy.review_loss(None, 0.8) is None
    assert policy.review_loss(0.8, None) is None
    assert policy.review_loss(0.2, 0.1) == 0.0
    assert policy.review_loss(1.0, 1.0) == 1.0


@pytest.mark.parametrize(
    ("fen", "terminal", "probability"),
    [
        ("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3", "checkmate", 0.0),
        ("7k/5K2/6Q1/8/8/8/8/8 b - - 0 1", "stalemate", 0.5),
        ("7k/8/5K2/8/8/8/8/8 w - - 0 1", "insufficient_material", 0.5),
        ("7k/8/8/8/8/8/R7/K7 w - - 150 90", "seventyfive_moves", 0.5),
    ],
)
def test_exact_automatic_terminal_outcomes(fen: str, terminal: str, probability: float) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    assert policy.review_probability(board, {"score_cp": 500}) == (probability, terminal)


def test_fivefold_uses_full_stack_and_claimable_draws_keep_engine_score() -> None:
    board = chess.Board()
    cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
    for uci in cycle * 2:
        board.push_uci(uci)
    assert board.can_claim_threefold_repetition()
    expected = policy.win_probability({"score_cp": 300})
    assert policy.review_probability(board, {"score_cp": 300}) == (expected, None)
    for uci in cycle * 2:
        board.push_uci(uci)
    assert policy.review_probability(board, {"score_cp": 300}) == (0.5, "fivefold_repetition")
    assert policy.review_probability(chess.Board(board.fen()), {"score_cp": 300}) == (
        expected,
        None,
    )
    fifty = chess.Board("7k/8/8/8/8/8/R7/K7 w - - 100 90")
    assert fifty.can_claim_fifty_moves()
    assert policy.review_probability(fifty, {"score_cp": 300}) == (expected, None)


@pytest.mark.parametrize("owner", ["white", "black", None])
def test_recorded_scores_owner_accuracy_graph_and_engine_free_get(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, owner: str | None
) -> None:
    auth = _register(client)
    recorded = json.loads((Path(__file__).parents[1] / "fixtures/fast_pass.json").read_text())
    board = chess.Board()
    moves = []
    for san in recorded["moves"]:
        move = board.parse_san(san)
        moves.append(move.uci())
        board.push(move)
    game = Game(
        pgn="", moves=moves, result="0-1", owner_color=owner, owner_player_id="review-owner"
    )
    analyses = [EngineAnalysis(**data) for data in recorded["evaluations"]]
    rows = _stage(db_session, game, analyses)
    # A newer focused search must not replace the recorded accuracy inputs.
    db_session.add(
        EngineAnalysis(
            position_id=rows[0].source_position_id,
            raw_result=[{"score_cp": -9999}],
            config={"nodes": 1000000},
        )
    )
    db_session.commit()

    async def forbidden(*_: Any, **__: Any) -> None:
        raise AssertionError("GET started an engine search")

    monkeypatch.setattr(jobs.StockfishAdapter, "analyze_position", forbidden)
    response = client.get(f"/v1/games/{game.id}/review", headers=auth)
    assert response.status_code == 200
    review = response.json()
    assert review["owner_color"] == owner
    assert not review["backfill_required"]
    assert len(review["moves"]) == len(moves)
    assert review["moves"][-1]["fen"] == board.fen()
    losses = []
    for index, move in enumerate(review["moves"]):
        before = policy.win_probability(analyses[index].raw_result[0])
        after = policy.win_probability(analyses[index + 1].raw_result[0])
        assert move["loss"] == pytest.approx(policy.review_loss(before, after))
        assert after is not None
        assert move["white_probability"] == pytest.approx(1 - after if index % 2 == 0 else after)
        assert move["band"] == policy.review_band(move["loss"])
        if move["mover"] == owner:
            losses.append(move["loss"])
    assert review["total_owner_moves"] == len(losses)
    assert sum(review["band_counts"].values()) == len(losses)
    if losses:
        assert review["accuracy"] == pytest.approx(100 * (1 - sum(losses) / len(losses)))
        monkeypatch.setattr(policy, "SOUND_MOVE_WIN_PROBABILITY_LOSS", 1.0)
        changed = client.get(f"/v1/games/{game.id}/review", headers=auth).json()
        assert changed["band_counts"]["sound"] == len(losses)
    else:
        assert review["accuracy"] is None
    foreign = _register(client, "foreign")
    for method, path in [("get", "review"), ("post", "review/backfill")]:
        assert (
            getattr(client, method)(f"/v1/games/{game.id}/{path}", headers=foreign).status_code
            == 404
        )


def test_review_reads_exact_endgame_results_without_rescoring(
    client: TestClient, db_session: Session
) -> None:
    auth = _register(client)
    game = Game(
        pgn="",
        headers={"FEN": "4k3/r7/P7/8/8/8/p7/R3K3 w - - 0 1"},
        moves=["a1a2", "a7a6", "a2a6", "e8d7", "a6d6"],
        owner_color="white",
        owner_player_id="review-owner",
    )
    # Keep the recorded estimate winning for White even when Rd6+ hangs the rook.
    rows = _stage(
        db_session,
        game,
        [EngineAnalysis(raw_result=[{"score_cp": cp}]) for cp in [600, -600] * 3],
    )
    saved = {row.id: row.model_dump() for row in rows}
    response = client.get(f"/v1/games/{game.id}/review", headers=auth)
    assert response.status_code == 200
    review = response.json()
    first, _, capture, reply, giveaway = review["moves"]
    assert first["exact"] is None  # Six pieces before the first capture.
    assert capture["exact"]["verdict"] == "kept"
    assert capture["exact"]["before"]["outcome"] == capture["exact"]["after"]["outcome"] == "win"
    assert reply["exact"]["after"]["outcome"] == "loss"  # From Black's side.
    assert giveaway["exact"] == {
        "before": {"outcome": "win", "plies_to_zeroing": 23},
        "after": {"outcome": "draw", "plies_to_zeroing": None},
        "verdict": "win_to_draw",
        "source": "tables",
    }
    assert giveaway["band"] == "sound"
    assert giveaway["loss"] == pytest.approx(0)
    assert review["accuracy"] == pytest.approx(100)
    assert review["band_counts"] == {
        "sound": 3,
        "inaccuracy": 0,
        "mistake": 0,
        "blunder": 0,
        "unscored": 0,
    }
    db_session.expire_all()
    reread = db_session.exec(select(GameMoveReview).where(GameMoveReview.game_id == game.id))
    assert {row.id: row.model_dump() for row in reread} == saved


def test_review_counts_granting_a_fifty_move_claim_as_giving_away_a_win(
    client: TestClient, db_session: Session
) -> None:
    auth = _register(client)
    game = Game(
        pgn="",
        headers={"FEN": "4k3/8/8/8/8/8/8/R3K3 w - - 72 1"},
        moves=["e1f1"],
        owner_color="white",
        owner_player_id="review-owner",
    )
    _stage(db_session, game, [EngineAnalysis(raw_result=[]) for _ in range(2)])
    response = client.get(f"/v1/games/{game.id}/review", headers=auth)
    assert response.status_code == 200
    move = response.json()["moves"][0]
    assert move["band"] == "unscored"
    assert move["exact"] == {
        "before": {"outcome": "win", "plies_to_zeroing": 23},
        "after": {"outcome": "win_but_claimable_draw", "plies_to_zeroing": 28},
        "verdict": "win_to_draw",
        "source": "tables",
    }


def test_missing_scores_and_custom_black_fen_are_explicit(
    client: TestClient, db_session: Session
) -> None:
    auth = _register(client)
    board = chess.Board()
    board.push_uci("e2e4")
    game = Game(
        pgn="",
        moves=["e7e5", "g1f3"],
        headers={"FEN": board.fen()},
        owner_color="black",
        owner_player_id="review-owner",
    )
    _stage(db_session, game, [EngineAnalysis(raw_result=[]) for _ in range(3)])
    review = client.get(f"/v1/games/{game.id}/review", headers=auth).json()
    assert review["moves"][0]["is_owner_move"]
    assert review["moves"][0]["band"] == "unscored"
    assert review["moves"][0]["source_fen"] == board.fen()
    assert review["accuracy"] is None
    assert review["scored_moves"] == 0
    assert review["total_owner_moves"] == 1
    assert review["band_counts"]["unscored"] == 1


@pytest.mark.asyncio
async def test_full_pass_retains_every_score_without_second_search_and_repeated_ply_identity(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    async def analyze(_self: object, fen: str, **limits: Any) -> EngineAnalysis:
        calls.append((fen, limits))
        return EngineAnalysis(raw_result=[{"score_cp": 0}], config=limits)

    monkeypatch.setattr(jobs.StockfishAdapter, "analyze_position", analyze)
    moves = ["g1f3", "g8f6", "f3g1", "f6g8"] * 4
    game = Game(pgn="", moves=moves, owner_color="white", owner_player_id="review-owner")
    db_session.add(game)
    db_session.commit()
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    await jobs.run_analysis_for_game(game, db_session, registry=registry)
    rows = db_session.exec(
        select(GameMoveReview).where(GameMoveReview.game_id == game.id).order_by(GameMoveReview.ply)
    ).all()
    assert len(calls) == len(moves) + 1
    assert all(limits["nodes"] == 10000 for _, limits in calls)
    assert len(rows) == len(moves)
    assert rows[-1].after_probability == 0.5
    assert rows[-1].after_terminal == "fivefold_repetition"
    assert len({row.id for row in rows}) == len(moves)
    for row in rows:
        analysis = db_session.get(EngineAnalysis, row.before_analysis_id)
        assert analysis is not None and analysis.position_id == row.source_position_id


def test_completed_review_only_backfill_preserves_learning_and_full_analysis_guard(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth = _register(client)
    game = Game(pgn="", moves=["e2e4", "e7e5"], owner_color="white", owner_player_id="review-owner")
    db_session.add(game)
    db_session.add(AnalysisJob(game_id=game.id, status="completed"))
    db_session.add(SkillState(player_id="review-owner", concept_code="test", alpha=3.5))
    db_session.add(
        ProfileObservation(
            player_id="review-owner",
            game_id=str(game.id),
            position_id="historical",
            skill_id="test",
            observed_at=datetime.now(UTC),
        )
    )
    db_session.commit()
    calls = []

    async def analyze(_self: object, fen: str, **limits: Any) -> EngineAnalysis:
        calls.append(fen)
        return EngineAnalysis(raw_result=[{"score_cp": 0}], config=limits)

    monkeypatch.setattr(jobs.StockfishAdapter, "analyze_position", analyze)
    monkeypatch.setattr(PoolBoundAdapter, "analyze_position", analyze)

    def forbidden(*_: Any, **__: Any) -> None:
        raise AssertionError("Backfill entered focused/learning analysis")

    monkeypatch.setattr(jobs, "FocusedPassOrchestrator", forbidden)
    models = [
        PersistedLessonOpportunity,
        Evidence,
        ProfileObservation,
        SkillState,
        StudySession,
        LessonAttempt,
    ]
    before = {
        model.__name__: [
            row.model_dump(mode="json") for row in db_session.exec(select(model)).all()
        ]
        for model in models
    }
    assert client.get(f"/v1/games/{game.id}/review", headers=auth).json()["backfill_required"]
    response = client.post(f"/v1/games/{game.id}/review/backfill", headers=auth)
    assert response.status_code == 200
    assert not response.json()["backfill_required"]
    assert len(calls) == 3
    assert client.post(f"/v1/games/{game.id}/review/backfill", headers=auth).status_code == 200
    assert len(calls) == 3
    after = {
        model.__name__: [
            row.model_dump(mode="json") for row in db_session.exec(select(model)).all()
        ]
        for model in models
    }
    assert before == after
    assert len(db_session.exec(select(GameMoveReview)).all()) == 2
    rerun = AnalysisJob(game_id=game.id)
    db_session.add(rerun)
    db_session.commit()
    jobs.execute_analysis_job(rerun.id)
    db_session.refresh(rerun)
    assert rerun.status == "completed"
    assert len(calls) == 3


def test_backfill_requires_completed_game(client: TestClient, db_session: Session) -> None:
    auth = _register(client)
    game = Game(pgn="", moves=["e2e4"], owner_color="white", owner_player_id="review-owner")
    db_session.add(game)
    db_session.commit()
    assert client.post(f"/v1/games/{game.id}/review/backfill", headers=auth).status_code == 409


def _key_lesson(session: Session, game: Game, row: GameMoveReview) -> PersistedLessonOpportunity:
    position = session.get(Position, row.source_position_id)
    assert position is not None
    board = chess.Board(position.fen)
    move = chess.Move.from_uci("e2e4")
    if move not in board.legal_moves:
        move = next(iter(board.legal_moves))
    accepted = board.san(move)
    evidence = Evidence(
        evidence_id=f"key-proof-{row.ply}",
        kind="missed_opportunity",
        position_id=str(row.source_position_id),
        engine_analysis_id=str(row.before_analysis_id),
        claim="Trusted key-moment fixture",
        payload={"diagnosis_rule_version": DIAGNOSIS_RULE_VERSION},
    )
    analysis = EngineAnalysis(
        position_id=row.source_position_id,
        raw_result=[{"pv": [move.uci()], "score_cp": 200}],
        config={"nodes": 100000},
    )
    spec = {
        "schema_version": "0.2.0",
        "lesson_id": "generated-key",
        "source": {"kind": "custom", "fen": position.fen},
        "diagnosis": {
            "primary": "threat_processing.missed_capture",
            "confidence": 1.0,
            "evidence_refs": [evidence.evidence_id],
        },
        "objective": {"type": "find_best_move", "instruction": "Play e4."},
        "interaction": {
            "input": "click",
            "maximum_attempts": 3,
            "accepted_moves": [{"san": accepted}],
        },
        "verification": {"status": "verified", "engine": "test"},
        "hints": [],
        "explanation": {"text": "Develop the centre."},
    }
    lesson = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=row.source_position_id,
        player_id=game.owner_player_id,
        lesson_spec=spec,
        verification_analysis_id=analysis.id,
    )
    session.add_all([evidence, analysis, lesson])
    session.add(
        ReviewSchedule(
            player_id=game.owner_player_id,
            item_id=str(lesson.id),
            skill_id="threat_processing.missed_capture",
            next_review_at=datetime.now(UTC),
        )
    )
    session.commit()
    return lesson


@pytest.mark.parametrize("used", [0, 2, 3])
def test_key_moment_reverifies_stored_analysis_and_shares_daily_lifetime_attempts(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, used: int
) -> None:
    auth = _register(client)
    game = Game(pgn="", moves=["d2d4"], owner_color="white", owner_player_id="review-owner")
    rows = _stage(
        db_session,
        game,
        [
            EngineAnalysis(raw_result=[{"score_cp": 200}]),
            EngineAnalysis(raw_result=[{"score_cp": 200}]),
        ],
    )
    lesson = _key_lesson(db_session, game, rows[0])
    lesson.explanation_outcome = "provider_error"
    lesson.explanation_model = "ollama/review-fixture"
    db_session.add(lesson)
    daily = StudySession(player_id="review-owner", domain="daily_training")
    db_session.add(daily)
    for _ in range(used):
        db_session.add(
            LessonAttempt(
                session_id=daily.id,
                player_id="review-owner",
                lesson_id=str(lesson.id),
                opportunity_id=lesson.id,
                source_kind="persisted_opportunity",
                elapsed_ms=100,
                hints_used=0,
                grading_status="graded",
                profile_update_result="applied",
                success=False,
            )
        )
    db_session.commit()

    def forbidden(*_: Any, **__: Any) -> None:
        raise AssertionError("GET must never search")

    monkeypatch.setattr(jobs.StockfishAdapter, "analyze_position", forbidden)
    review = client.get(f"/v1/games/{game.id}/review", headers=auth).json()
    assert len(review["key_moments"]) == 1
    moment = review["key_moments"][0]
    assert moment["explanation_outcome"] == {
        "kind": "provider_error",
        "model": "ollama/review-fixture",
        "reason": None,
    }
    assert moment["attempts_used"] == used
    assert moment["attempts_remaining"] == 3 - used
    assert moment["lesson"]["hints"]
    assert moment["lesson"]["diagnosis"]["secondary"] == []
    primary = moment["lesson"]["diagnosis"]["primary"]
    assert review["skill_names"][primary] == SEED_CODES[primary].name
    db_session.refresh(lesson)
    assert lesson.verification_status == "verified"
    attempt = client.post(
        "/v1/learning/lesson-attempts",
        headers=auth,
        json={
            "session_id": review["session_id"],
            "lesson_id": str(lesson.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "hints_used": 1,
            "elapsed_ms": 100,
        },
    )
    if used == 3:
        assert attempt.status_code == 409
    else:
        assert attempt.status_code == 200
        assert attempt.json()["success"]
        state = db_session.get(SkillState, ("review-owner", "threat_processing.missed_capture"))
        assert state is not None
        assert state.alpha == pytest.approx(state.prior_alpha + 0.5)
        assert state.beta == pytest.approx(state.prior_beta)
    lesson.verification_status = "invalid"
    db_session.add(lesson)
    db_session.commit()
    assert client.get(f"/v1/games/{game.id}/review", headers=auth).json()["key_moments"] == []


def test_key_moment_requires_stored_analysis_reference(
    client: TestClient, db_session: Session
) -> None:
    auth = _register(client)
    game = Game(pgn="", moves=["d2d4"], owner_color="white", owner_player_id="review-owner")
    rows = _stage(
        db_session,
        game,
        [
            EngineAnalysis(raw_result=[{"score_cp": 200}]),
            EngineAnalysis(raw_result=[{"score_cp": 200}]),
        ],
    )
    lesson = _key_lesson(db_session, game, rows[0])
    lesson.verification_analysis_id = None
    db_session.add(lesson)
    db_session.commit()
    assert client.get(f"/v1/games/{game.id}/review", headers=auth).json()["key_moments"] == []


def test_key_moments_rank_loss_then_ply_cap_three_and_persist_failed_reverification(
    client: TestClient, db_session: Session
) -> None:
    auth = _register(client)
    game = Game(
        pgn="",
        moves=["d2d4", "d7d5", "c2c4", "e7e6", "b1c3", "g8f6", "c1g5", "f8e7"],
        owner_color="white",
        owner_player_id="review-owner",
    )
    scores = [100, 100, 200, 200, 200, 200, 50, 50, 0]
    rows = _stage(
        db_session, game, [EngineAnalysis(raw_result=[{"score_cp": score}]) for score in scores]
    )
    lessons = [_key_lesson(db_session, game, row) for row in rows[::2]]
    review = client.get(f"/v1/games/{game.id}/review", headers=auth).json()
    assert [moment["ply"] for moment in review["key_moments"]] == [3, 5, 1]
    # Editing a stored answer cannot bypass a fresh, engine-free verification.
    invalid = lessons[1]
    payload = dict(invalid.lesson_spec)
    payload["interaction"] = {**payload["interaction"], "accepted_moves": [{"san": "Qa8"}]}
    invalid.lesson_spec = payload
    db_session.add(invalid)
    db_session.commit()
    review = client.get(f"/v1/games/{game.id}/review", headers=auth).json()
    assert [moment["ply"] for moment in review["key_moments"]] == [5, 1, 7]
    db_session.refresh(invalid)
    assert invalid.verification_status == "invalid"
