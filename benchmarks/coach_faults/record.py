"""Record mistakes from rated games with the engine lines the coach reads.

    uv run python -m benchmarks.coach_faults.record --archive FILE.pgn.zst --positional 80 \
        --engine PATH/stockfish --out FILE.json

The rule, fixed before any lesson was read:

- Games come from a monthly file of the open database, in file order: both ratings 600 to 1600, at
  least 20 half-moves, no error in the game. ``--skip`` leaves out games that another set used.
- In each game, every position is searched for 10,000 positions. A move is a candidate from the
  fifth full move on, when the mover stood within 3 pawns of even and lost between 0.8 and 6 pawns.
- One candidate of each game is drawn with a generator seeded by the game's address.
- Games are taken in order until the coach gives ``--positional`` lessons with a positional reason.

Each mistake is searched as the app does, for 300,000 and for 1 million positions.
"""

import argparse
import asyncio
import io
import json
import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import zstandard

from benchmarks.coach_faults.stored import DEPTHS, line_record, lines_from, write
from spot64.explanations.motifs.lesson import Lines, explain_move
from spot64.explanations.motifs.search import fresh_search, search_lines
from spot64.providers.engine.config import EngineConfig
from spot64.providers.stockfish.pool import EnginePool

SCAN_NODES = 10_000
MATE = 10_000


def games(archive: Path) -> Iterator[chess.pgn.Game]:
    with archive.open("rb") as raw:
        text = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(raw), encoding="utf-8")
        while (game := chess.pgn.read_game(text)) is not None:
            ratings = [game.headers.get(name, "") for name in ("WhiteElo", "BlackElo")]
            if (
                not game.errors
                and all(rating.isdigit() and 600 <= int(rating) <= 1600 for rating in ratings)
                and sum(1 for _ in game.mainline_moves()) >= 20
            ):
                yield game


def record(site: str, fen: str, move: str, lines: dict[int, Lines]) -> dict[str, Any]:
    return {
        "site": site,
        "fen": fen,
        "move": move,
        **{str(nodes): line_record(found) for nodes, found in lines.items()},
    }


async def searched(pool: EnginePool, site: str, fen: str, move: str) -> dict[str, Any]:
    async with pool.acquire() as engine:
        search = fresh_search(engine)
        board, played = chess.Board(fen), chess.Move.from_uci(move)
        lines = {nodes: await search_lines(search, board, played, nodes) for nodes in DEPTHS}
    return record(site, fen, move, lines)


async def mistake(pool: EnginePool, game: chess.pgn.Game) -> tuple[str, str] | None:
    """The drawn mistake of a game, as position and move."""
    board, scores, moves = game.board(), [], list(game.mainline_moves())
    async with pool.acquire() as engine:
        search = fresh_search(engine)
        positions = []
        for move in moves:
            line = await search(board, SCAN_NODES)
            scores.append(line.score)
            positions.append(board.fen())
            board.push(move)
    found = [
        (positions[ply], moves[ply].uci())
        for ply in range(8, len(moves) - 1)
        if abs(scores[ply]) < 300 and 80 <= scores[ply] + scores[ply + 1] <= 600
    ]
    if not found:
        return None
    return random.Random(f"coach:{game.headers['Site']}").choice(found)


async def next_mistake(pool: EnginePool, game: chess.pgn.Game) -> dict[str, Any] | None:
    drawn = await mistake(pool, game)
    return None if drawn is None else await searched(pool, game.headers["Site"], *drawn)


def is_positional(entry: dict[str, Any]) -> bool:
    lines = lines_from(entry[str(DEPTHS[0])])
    move = chess.Move.from_uci(entry["move"])
    return explain_move(chess.Board(entry["fen"]), move, lines).kind == "positional"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--skip", type=int, default=0, help="qualifying games to leave out")
    parser.add_argument("--positional", type=int, required=True)
    parser.add_argument("--first", type=Path, help="mistakes that start the set, as JSON")
    parser.add_argument("--engine", required=True)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    pool = EnginePool(EngineConfig(binary_path=options.engine), options.jobs)
    entries: list[dict[str, Any]] = []
    try:
        if options.first:
            first = json.loads(options.first.read_text(encoding="utf-8"))
            entries += await asyncio.gather(
                *(searched(pool, item.get("site", ""), item["fen"], item["move"]) for item in first)
            )
        wanted = options.positional - sum(map(is_positional, entries))
        source = games(options.archive)
        used = 0
        for _ in range(options.skip):
            next(source)
        while wanted > 0:
            batch = [game for game, _ in zip(source, range(options.jobs * 2), strict=False)]
            found = await asyncio.gather(*(next_mistake(pool, game) for game in batch))
            for entry in found:
                if wanted <= 0:
                    break
                used += 1
                if entry is not None:
                    entries.append(entry)
                    wanted -= is_positional(entry)
            print(f"{used} games, {len(entries)} mistakes, {wanted} positional to go", flush=True)
    finally:
        await pool.close()
    write(options.out, entries)
    print(f"{options.out}: qualifying games {options.skip + 1} to {options.skip + used}")


if __name__ == "__main__":
    asyncio.run(main())
