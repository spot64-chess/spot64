"""How often each mistake type happens per 100 of the player's own moves.

The occurrences come from the saved searches of whole games, not from the lessons a game
kept. A game's weight falls with its age, so the rate follows the player's recent play.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel

from spot64.chess.games.models import Game
from spot64.chess.games.online_import import source_identity

# The decay the skill profile uses.
DECAY_DAYS = 90.0
MINIMUM_GAMES = 3
MINIMUM_MOVES = 100
LATEST_MOVES = 30

DatedBy = Literal["start", "date", "added"]
# MistakeRates.tsx has a sentence for each.
LeftOut = Literal[
    "duplicate", "helped_or_unfinished", "not_fully_analysed", "unknown_side", "variant"
]


class MistakeMove(BaseModel):
    """One of the player's own moves where a mistake was found."""

    game_id: str
    ply: int
    move_number: int
    colour: Literal["white", "black"]
    san: str
    opponent: str
    loss: float | None
    # The day the game counts for, and where it comes from: the game's recorded start, its
    # date, or, when it has neither, the day it was added.
    counted_on: date
    dated_by: DatedBy


class MistakeRate(BaseModel):
    code: str
    name: str
    games: int
    moves: int
    occurrences: int
    # Null until the type has the minimum games and moves.
    per_100_moves: float | None
    interval_95_per_100: tuple[float, float] | None
    # Games whose saved evidence can't say whether this mistake happened. They are not zeros.
    unreadable_games: int
    provisional: bool
    # The newest occurrences first, at most 30.
    latest_moves: list[MistakeMove]


class MistakeRates(BaseModel):
    minimum_games: int = MINIMUM_GAMES
    minimum_moves: int = MINIMUM_MOVES
    decay_days: float = DECAY_DAYS
    games: int
    moves: int
    dated_by: dict[DatedBy, int]
    # The player's other games by the reason they are not counted.
    left_out: dict[LeftOut, int]
    rates: list[MistakeRate]


@dataclass(frozen=True)
class CountedGame:
    """A fully analysed game: its date, the player's moves and the mistakes found in it."""

    when: datetime
    dated_by: DatedBy
    owner_moves: int
    occurrences: Mapping[str, int]
    # The types the saved evidence can decide.
    supported: frozenset[str]
    provisional: frozenset[str] = frozenset()
    moves: Mapping[str, Sequence[MistakeMove]] = field(default_factory=dict)


def game_date(game: Game, *, played_here: bool) -> tuple[datetime, DatedBy]:
    """When the game was played, as far as it says. A date in the future is not believed."""
    added = game.created_at
    added = added.replace(tzinfo=UTC) if added.tzinfo is None else added.astimezone(UTC)
    if played_here:
        return added, "start"
    day = game.headers.get("UTCDate", "")
    options: tuple[tuple[str, str, DatedBy], ...] = (
        (f"{day} {game.headers.get('UTCTime', '')}", "%Y.%m.%d %H:%M:%S", "start"),
        (day, "%Y.%m.%d", "date"),
        (game.headers.get("Date", ""), "%Y.%m.%d", "date"),
    )
    for text, layout, source in options:
        try:
            when = datetime.strptime(text, layout).replace(tzinfo=UTC)
        except ValueError:
            continue
        if when <= datetime.now(UTC):
            return when, source
    return added, "added"


def game_key(game: Game, *, played_here: bool) -> tuple[object, ...]:
    """The same for two copies of one game, analysed for the same side.

    A game saved again for the other side adds that side's moves. Two games played in Spot64
    are never the same.
    """
    if played_here:
        return (game.id,)
    identity = source_identity(game.headers)
    if identity is not None:
        return (identity, game.owner_color)
    day = game.headers.get("UTCDate") or game.headers.get("Date")
    players = (game.white.casefold(), game.black.casefold())
    return (*players, day, game.owner_color, *game.moves)


def weighted_rate(
    samples: Iterable[tuple[datetime, int, int]],
) -> tuple[float, tuple[float, float]]:
    """Occurrences per move over (date, moves, occurrences), and a 95% interval.

    The weights leave fewer effective moves, ``(sum wn)^2 / sum w^2n``. The interval is
    Byar's for a Poisson count over that many moves.
    """
    rows = [row for row in samples if row[1]]
    # Measured from the newest game: only the ratios of the weights matter, and very old
    # games alone must not all vanish.
    newest = max(when for when, _, _ in rows)
    weighted = [
        (math.exp(-(newest - when).total_seconds() / 86_400 / DECAY_DAYS), moves, found)
        for when, moves, found in rows
    ]
    exposure = sum(weight * moves for weight, moves, _ in weighted)
    rate = sum(weight * found for weight, _, found in weighted) / exposure
    effective = exposure**2 / sum(weight**2 * moves for weight, moves, _ in weighted)
    z, count = 1.959963984540054, rate * effective
    low = max(0.0, 1 - 1 / (9 * count) - z / (3 * math.sqrt(count))) ** 3 * count if count else 0.0
    more = count + 1
    high = (1 - 1 / (9 * more) + z / (3 * math.sqrt(more))) ** 3 * more
    return rate, (low / effective, high / effective)


def mistake_rates(
    names: Mapping[str, str], games: Sequence[CountedGame], left_out: Mapping[LeftOut, int]
) -> MistakeRates:
    """The rate of every type in ``names``, the most frequent first."""
    rates = []
    for code, name in names.items():
        counted = [game for game in games if code in game.supported]
        moves = sum(game.owner_moves for game in counted)
        rate = interval = None
        if len(counted) >= MINIMUM_GAMES and moves >= MINIMUM_MOVES:
            per_move, (low, high) = weighted_rate(
                (game.when, game.owner_moves, game.occurrences.get(code, 0)) for game in counted
            )
            rate, interval = per_move * 100, (low * 100, high * 100)
        shown = [move for game in counted for move in game.moves.get(code, ())]
        shown.sort(key=lambda move: (move.game_id, move.ply))
        shown.sort(key=lambda move: move.counted_on, reverse=True)
        rates.append(
            MistakeRate(
                code=code,
                name=name,
                games=len(counted),
                moves=moves,
                occurrences=sum(game.occurrences.get(code, 0) for game in counted),
                per_100_moves=rate,
                interval_95_per_100=interval,
                unreadable_games=len(games) - len(counted),
                provisional=any(code in game.provisional for game in counted),
                latest_moves=shown[:LATEST_MOVES],
            )
        )
    rates.sort(key=lambda rate: (-(rate.per_100_moves or 0.0), -rate.occurrences, rate.name))
    return MistakeRates(
        games=len(games),
        moves=sum(game.owner_moves for game in games),
        dated_by=dict(Counter(game.dated_by for game in games)),
        left_out={reason: count for reason, count in left_out.items() if count},
        rates=rates,
    )
