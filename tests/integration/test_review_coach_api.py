"""The experimental coach behind the review explanation endpoint, on the real engine pool."""

import asyncio
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from spot64.api import review_coach
from spot64.api.analysis_explanation import SUPERSEDED_DETAIL, ExplanationCalls
from spot64.api.app import app
from spot64.api.models import Player, PlayerCredential, issue_player_token
from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.games.models import Game
from spot64.explanations.motifs import search
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lines import Line, Lines
from spot64.providers.stockfish.adapter import StockfishConfig
from spot64.providers.stockfish.pool import PooledStockfishAdapter
from tests.integration.test_game_review import _stage
from tests.support.engines import fake_uci_launcher

PLAYER = "coach-player"
FEN = "r1bqkbnr/pppp1ppp/8/4p3/2BnP3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
EXPERIMENTAL = {"coach": "experimental"}


def _reviewed(
    db_session: Session, fen: str, move: str, best: list[str], reply: list[str]
) -> tuple[str, dict[str, str]]:
    """The endpoint for a reviewed mistake of White, and its owner's headers."""
    token, hashed = issue_player_token()
    db_session.add(Player(id=PLAYER))
    db_session.add(PlayerCredential(player_id=PLAYER, token_hash=hashed))
    db_session.commit()
    game = Game(
        pgn="", headers={"FEN": fen}, moves=[move], owner_color="white", owner_player_id=PLAYER
    )
    before = EngineAnalysis(raw_result=[{"score_cp": 130, "pv": best}])
    after = EngineAnalysis(raw_result=[{"score_cp": 40, "pv": reply}])
    _stage(db_session, game, [before, after])
    return f"/v1/games/{game.id}/review/1/explanation", {"Authorization": f"Bearer {token}"}


@pytest.fixture
def review(client: TestClient, db_session: Session) -> tuple[str, dict[str, str]]:
    """A reviewed mistake, 4.Nxe5, and its owner's headers."""
    return _reviewed(db_session, FEN, "f3e5", ["f3d4", "e5d4"], ["d8g5"])


def test_only_a_request_for_it_gets_the_experimental_coach(
    client: TestClient, review: tuple[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint, headers = review
    coach = AsyncMock(side_effect=AssertionError("the standard coach starts no search"))
    monkeypatch.setattr(review_coach, "coach_lesson", coach)
    plain = client.post(endpoint, headers=headers)
    standard = client.post(endpoint, headers=headers, json={"coach": "standard"})
    assert plain.status_code == standard.status_code == 200
    assert plain.json() == standard.json()
    assert plain.json()["lesson"] is None
    assert client.post(endpoint, headers=headers, json={"coach": "other"}).status_code == 422


def test_the_same_mistake_gets_the_same_lesson_and_nothing_is_saved(
    client: TestClient,
    db_session: Session,
    review: tuple[str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint, headers = review
    monkeypatch.setattr(search, "NODES", 30_000)
    saved = db_session.exec(select(func.count()).select_from(EngineAnalysis)).one()
    first, second = (client.post(endpoint, headers=headers, json=EXPERIMENTAL) for _ in range(2))
    assert first.status_code == 200, first.text
    assert first.json() == second.json()
    lesson = first.json()["lesson"]
    assert lesson["headline"]["moves"]
    for sentence in (lesson["headline"], *lesson["text"]):
        assert sentence["moves"] or sentence["kind"] == "advice"
        board = chess.Board(FEN)
        for uci in sentence["moves"]:
            board.push(board.parse_uci(uci))
    # The tone changes the words and not the moves.
    dramatic = client.post(endpoint, headers=headers, json={**EXPERIMENTAL, "tone": "drama"})
    told = dramatic.json()["lesson"]
    words = [[line["text"] for line in told_as["text"]] for told_as in (told, lesson)]
    assert words[0] != words[1]
    assert told["headline"]["moves"] == lesson["headline"]["moves"]
    assert (told["habit"], told["chance"]) == (lesson["habit"], lesson["chance"])
    # The plain description of both lines comes with it.
    assert "takes the pawn on e5" in first.json()["played"]["explanation"]
    assert "takes the knight on d4" in first.json()["preferred"]["explanation"]
    assert db_session.exec(select(func.count()).select_from(EngineAnalysis)).one() == saved


def test_a_lesson_with_a_reason_says_how_it_works_and_what_helps(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.O-O leaves the bishop where the pawn takes it."""
    fen = "r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 4"
    endpoint, headers = _reviewed(db_session, fen, "e1g1", ["b5a4"], ["a6b5"])
    monkeypatch.setattr(search, "NODES", 30_000)
    serious, drama = (
        client.post(endpoint, headers=headers, json={**EXPERIMENTAL, "tone": tone}).json()["lesson"]
        for tone in ("serious", "drama")
    )
    assert serious["headline"]["text"] == "You left your bishop on b5 under attack."
    text = " ".join(sentence["text"] for sentence in serious["text"])
    assert "Black can use the pawn on a6 to take your bishop on b5" in text
    assert "Better: " in text
    assert serious["habit"]
    assert [move for move in serious["threat"]["moves"]] == ["a6b5"]
    assert drama["headline"]["text"] != serious["headline"]["text"]
    assert drama["headline"]["moves"] == serious["headline"]["moves"]


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (TimeoutError(), "Analysis capacity is busy; try again shortly"),
        (
            ValueError("The engine gave no move"),
            "The analysis engine could not analyze this position; try again shortly",
        ),
    ],
)
def test_a_busy_or_failing_engine_can_be_tried_again(
    client: TestClient,
    review: tuple[str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    detail: str,
) -> None:
    endpoint, headers = review
    monkeypatch.setattr(review_coach, "coach_lesson", AsyncMock(side_effect=error))
    response = client.post(endpoint, headers=headers, json=EXPERIMENTAL)
    assert (response.status_code, response.json()["detail"]) == (503, detail)


def test_a_computer_that_is_too_slow_is_not_told_that_the_engine_is_busy(
    client: TestClient, review: tuple[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint, headers = review

    async def endless(*_: Any) -> Any:
        await asyncio.sleep(30)

    client.portal.call(app.state.engine_pool_manager.interactive_pool.initialize)
    monkeypatch.setattr(search, "search_lines", endless)
    monkeypatch.setattr(search, "DEADLINE_S", 0.2)
    response = client.post(endpoint, headers=headers, json=EXPERIMENTAL)
    assert response.status_code == 504, response.text
    assert "too long" in response.json()["detail"]


def test_the_next_mistake_takes_the_engine_from_the_last_one(
    client: TestClient, review: tuple[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last request waits until the first has let go of the engine, so it isn't "busy"."""
    endpoint, headers = review
    searching, stopping, replaced_twice = threading.Event(), threading.Event(), threading.Event()
    calls = 0

    async def coach(manager: Any, fen: str, played: chess.Move) -> Any:
        nonlocal calls
        calls += 1
        async with manager.on_demand_engine(asyncio.get_running_loop().time() + 30):
            if calls == 1:
                searching.set()
                try:
                    await asyncio.sleep(30)
                finally:
                    stopping.set()
                    await asyncio.to_thread(replaced_twice.wait, 10)
        best = Line((chess.Move.from_uci("f3d4"),), cp=130)
        reply = Line((chess.Move.from_uci("d8g5"),), cp=-38)
        return explain_move(chess.Board(fen), played, Lines(best, reply))

    claim, claims = ExplanationCalls.claim, 0

    @contextmanager
    def counted(self: ExplanationCalls, player_id: str) -> Iterator[object]:
        nonlocal claims
        with claim(self, player_id) as ticket:
            claims += 1
            if claims == 3:
                replaced_twice.set()
            yield ticket

    monkeypatch.setattr(ExplanationCalls, "claim", counted)
    monkeypatch.setattr(review_coach, "coach_lesson", coach)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, endpoint, headers=headers, json=EXPERIMENTAL)
        assert searching.wait(10)
        # A third request can come while the second still waits for the engine.
        second = pool.submit(client.post, endpoint, headers=headers, json=EXPERIMENTAL)
        assert stopping.wait(10)
        third = client.post(endpoint, headers=headers, json=EXPERIMENTAL)
        replaced = [first.result(10), second.result(10)]
    for response in replaced:
        assert (response.status_code, response.json()["detail"]) == (409, SUPERSEDED_DETAIL)
    assert third.status_code == 200, third.text
    assert calls == 2
    assert not app.state.coach_lesson_calls.running(PLAYER)


@pytest.mark.asyncio
async def test_an_engine_line_without_a_move_is_not_offered() -> None:
    lines = [{"score_cp": 130, "pv": ["f3d4"]}, {"score_cp": 40, "pv": []}]
    engine = AsyncMock(analyze_position=AsyncMock(return_value=EngineAnalysis(raw_result=lines)))
    choices = await search.fresh_choices(engine)(chess.Board(FEN), 100)
    assert [line.moves for line in choices] == [(chess.Move.from_uci("f3d4"),)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("most_lines", "offered"), [(None, 0), ("1", 0), ("2", 2), ("500", 8)])
async def test_a_lesson_compares_as_many_moves_as_the_engine_can_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, most_lines: str | None, offered: int
) -> None:
    if most_lines is not None:
        monkeypatch.setenv("FAKE_UCI_MULTIPV", "1")
        monkeypatch.setenv("FAKE_UCI_MULTIPV_MAX", most_lines)
    launcher, _ = fake_uci_launcher(tmp_path, monkeypatch)
    engine = PooledStockfishAdapter(StockfishConfig(binary_path=str(launcher)))
    try:
        choices = await search.fresh_choices(engine)(chess.Board(FEN), 100)
        assert len(choices) == offered
    finally:
        await engine.quit()
