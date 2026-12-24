"""What a position of the blind transfer test must satisfy.

The rules read recorded engine scores, never an engine, so the same file always gives
the same answer. `build.py` chooses positions with them and
`tests/unit/test_transfer_probes.py` checks the shipped file.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

import chess

from spot64.content.transfer_probes import ProbePosition, SetNumber
from spot64.learning.evidence.composer import (
    PIECE_VALUES,
    exchange_material_gain,
    hanging_piece_proof,
    is_compensated_recapture,
    knight_fork_targets,
    line_material_gain,
)
from spot64.learning.tolerance import SOUND_MOVE_WIN_PROBABILITY_LOSS, win_probability

RECORDED = Path(__file__).with_name("recorded")
MANIFEST = RECORDED / "manifest.json"
ENGINES = ("stockfish-18", "caissa-2.0")

HANGING = "board_awareness.hanging_piece"
THREAT = "threat_processing.missed_direct_threat"
MATE = "threat_processing.allowed_mate"
FORK = "tactics.fork.knight"
CAPTURE = "threat_processing.missed_capture"
CHECK = "threat_processing.missed_check"
# In the order in which Spot64 names them when one move does several
# (`arbitrate_diagnoses`).
FIND_IDEAS = (FORK, CAPTURE, CHECK)
AVOID_IDEAS = (HANGING, THREAT, MATE)

MINIMUM_PIECES = 8
MINIMUM_LEGAL_MOVES = 10
# Winning chances from 0 to 1, for the side to move.
NOT_LOST = 0.40
# A wrong move gives up at least this much. Between this and the loss Spot64 still calls
# sound, the answer would be a matter of opinion.
CLEAR_LOSS = 0.20
# The share of the wrong moves that must make the measured mistake.
SAME_MISTAKE_SHARE = 0.60
# Spot64 names a missed check only when the check is worth this much (centipawns).
WINNING_CHECK_CP = 300
SAFE_NOT_WINNING = 0.75
SAFE_SOUND_MOVES = 3
# Nothing special is needed in a safe position, and yet a mistake is possible.
SAFE_ACCEPTED_SHARE = 0.50
SAFE_FAILING_SHARE = 0.20

SETS: tuple[SetNumber, ...] = (1, 2, 3)
PER_IDEA_AND_SET = 10
SAFE_PER_SET = 20
MINIMUM_DIFFERENT_SQUARES = 10
MAXIMUM_RATING_GAP = 15
MAXIMUM_PIECES_GAP = 2.0
MAXIMUM_LEGAL_MOVES_GAP = 3.0


@dataclass(frozen=True, slots=True)
class ScoredMove:
    """One legal move, its score for the side to move and the engine's line after it."""

    uci: str
    score_cp: int | None
    score_mate: int | None
    reply: tuple[str, ...]

    @property
    def chances(self) -> float:
        value = win_probability({"score_cp": self.score_cp, "score_mate": self.score_mate})
        if value is None:
            raise ValueError(f"{self.uci} has no score")
        return value

    def to_row(self) -> list[Any]:
        return [self.uci, self.score_cp, self.score_mate, " ".join(self.reply)]

    @classmethod
    def from_row(cls, row: Sequence[Any]) -> ScoredMove:
        uci, score_cp, score_mate, reply = row
        return cls(uci, score_cp, score_mate, tuple(reply.split()))


class Search:
    """One engine's scores for the legal moves of one position."""

    def __init__(self, moves: Iterable[ScoredMove]) -> None:
        self.moves = {move.uci: move for move in moves}
        self.best = max(move.chances for move in self.moves.values())
        self.loss = {uci: self.best - move.chances for uci, move in self.moves.items()}
        self.sound = {
            uci for uci, loss in self.loss.items() if loss <= SOUND_MOVE_WIN_PROBABILITY_LOSS
        }
        self.failing = {uci for uci, loss in self.loss.items() if loss >= CLEAR_LOSS}


def read_searches(folder: Path = RECORDED) -> dict[str, dict[str, Search]]:
    """The recorded searches by position id, then engine."""
    searches: dict[str, dict[str, Search]] = defaultdict(dict)
    for engine in ENGINES:
        with (folder / f"{engine}.jsonl").open(encoding="utf-8") as lines:
            for line in lines:
                record = json.loads(line)
                searches[record["id"]][engine] = Search(map(ScoredMove.from_row, record["moves"]))
    return dict(searches)


def mistake(board: chess.Board, move: ScoredMove) -> str | None:
    """The "failed to avoid it" mistake a wrong move makes, by Spot64's own rules."""
    if move.score_mate is not None and -3 <= move.score_mate < 0:
        return MATE
    played = chess.Move.from_uci(move.uci)
    after = board.copy(stack=False)
    after.push(played)
    reply = list(move.reply)
    hanging = hanging_piece_proof(after, board.turn, reply)
    if hanging is not None and not is_compensated_recapture(
        board, played, hanging["hanging_square"]
    ):
        return HANGING
    if reply and after.is_capture(chess.Move.from_uci(reply[0])) and _wins_exchange(after, reply):
        return THREAT
    return None


def mistake_share(board: chess.Board, search: Search, idea: str) -> float:
    wrong = [move for uci, move in search.moves.items() if uci not in search.sound]
    return sum(mistake(board, move) == idea for move in wrong) / len(wrong) if wrong else 0.0


def _wins_exchange(board: chess.Board, line: list[str]) -> bool:
    return (line_material_gain(board, line) or 0) >= 1 and (
        exchange_material_gain(board, line) or 0
    ) >= 1


def is_quiet(board: chess.Board, move: chess.Move) -> bool:
    return not (board.is_capture(move) or board.gives_check(move) or move.promotion)


def inviting_captures(board: chess.Board) -> set[chess.Move]:
    """Captures that look good at first sight: a more valuable or an unprotected piece."""
    found = set()
    for move in board.generate_legal_captures():
        victim, taker = board.piece_at(move.to_square), board.piece_at(move.from_square)
        if victim is None or taker is None or victim.piece_type == chess.PAWN:
            continue
        cheaper = PIECE_VALUES.get(taker.piece_type, 99) < PIECE_VALUES[victim.piece_type]
        if cheaper or not board.is_attacked_by(victim.color, move.to_square):
            found.add(chess.Move(move.from_square, move.to_square))
    return found


def threatened(board: chess.Board) -> set[chess.Move]:
    """Inviting captures the opponent would have if it were their move."""
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return inviting_captures(passed)


def ignores_threat(board: chess.Board, moves: Iterable[str]) -> bool:
    """Whether one of the moves leaves a threatened piece looking just as loose."""
    threats = threatened(board)
    for uci in moves if threats else ():
        after = board.copy(stack=False)
        after.push_uci(uci)
        if threats & inviting_captures(after):
            return True
    return False


def is_tempting(board: chess.Board, uci: str, kind: str) -> bool:
    move = chess.Move.from_uci(uci)
    if kind == "fork":
        return len(knight_fork_targets(board, move)) >= 2
    if kind == "capture":
        return move in inviting_captures(board)
    return kind == "check" and board.gives_check(move)


def position_problems(position: ProbePosition, searches: Mapping[str, Search]) -> list[str]:
    """Why the position can't be used; empty when it can."""
    board = chess.Board(position.fen)
    if not board.is_valid() or board.fen() != position.fen:
        return ["not a legal position in its standard form"]
    legal = {move.uci() for move in board.legal_moves}
    if set(searches) != set(ENGINES) or any(set(s.moves) != legal for s in searches.values()):
        return ["not every legal move is scored by both engines"]
    problems = []
    if chess.popcount(board.occupied) < MINIMUM_PIECES:
        problems.append("too few pieces")
    if board.is_check():
        problems.append("the side to move is in check")
    if len(legal) < MINIMUM_LEGAL_MOVES:
        problems.append("too few legal moves")
    for engine, search in searches.items():
        found = (
            _safe_problems(position, search)
            if position.idea is None
            else _idea_problems(position, position.idea, board, search)
        )
        if search.best < NOT_LOST:
            found.append("lost for the side to move")
        problems += [f"{engine}: {problem}" for problem in found]
    if position.idea is None:
        problems += _decoy_problems(position, board, searches)
    elif position.idea in AVOID_IDEAS and not is_quiet(
        board, chess.Move.from_uci(position.accepted_moves[0])
    ):
        problems.append("the safe move is a capture, a check or a promotion")
    return problems


def _idea_problems(
    position: ProbePosition, idea: str, board: chess.Board, search: Search
) -> list[str]:
    problems = []
    if search.sound != set(position.accepted_moves) or len(search.sound) != 1:
        problems.append("the accepted move is not the only good one")
    if len(search.sound) + len(search.failing) != len(search.moves):
        problems.append("a move is neither good nor clearly wrong")
    found = _found_idea(board, search.moves[position.accepted_moves[0]])
    if found != (idea if idea in FIND_IDEAS else None):
        problems.append("missing the accepted move would be another lesson")
    if idea in AVOID_IDEAS and mistake_share(board, search, idea) < SAME_MISTAKE_SHARE:
        problems.append("too few wrong moves make the measured mistake")
    return problems


def _found_idea(board: chess.Board, answer: ScoredMove) -> str | None:
    """The lesson Spot64 would give for missing the move."""
    move = chess.Move.from_uci(answer.uci)
    winning = (answer.score_mate or 0) > 0 or (answer.score_cp or 0) >= WINNING_CHECK_CP
    return found_idea(board, [answer.uci, *answer.reply], board.gives_check(move) and winning)


def found_idea(board: chess.Board, line: list[str], winning_check: bool) -> str | None:
    move = chess.Move.from_uci(line[0])
    wins = (line_material_gain(board, line) or 0) >= 1
    if wins and len(knight_fork_targets(board, move)) >= 2:
        return FORK
    if board.is_capture(move) and _wins_exchange(board, line):
        return CAPTURE
    return CHECK if winning_check else None


def _safe_problems(position: ProbePosition, search: Search) -> list[str]:
    problems = []
    if set(position.accepted_moves) != search.moves.keys() - search.failing:
        problems.append("the accepted moves are not exactly those that don't clearly fail")
    if search.best > SAFE_NOT_WINNING:
        problems.append("already winning")
    if len(search.sound) < SAFE_SOUND_MOVES:
        problems.append("too few good moves")
    if len(position.accepted_moves) < SAFE_ACCEPTED_SHARE * len(search.moves):
        problems.append("too many moves fail")
    if len(search.failing) < SAFE_FAILING_SHARE * len(search.moves):
        problems.append("too few moves fail")
    return problems


def _decoy_problems(
    position: ProbePosition, board: chess.Board, searches: Mapping[str, Search]
) -> list[str]:
    kind, tempting = position.safe_kind, position.tempting_move
    if kind == "attacked":
        sound = set.intersection(*(search.sound for search in searches.values()))
        return [] if ignores_threat(board, sound) else ["no piece only looks attacked"]
    if kind is None or tempting is None or not is_tempting(board, tempting, kind):
        return ["the tempting move does not look like the idea"]
    return [] if tempting not in position.accepted_moves else ["the tempting move is accepted"]


def different_squares(first: chess.Board, second: chess.Board) -> int:
    pieces, others = first.piece_map(), second.piece_map()
    return sum(pieces.get(square) != others.get(square) for square in pieces.keys() | others.keys())


def collection_problems(positions: Sequence[ProbePosition]) -> list[str]:
    """Why the positions can't be used together; empty when they can."""
    problems = []
    for field in ("id", "puzzle_id"):
        counts = Counter(getattr(position, field) for position in positions)
        problems += [f"{field} {value} repeats" for value, count in counts.items() if count > 1]
    boards = [(position.id, chess.Board(position.fen)) for position in positions]
    problems += [
        f"{first} and {second} are nearly the same position"
        for (first, board), (second, other) in itertools.combinations(boards, 2)
        if different_squares(board, other) < MINIMUM_DIFFERENT_SQUARES
    ]
    sizes = Counter((position.idea, position.test_set) for position in positions)
    expected = {
        (idea, test_set): PER_IDEA_AND_SET if idea is not None else SAFE_PER_SET
        for idea in (*FIND_IDEAS, *AVOID_IDEAS, None)
        for test_set in SETS
    }
    if sizes != expected:
        return [*problems, f"wrong number of positions per idea and set: {dict(sizes)}"]
    decoys = Counter(
        (position.test_set, position.safe_kind == "attacked")
        for position in positions
        if position.idea is None
    )
    if len(set(decoys.values())) != 1 or len(decoys) != 2 * len(SETS):
        problems.append(f"the two kinds of safe position are not balanced: {dict(decoys)}")
    ratings = {
        group: mean(
            position.rating
            for position in positions
            if position.rating is not None and (position.idea, position.test_set) == group
        )
        for group in expected
        if group[0] is not None
    }
    if max(ratings.values()) - min(ratings.values()) > MAXIMUM_RATING_GAP:
        problems.append(f"the sets differ in difficulty: {ratings}")
    for name, limit, values in (
        ("pieces", MAXIMUM_PIECES_GAP, [chess.popcount(board.occupied) for _, board in boards]),
        ("legal moves", MAXIMUM_LEGAL_MOVES_GAP, [b.legal_moves.count() for _, b in boards]),
    ):
        for test_set in SETS:
            safe, rated = (
                mean(
                    value
                    for value, position in zip(values, positions, strict=True)
                    if position.test_set == test_set and (position.idea is None) == is_safe
                )
                for is_safe in (True, False)
            )
            if abs(safe - rated) > limit:
                problems.append(f"safe positions of set {test_set} stand out by their {name}")
    return problems
