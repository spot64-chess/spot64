"""Choose the positions of the blind transfer test (#648).

Reads the catalogue file that `spot64-cli puzzles import --download` saves, sorts its positions with
Spot64's own mistake rules, has both bundled engines score every legal move, and writes
`src/spot64/content/transfer_probes.json` and the scores in `benchmarks/transfer_probes/recorded`.
Nothing is drawn at random: candidates are taken in the order of a hash of their puzzle id.
The same catalogue file and engines give the same positions.

Commit the code first, because the manifest names the commit. Run (about half an hour on ten
cores):

    uv run python -m benchmarks.transfer_probes.build CATALOGUE.csv.zst \\
        --stockfish PATH --caissa PATH
"""

from __future__ import annotations

import argparse
import atexit
import csv
import hashlib
import heapq
import io
import itertools
import json
import multiprocessing
import os
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import chess
import chess.engine
import zstandard

from benchmarks.transfer_probes.rules import (
    AVOID_IDEAS,
    ENGINES,
    FIND_IDEAS,
    MANIFEST,
    MINIMUM_DIFFERENT_SQUARES,
    MINIMUM_LEGAL_MOVES,
    MINIMUM_PIECES,
    PER_IDEA_AND_SET,
    RECORDED,
    SAFE_PER_SET,
    SETS,
    ScoredMove,
    Search,
    collection_problems,
    different_squares,
    found_idea,
    is_quiet,
    is_tempting,
    mistake_share,
    position_problems,
    threatened,
)
from spot64.content.puzzle_import import ImportFilters
from spot64.content.transfer_probes import PROBES_PATH, ProbePosition, SafeKind, SetNumber

RATINGS = range(1000, 1600)
BAND = 100
FIRST_NODES = 200_000
NODES = 2_000_000
HASH_MB = 64
REPLY_PLIES = 7
PER_IDEA = PER_IDEA_AND_SET * len(SETS)
# How many candidates go to the engines: per rating band for ideas, in all for safe positions.
FIND_PER_BAND = 30
AVOID_PER_BAND = 40
SAFE_SEARCHED: dict[SafeKind, int] = {
    "fork": 1000,
    "capture": 4800,
    "check": 1500,
    "attacked": 18_000,
}
SAFE_CHECKED = 160
SAFE_CHOSEN: dict[SafeKind, int] = {"fork": 10, "capture": 10, "check": 10, "attacked": 30}
AVOID = "avoid"
ROOT = Path(__file__).resolve().parents[2]
# Everything that decides which positions are chosen.
CODE = (
    "benchmarks/transfer_probes/build.py",
    "benchmarks/transfer_probes/rules.py",
    "src/spot64/content/puzzle_import.py",
    "src/spot64/content/transfer_probes.py",
    "src/spot64/learning/evidence/composer.py",
    "src/spot64/learning/tolerance.py",
)


@dataclass(frozen=True, slots=True)
class Candidate:
    # An idea to find, "avoid" until the engines say which mistake threatens, or a safe kind.
    pool: str
    puzzle_id: str
    game: str
    rating: int
    fen: str
    move: str

    @property
    def order(self) -> str:
        return hashlib.sha256(f"transfer-probes-v1:{self.puzzle_id}".encode()).hexdigest()

    @property
    def is_safe(self) -> bool:
        return self.pool in SAFE_CHOSEN


def catalogue_rows(path: Path) -> Iterator[dict[str, str]]:
    """Well-tested puzzles of the rating range, without those a normal import adds."""
    filters, imported = ImportFilters(), 0
    with path.open("rb") as compressed:
        stream = zstandard.ZstdDecompressor().stream_reader(compressed)
        for row in csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8", newline="")):
            if (
                int(row["RatingDeviation"]) > filters.max_rating_deviation
                or int(row["Popularity"]) < filters.min_popularity
                or int(row["NbPlays"]) < filters.min_plays
            ):
                continue
            rating = int(row["Rating"])
            if filters.min_rating <= rating <= filters.max_rating and imported < filters.limit:
                imported += 1
            elif rating in RATINGS:
                yield row


def classify(row: dict[str, str]) -> list[Candidate]:
    """The pools a puzzle belongs to: its own start, and the position before the mistake."""
    before = chess.Board(row["FEN"])
    moves = row["Moves"].split()
    mistake, line = chess.Move.from_uci(moves[0]), moves[1:]
    start = before.copy(stack=False)
    start.push(mistake)
    themes = set(row["Themes"].split())
    game = row["GameUrl"].split("/game/")[1].split("#")[0].split("/")[0]
    source = (row["PuzzleId"], game, int(row["Rating"]))
    pools = []
    if _is_usable(start):
        pool = _idea_pool(start, line, themes)
        if pool is not None:
            pools.append(Candidate(pool, *source, start.fen(), line[0]))
    if _is_usable(before):
        kind = next(
            (kind for kind in ("fork", "capture", "check") if is_tempting(before, moves[0], kind)),
            None,
        )
        if kind is None and threatened(before):
            kind = "attacked"
        if kind is not None:
            pools.append(Candidate(kind, *source, before.fen(), moves[0]))
    return pools


def _is_usable(board: chess.Board) -> bool:
    return (
        chess.popcount(board.occupied) >= MINIMUM_PIECES
        and not board.is_check()
        and board.legal_moves.count() >= MINIMUM_LEGAL_MOVES
    )


def _idea_pool(board: chess.Board, line: list[str], themes: set[str]) -> str | None:
    """The idea the first move carries out, or "avoid" for a quiet defensive move."""
    move = chess.Move.from_uci(line[0])
    winning_check = board.gives_check(move) and bool(themes & {"crushing", "mate"})
    idea = found_idea(board, line, winning_check)
    if idea is None and "defensiveMove" in themes and is_quiet(board, move):
        return AVOID
    return idea


def _classify_all(rows: Sequence[dict[str, str]]) -> list[Candidate]:
    return [candidate for row in rows for candidate in classify(row)]


def _bucket(candidate: Candidate) -> tuple[str, int, int | None]:
    """The candidate's sampling group and the group's size; None keeps every candidate."""
    if candidate.is_safe:
        return candidate.pool, 0, SAFE_SEARCHED[cast(SafeKind, candidate.pool)]
    band = candidate.rating // BAND
    return candidate.pool, band, None if candidate.pool == AVOID else FIND_PER_BAND


def scan(path: Path, processes: int) -> tuple[list[Candidate], Counter[str]]:
    counts: Counter[str] = Counter()
    groups: dict[tuple[str, int, int | None], list[Candidate]] = defaultdict(list)
    with multiprocessing.Pool(processes) as pool:
        # A pool reads its input ahead, so it gets the catalogue in bounded parts.
        for part in itertools.batched(catalogue_rows(path), 200_000):
            for candidates in pool.imap(_classify_all, itertools.batched(part, 2000)):
                for candidate in candidates:
                    counts[candidate.pool] += 1
                    groups[_bucket(candidate)].append(candidate)
            for (_, _, size), group in groups.items():
                group[:] = first(group, size)
    chosen = itertools.chain.from_iterable(groups.values())
    return sorted(chosen, key=lambda c: (c.pool, c.order)), counts


def first(candidates: Iterable[Candidate], size: int | None) -> list[Candidate]:
    if size is None:
        return sorted(candidates, key=lambda c: c.order)
    return heapq.nsmallest(size, candidates, key=lambda c: c.order)


_engine: chess.engine.SimpleEngine | None = None


def _start_engine(binary: str) -> None:
    global _engine
    _engine = chess.engine.SimpleEngine.popen_uci(binary, timeout=60)
    _engine.configure({"Threads": 1, "Hash": HASH_MB})
    atexit.register(_engine.quit)


def _score(job: tuple[str, int]) -> list[list[Any]]:
    assert _engine is not None
    fen, nodes = job
    board = chess.Board(fen)
    legal = board.legal_moves.count()
    depths: dict[int, dict[str, list[Any]]] = defaultdict(dict)
    # A new game per position empties the engine's memory, so the order can't matter.
    limit = chess.engine.Limit(nodes=nodes)
    with _engine.analysis(board, limit, multipv=legal, game=object()) as reports:
        for info in reports:
            if "score" in info and info.get("pv") and "depth" in info:
                score = info["score"].pov(board.turn)
                line = [move.uci() for move in info["pv"]]
                move = ScoredMove(
                    line[0], score.score(), score.mate(), tuple(line[1 : 1 + REPLY_PLIES])
                )
                depths[info["depth"]][move.uci] = move.to_row()
    # The node limit cuts the last depth short: some moves would keep an older score and
    # others appear twice. The deepest finished depth scores every move alike.
    finished = max(depth for depth, moves in depths.items() if len(moves) == legal)
    return sorted(depths[finished].values())


def score(fens: Sequence[str], binary: Path, nodes: int, processes: int) -> dict[str, Search]:
    with multiprocessing.Pool(processes, _start_engine, (str(binary),)) as pool:
        rows = pool.map(_score, [(fen, nodes) for fen in fens], chunksize=1)
    return {
        fen: Search(map(ScoredMove.from_row, moves)) for fen, moves in zip(fens, rows, strict=True)
    }


def draft(candidate: Candidate, search: Search, idea: str | None) -> ProbePosition:
    safe_kind = cast(SafeKind, candidate.pool) if candidate.is_safe else None
    board = chess.Board(candidate.fen)
    accepted = (
        [move.uci() for move in board.legal_moves if move.uci() not in search.failing]
        if safe_kind
        else [candidate.move]
    )
    return ProbePosition(
        # Opaque, because the player's browser sees it.
        id="probe-" + hashlib.sha256(candidate.fen.encode()).hexdigest()[:12],
        fen=candidate.fen,
        accepted_moves=tuple(sorted(accepted)),
        test_set=1,
        puzzle_id=candidate.puzzle_id,
        idea=idea,
        rating=None if safe_kind else candidate.rating,
        safe_kind=safe_kind,
        tempting_move=candidate.move if safe_kind not in (None, "attacked") else None,
    )


def shortlist(
    candidates: Sequence[Candidate], searches: dict[str, Search]
) -> list[tuple[Candidate, str | None]]:
    """What the short search leaves for the long ones, with the idea each would measure."""
    groups: dict[tuple[str, int], list[tuple[Candidate, str | None]]] = defaultdict(list)
    for candidate in candidates:
        search, board = searches[candidate.fen], chess.Board(candidate.fen)
        idea: str | None = None if candidate.is_safe else candidate.pool
        if candidate.pool == AVOID:
            shares = {idea: mistake_share(board, search, idea) for idea in AVOID_IDEAS}
            idea = max(shares, key=lambda name: shares[name])
        problems = position_problems(draft(candidate, search, idea), dict.fromkeys(ENGINES, search))
        if not problems:
            band = 0 if candidate.is_safe else candidate.rating // BAND
            groups[idea or candidate.pool, band].append((candidate, idea))
    kept = []
    for (name, _), group in sorted(groups.items()):
        size = SAFE_CHECKED if name in SAFE_CHOSEN else AVOID_PER_BAND
        kept += group[: 2 * size if name == "attacked" else size]
    return kept


class Selection:
    """Chosen positions, from different games and never near copies of each other."""

    def __init__(self) -> None:
        self.positions: list[ProbePosition] = []
        self._games: set[str] = set()
        self._boards: list[chess.Board] = []

    def add(
        self, options: Iterable[tuple[Candidate, ProbePosition]], test_set: SetNumber
    ) -> ProbePosition:
        for candidate, position in options:
            board = chess.Board(position.fen)
            if candidate.game not in self._games and all(
                different_squares(board, other) >= MINIMUM_DIFFERENT_SQUARES
                for other in self._boards
            ):
                self._games.add(candidate.game)
                self._boards.append(board)
                self.positions.append(position.model_copy(update={"test_set": test_set}))
                return position
        raise SystemExit("not enough positions; search more candidates")


def choose(passed: Sequence[tuple[Candidate, ProbePosition]]) -> list[ProbePosition]:
    ideas: dict[str, list[tuple[Candidate, ProbePosition]]] = defaultdict(list)
    safe: dict[SafeKind, list[tuple[Candidate, ProbePosition]]] = defaultdict(list)
    for item in passed:
        if item[1].idea is not None:
            ideas[item[1].idea].append(item)
        elif item[1].safe_kind is not None:
            safe[item[1].safe_kind].append(item)
    # The scarcest idea sets the ratings, because it has the least choice.
    order = sorted((*FIND_IDEAS, *AVOID_IDEAS), key=lambda idea: (len(ideas[idea]), idea))
    scarcest = sorted(candidate.rating for candidate, _ in ideas[order[0]])
    targets = [scarcest[i * len(scarcest) // PER_IDEA] for i in range(PER_IDEA)]
    selection = Selection()
    for idea in order:
        for index, target in enumerate(targets):
            # Each three neighbouring ratings go to the three sets, in a different order.
            test_set = SETS[(index + index // len(SETS)) % len(SETS)]
            selection.add(
                sorted(ideas[idea], key=lambda item: (abs(item[0].rating - target), item[0].order)),
                test_set,
            )
    # Each safe position is the one that looks most like a rated position of its own set.
    # Taking the middle one of each three, from the emptiest board to the fullest, keeps the
    # average; the stride of 7 gives every kind both empty and full boards.
    models = {
        test_set: sorted(
            (_look(p.fen) for p in selection.positions if p.test_set == test_set),
            key=lambda look: look[1:],
        )[1::3]
        for test_set in SETS
    }
    kinds = [kind for kind, count in SAFE_CHOSEN.items() for _ in range(count)]
    for index, kind in enumerate(kinds):
        test_set = SETS[index % len(SETS)]
        turn, pieces, legal = models[test_set][index // len(SETS) * 7 % SAFE_PER_SET]
        selection.add(
            sorted(
                safe[kind],
                key=lambda item: (
                    (look := _look(item[1].fen))[0] != turn,
                    abs(look[1] - pieces) + abs(look[2] - legal),
                    item[0].order,
                ),
            ),
            test_set,
        )
    return sorted(selection.positions, key=lambda position: position.id)


def _look(fen: str) -> tuple[bool, int, int]:
    board = chess.Board(fen)
    return board.turn, chess.popcount(board.occupied), board.legal_moves.count()


def write(
    positions: Sequence[ProbePosition],
    searches: dict[str, dict[str, Search]],
    run: dict[str, Any],
) -> None:
    """The positions, both engines' scores and the manifest of the run that made them."""
    lines = [
        json.dumps(position.model_dump(mode="json", exclude_none=True)) for position in positions
    ]
    PROBES_PATH.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")
    RECORDED.mkdir(exist_ok=True)
    written = [PROBES_PATH]
    for engine in ENGINES:
        rows = []
        for position in positions:
            moves = [move.to_row() for move in searches[engine][position.fen].moves.values()]
            rows.append(json.dumps({"id": position.id, "moves": moves}, separators=(",", ":")))
        written.append(RECORDED / f"{engine}.jsonl")
        written[-1].write_text("\n".join(rows) + "\n", encoding="utf-8")
    manifest = {**run, "sha256": {path.name: digest(path) for path in written}}
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def committed_code(files: Iterable[str]) -> dict[str, Any]:
    """The commit and the digests of the code behind a result. Refuses uncommitted code."""

    def git(*arguments: str) -> str:
        return subprocess.check_output(("git", *arguments), cwd=ROOT, text=True).strip()

    if git("status", "--porcelain", "--", "src/*.py", "benchmarks/*.py"):
        raise SystemExit("commit the code first")
    return {
        "commit": git("rev-parse", "HEAD"),
        "code_sha256": {name: digest(ROOT / name) for name in files},
    }


def identity(catalogue: Path, binaries: dict[str, Path]) -> dict[str, Any]:
    """What decided the result."""
    code = committed_code(CODE)
    engines = {}
    for name, binary in binaries.items():
        with chess.engine.SimpleEngine.popen_uci(str(binary)) as engine:
            networks = sorted((*binary.parent.glob("*.nnue"), *binary.parent.glob("*.pnn")))
            engines[name] = {
                "engine_name": engine.id["name"],
                "binary_sha256": digest(binary),
                "network_sha256": {path.name: digest(path) for path in networks},
            }
    return {
        "catalogue_sha256": digest(catalogue),
        **code,
        "search": {
            "first_nodes": FIRST_NODES,
            "nodes": NODES,
            "threads": 1,
            "hash_mb": HASH_MB,
            "reset": "ucinewgame before each position",
        },
        "engines": engines,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogue", type=Path)
    parser.add_argument("--stockfish", type=Path, required=True)
    parser.add_argument("--caissa", type=Path, required=True)
    parser.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    arguments = parser.parse_args()
    binaries = dict(zip(ENGINES, (arguments.stockfish, arguments.caissa), strict=True))
    processes = arguments.processes

    run = identity(arguments.catalogue, binaries)
    candidates, in_catalogue = scan(arguments.catalogue, processes)
    print("in the catalogue", dict(sorted(in_catalogue.items())), flush=True)
    fens = list(dict.fromkeys(candidate.fen for candidate in candidates))
    kept = shortlist(candidates, score(fens, binaries[ENGINES[0]], FIRST_NODES, processes))
    fens = list(dict.fromkeys(candidate.fen for candidate, _ in kept))
    searches = {engine: score(fens, path, NODES, processes) for engine, path in binaries.items()}
    passed: list[tuple[Candidate, ProbePosition]] = []
    reasons: dict[str, Counter[str]] = defaultdict(Counter)
    for candidate, idea in kept:
        found = {engine: searches[engine][candidate.fen] for engine in ENGINES}
        position = draft(candidate, found[ENGINES[0]], idea)
        problems = position_problems(position, found)
        reasons[idea or candidate.pool][problems[0] if problems else "passed"] += 1
        if not problems:
            passed.append((candidate, position))
    for name, reason in sorted(reasons.items()):
        print(name, dict(reason), flush=True)
    positions = choose(passed)
    if problems := collection_problems(positions):
        raise SystemExit("\n".join(problems))
    run["counts"] = {
        "in_catalogue": dict(sorted(in_catalogue.items())),
        "short_search": dict(sorted(Counter(c.pool for c in candidates).items())),
        "long_searches": {name: reason.total() for name, reason in sorted(reasons.items())},
        "passed": {name: reason["passed"] for name, reason in sorted(reasons.items())},
    }
    write(positions, searches, run)


if __name__ == "__main__":
    main()
