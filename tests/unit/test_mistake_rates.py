from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from spot64.chess.games.models import Game
from spot64.learning.mistake_rates import (
    CountedGame,
    MistakeRate,
    game_date,
    game_key,
    mistake_rates,
    weighted_rate,
)

CODE = "threat_processing.missed_capture"
NOW = datetime(2026, 12, 1, tzinfo=UTC)
ADDED = datetime(2026, 11, 1, 9, tzinfo=UTC)


def _game(days_ago: float, moves: int, found: int, *, supported: bool = True) -> CountedGame:
    return CountedGame(
        when=NOW - timedelta(days=days_ago),
        dated_by="start",
        owner_moves=moves,
        occurrences={CODE: found},
        supported=frozenset({CODE} if supported else ()),
    )


def _rate(games: list[CountedGame]) -> MistakeRate:
    [rate] = mistake_rates({CODE: "Missed capture"}, games, {}).rates
    return rate


def _per_100(rate: MistakeRate) -> float:
    assert rate.per_100_moves is not None
    return rate.per_100_moves


@pytest.mark.parametrize("games_a_week", [2, 10, 40])
def test_the_rate_does_not_depend_on_how_much_is_played(games_a_week: int) -> None:
    """One mistake in every 40 moves, over 12 weeks."""
    count = games_a_week * 12
    games = [_game(84 * n / count, 40, 1) for n in range(count)]
    assert _per_100(_rate(games)) == pytest.approx(2.5)


def test_more_moves_narrow_the_interval_and_half_the_mistakes_halve_the_rate() -> None:
    def spread(rate: MistakeRate) -> float:
        assert rate.interval_95_per_100 is not None
        low, high = rate.interval_95_per_100
        assert low < _per_100(rate) < high
        return high - low

    few, many = _rate([_game(1, 40, 2)] * 5), _rate([_game(1, 40, 2)] * 50)
    assert spread(many) < spread(few) / 2
    half = _rate([_game(1, 40, 1)] * 50)
    assert _per_100(half) == pytest.approx(_per_100(many) / 2)


def test_old_games_barely_move_the_current_rate() -> None:
    current = [_game(n, 40, 1) for n in range(20)]
    old = [_game(730 + n, 40, 10) for n in range(200)]
    assert _per_100(_rate(current + old)) == pytest.approx(_per_100(_rate(current)), rel=0.05)


def test_a_library_of_only_old_games_still_has_a_rate() -> None:
    """A game from 1851 has a weight near zero, but only its ratio to the others counts."""
    ancient = [_game(64_000 + n, 40, 1) for n in range(3)]
    assert _per_100(_rate(ancient)) == pytest.approx(2.5)
    assert _per_100(_rate([*ancient, _game(0, 0, 0)])) == pytest.approx(2.5)


@pytest.mark.parametrize(
    "found,moves,interval",
    # Exact Poisson limits: 0 gives 0 to 3.689, 10 gives 4.795 to 18.390.
    [(0, 100, (0, 3.689)), (10, 100, (4.795, 18.390)), (10, 1000, (0.4795, 1.8390))],
)
def test_the_interval_is_close_to_the_exact_one(
    found: int, moves: int, interval: tuple[float, float]
) -> None:
    rate, bounds = weighted_rate([(NOW, moves, found)])
    assert rate == found / moves
    assert [bound * 100 for bound in bounds] == pytest.approx(interval, abs=0.05)


@pytest.mark.parametrize(
    "games,enough",
    [
        ([_game(0, 50, 1)] * 2, False),
        ([_game(0, 33, 1)] * 3, False),
        ([_game(0, 34, 0)] * 3, True),
    ],
)
def test_there_is_no_rate_below_the_minimum(games: list[CountedGame], enough: bool) -> None:
    rate = _rate(games)
    assert (rate.per_100_moves is not None) is enough
    assert (rate.interval_95_per_100 is not None) is enough
    assert (rate.games, rate.moves) == (len(games), sum(game.owner_moves for game in games))


def test_a_game_that_cannot_decide_a_type_is_named_and_not_read_as_zero() -> None:
    games = [_game(0, 40, 1)] * 3
    rate = _rate([*games, _game(0, 400, 0, supported=False)])
    assert (rate.games, rate.moves, rate.unreadable_games) == (3, 120, 1)
    assert _per_100(rate) == _per_100(_rate(games))


@pytest.mark.parametrize(
    "headers,when,dated_by",
    [
        (
            {"UTCDate": "2026.03.02", "UTCTime": "21:30:00", "Date": "2026.03.03"},
            datetime(2026, 3, 2, 21, 30, tzinfo=UTC),
            "start",
        ),
        ({"UTCDate": "2026.03.02"}, datetime(2026, 3, 2, tzinfo=UTC), "date"),
        ({"Date": "2026.03.03"}, datetime(2026, 3, 3, tzinfo=UTC), "date"),
        ({"Date": "2026.??.??"}, ADDED, "added"),
        ({"Date": "2999.01.01"}, ADDED, "added"),
        ({}, ADDED, "added"),
    ],
)
def test_a_game_is_dated_by_the_best_date_it_has(
    headers: dict[str, str], when: datetime, dated_by: str
) -> None:
    game = Game(pgn="", headers=headers, created_at=ADDED)
    assert game_date(game, played_here=False) == (when, dated_by)


def test_a_game_played_in_spot64_is_dated_by_its_start() -> None:
    """SQLite returns the time without a zone."""
    game = Game(pgn="", headers={"Date": "2020.01.01"}, created_at=ADDED.replace(tzinfo=None))
    assert game_date(game, played_here=True) == (ADDED, "start")


def test_copies_share_a_key_and_different_games_do_not() -> None:
    def key(played_here: bool = False, **changes: object) -> tuple[object, ...]:
        values = {
            "pgn": "",
            "white": "Ann",
            "black": "Bo",
            "owner_color": "white",
            "headers": {"Date": "2026.03.03"},
            "moves": ["e2e4", "e7e5"],
        }
        return game_key(Game(**(values | changes)), played_here=played_here)

    assert key() == key(white="ann")
    others = [
        key(headers={"Date": "2026.03.04"}),
        key(black="Cy"),
        key(moves=["e2e4"]),
        key(headers={"Site": "https://lichess.org/abcdefgh"}),
        key(owner_color="black"),
        key(headers={"Site": "https://lichess.org/abcdefgh"}, owner_color="black"),
        key(played_here=True),
        key(played_here=True),
    ]
    assert len({key(), *others}) == 9
    assert key(headers={"Site": "https://lichess.org/abcdefgh"}, white="A") == others[3]
