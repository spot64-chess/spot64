"""``execute_in`` keeps the rows a session has loaded in step with the database."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, update
from sqlmodel import Session, col, select

from spot64.chess.games.models import Game
from spot64.core import batches


@pytest.fixture
def games(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> list[Game]:
    monkeypatch.setattr(batches, "IN_BATCH_SIZE", 2)
    db_session.add_all(Game(pgn="", moves=[], white=f"player-{number}") for number in range(5))
    db_session.commit()
    return list(db_session.exec(select(Game).order_by(col(Game.white))).all())


def test_a_batched_delete_removes_the_loaded_rows_it_deleted(
    db_session: Session, games: list[Game]
) -> None:
    ids = [game.id for game in games]
    batches.execute_in(db_session, delete(Game), col(Game.id), ids[:3])
    assert [db_session.get(Game, game_id) is None for game_id in ids] == [True] * 3 + [False] * 2
    assert [game in db_session for game in games] == [False] * 3 + [True] * 2


def test_a_batched_update_refreshes_the_loaded_rows_it_changed(
    db_session: Session, games: list[Game]
) -> None:
    batches.execute_in(
        db_session,
        update(Game).values(white="Anonymous"),
        col(Game.id),
        [game.id for game in games[:3]],
    )
    assert [game.white for game in games] == ["Anonymous"] * 3 + ["player-3", "player-4"]
