from __future__ import annotations

from collections.abc import Callable, Iterator
from uuid import UUID

import chess
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api.games import online_tables
from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.review import stage_game_review
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.providers.engine.tablebase_remote import ONLINE_TABLES_URL

# Six pieces before the capture, five after: the bundled tables cover neither.
SIX_PIECES = "4k3/r7/P7/8/8/8/p7/R3K3 w - - 0 1"
Handler = Callable[[httpx.Request], httpx.Response]


class Service:
    """A stand-in for the public table service that records every request."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.fens: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(ONLINE_TABLES_URL)
        self.fens.append(request.url.params["fen"])
        return self.handler(request)


def answer(category: str, dtz: int | None = None) -> Handler:
    return lambda _request: httpx.Response(200, json={"category": category, "dtz": dtz})


@pytest.fixture
def service(client: TestClient) -> Iterator[Callable[[Handler], Service]]:
    app = client.app
    assert isinstance(app, FastAPI)

    def install(handler: Handler) -> Service:
        recorder = Service(handler)

        def fake() -> Iterator[httpx.Client]:
            with httpx.Client(transport=httpx.MockTransport(recorder)) as fake_client:
                yield fake_client

        app.dependency_overrides[online_tables] = fake
        return recorder

    yield install
    app.dependency_overrides.pop(online_tables, None)


def _game(
    client: TestClient, session: Session, fen: str, moves: list[str]
) -> tuple[Game, dict[str, str]]:
    player = client.post("/v1/players", json={"id": "online-owner"})
    assert player.status_code == 200
    game = Game(
        pgn="",
        headers={"FEN": fen},
        moves=moves,
        owner_color="white",
        owner_player_id="online-owner",
    )
    session.add(game)
    positions: dict[str, Position] = {}
    analyses: dict[UUID, EngineAnalysis] = {}
    rows = stage_game_review(
        game,
        [EngineAnalysis(raw_result=[{"score_cp": 600}]) for _ in range(len(moves) + 1)],
        positions,
        analyses,
        set(),
    )
    session.add_all(positions.values())
    session.add_all(analyses.values())
    session.add_all(rows)
    session.commit()
    return game, {"Authorization": f"Bearer {player.json()['access_token']}"}


def test_reading_a_review_never_looks_anything_up_online(
    client: TestClient, db_session: Session, service: Callable[[Handler], Service]
) -> None:
    recorder = service(answer("win", 20))
    game, auth = _game(client, db_session, SIX_PIECES, ["a1a2"])
    response = client.get(f"/v1/games/{game.id}/review", headers=auth)
    assert response.status_code == 200
    assert response.json()["moves"][0]["exact"] is None
    assert recorder.fens == []


def test_a_lookup_sends_each_uncovered_position_once(
    client: TestClient, db_session: Session, service: Callable[[Handler], Service]
) -> None:
    recorder = service(
        lambda request: httpx.Response(
            200,
            json=(
                {"category": "win", "dtz": 19}
                if chess.Board(request.url.params["fen"]).turn == chess.WHITE
                else {"category": "draw", "dtz": 0}
            ),
        )
    )
    game, auth = _game(client, db_session, SIX_PIECES, ["a1a2"])
    response = client.post(f"/v1/games/{game.id}/review/1/exact-online", headers=auth)
    assert response.status_code == 200
    assert response.json() == {
        "before": {"outcome": "win", "plies_to_zeroing": 19},
        "after": {"outcome": "draw", "plies_to_zeroing": None},
        "verdict": "win_to_draw",
        "source": "online",
    }
    board = chess.Board(SIX_PIECES)
    before = board.fen()
    board.push_uci("a1a2")
    assert recorder.fens == [before, board.fen()]


def test_positions_the_bundled_tables_cover_are_not_sent(
    client: TestClient, db_session: Session, service: Callable[[Handler], Service]
) -> None:
    recorder = service(answer("loss", 5))
    game, auth = _game(client, db_session, "4k3/8/8/8/8/8/8/R3K3 w - - 0 1", ["e1f1"])
    response = client.post(f"/v1/games/{game.id}/review/1/exact-online", headers=auth)
    assert response.status_code == 200
    assert response.json()["source"] == "tables"
    assert response.json()["verdict"] == "kept"
    assert recorder.fens == []


@pytest.mark.parametrize(
    ("handler", "status"),
    [
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("offline", request=request)),
            502,
        ),
        (lambda _request: httpx.Response(503), 502),
        (lambda _request: httpx.Response(200, text="not json"), 502),
        (answer("surprise"), 502),
        (answer("maybe-win", 99), 422),
        (answer("unknown"), 422),
        # A decisive answer without its distance, or with the wrong sign, and an oversized answer.
        (answer("win"), 502),
        (answer("win", -7), 502),
        (answer("loss", 7), 502),
        (lambda _request: httpx.Response(200, content=b" " * 300_000 + b"{}"), 502),
        # Nesting under the size cap that json cannot parse.
        (lambda _request: httpx.Response(200, content=b"[" * 100_000 + b"]" * 100_000), 502),
    ],
)
def test_an_unusable_answer_shows_no_result(
    client: TestClient,
    db_session: Session,
    service: Callable[[Handler], Service],
    handler: Handler,
    status: int,
) -> None:
    service(handler)
    game, auth = _game(client, db_session, SIX_PIECES, ["a1a2"])
    response = client.post(f"/v1/games/{game.id}/review/1/exact-online", headers=auth)
    assert response.status_code == status
    assert response.json()["detail"]["code"].startswith("exact_online_")


def test_a_null_move_and_the_moves_after_it_are_never_sent(
    client: TestClient, db_session: Session, service: Callable[[Handler], Service]
) -> None:
    recorder = service(answer("win", 1))
    game, auth = _game(client, db_session, SIX_PIECES, ["a1a2", "0000", "e1d1"])
    review = client.get(f"/v1/games/{game.id}/review", headers=auth)
    assert [move["exact"] for move in review.json()["moves"][1:]] == [None, None]
    for ply in (2, 3):
        response = client.post(f"/v1/games/{game.id}/review/{ply}/exact-online", headers=auth)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "exact_online_not_covered"
    assert recorder.fens == []


def test_positions_with_more_than_seven_pieces_are_never_sent(
    client: TestClient, db_session: Session, service: Callable[[Handler], Service]
) -> None:
    recorder = service(answer("win", 1))
    game, auth = _game(client, db_session, "4k3/pppp4/8/8/8/8/PPPP4/4K3 w - - 0 1", ["a2a3"])
    response = client.post(f"/v1/games/{game.id}/review/1/exact-online", headers=auth)
    assert response.status_code == 422
    assert recorder.fens == []
    missing = client.post(f"/v1/games/{game.id}/review/2/exact-online", headers=auth)
    assert missing.status_code == 404
