"""One lesson for one move: what it cost, what to play instead, and the reason.

Two boards decide the reason: the board after the played move and the board after the best move,
each with the reply. Mate and material are plain statements read from the lines. Otherwise the
positional motifs that differ between the two boards are the reason.

Pure: the caller searches the lines (`search.py`) and this module starts no engine.
"""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF
from spot64.explanations.motifs.motif_rules import NAMES as POSITIONAL
from spot64.explanations.motifs.motif_rules import Hit, View, names
from spot64.explanations.motifs.tactic_rules import NAMES as TACTICAL
from spot64.explanations.motifs.tactic_rules import classify
from spot64.explanations.motifs.wording import listed
from spot64.learning.tolerance import win_probability

MATE = 10_000
FORCED_MATE = MATE - 100
# A move is a mistake when the chance to win drops by this much. Below the review's own limit
# (`SOUND_MOVE_WIN_PROBABILITY_LOSS`), because the review has already picked the move and the
# longer search here only takes back what it got wrong.
MISTAKE = 0.05
DECIDED = 0.15  # with a smaller chance than this, the game is lost
PLIES = 2  # compare the boards after the move and the reply
COUNTED = 10  # half-moves of a line in which material is counted
SHOWN = 6  # half-moves of a line in which tactics are named
MINOR = chess.BISHOP  # stands for a knight too: a lesson calls both "a piece"
VALUE = {chess.PAWN: 1, MINOR: 3, chess.ROOK: 5, chess.QUEEN: 9}
NUMBER = {1: "a", 2: "two", 3: "three"}
# Motifs that judge the whole position. The score already says that, so no lesson names them.
JUDGEMENT = {*range(91, 101), *range(106, 116)}

UNPROTECTED = {1, 2}  # tactics about how well one piece is protected

type Kind = Literal["fine", "missed tactic", "tactical", "positional"]
type MotifKey = tuple[int, bool]


@dataclass(frozen=True)
class Line:
    """An engine line from one board, with its score for the side to move there."""

    moves: tuple[chess.Move, ...]
    cp: int | None = None  # in Stockfish's centipawns
    mate: int | None = None  # full moves; 0 or less: the side to move is mated

    @property
    def score(self) -> int:
        if self.mate is not None:
            return MATE - self.mate if self.mate > 0 else -MATE - self.mate
        if self.cp is None:
            raise ValueError("An engine line needs a score")
        return self.cp

    @property
    def win(self) -> float:
        """The chance to win for the side to move, from 0 to 1."""
        win = win_probability({"score_cp": self.cp, "score_mate": self.mate})
        if win is None:
            raise ValueError("An engine line needs a score")
        return win


@dataclass(frozen=True)
class Lines:
    """What the engine says about one played move.

    `best` starts on the board before the move and `reply` on the board after it. The threat lines
    start on `threat_board` of the boards after the best move and after the played one. `choices`
    are the first few moves of one search of the board before the move, best first.
    """

    best: Line
    reply: Line
    threat_best: Line | None
    threat_played: Line | None
    choices: tuple[Line, ...] = ()


@dataclass(frozen=True)
class Motif:
    number: int
    name: str
    yours: bool
    squares: str
    before: bool = False  # it was on the board before the move too
    rank: tuple[int, ...] = ()  # the motif with the lowest rank gives the reason


@dataclass(frozen=True)
class Lesson:
    """The checked facts about one move. `telling.py` puts them into words."""

    root: chess.Board
    kind: Kind
    played: chess.Move
    best: chess.Move
    win_best: float  # the player's chance to win after the best move, from 0 to 1
    win_played: float
    score_best: int
    score_played: int
    best_line: tuple[chess.Move, ...]
    played_line: tuple[chess.Move, ...]
    won: tuple[chess.Move, ...]  # the start of the best line that shows what it wins
    lost: tuple[chess.Move, ...]  # the start of the played line that shows what it loses
    threat: str  # what the best move threatens and the played move doesn't; empty for nothing
    others: tuple[tuple[chess.Move, ...], ...]  # lines of other moves that are about as good
    tactics: tuple[Motif, ...]
    # What the opponent has only after the played move, and what is yours only after the best move.
    # The first one is the reason.
    reasons: tuple[Motif, ...]


def threat_board(board: chess.Board) -> chess.Board | None:
    """The board if the side to move passed, to see what the other side threatens."""
    if board.is_check() or board.is_game_over():
        return None
    passed = chess.Board(board.fen())
    passed.turn = not passed.turn
    passed.ep_square = None
    return passed


@dataclass(frozen=True)
class Balance:
    """The player's pieces minus the opponent's, by kind, after a number of moves of a line."""

    moves: int
    pieces: dict[int, int]


def _count(board: chess.Board, player: chess.Color) -> dict[int, int]:
    def ahead(kind: int) -> int:
        return len(board.pieces(kind, player)) - len(board.pieces(kind, not player))

    return {k: ahead(k) + (ahead(chess.KNIGHT) if k == MINOR else 0) for k in VALUE}


def _after(root: chess.Board, moves: Sequence[chess.Move]) -> chess.Board:
    board = root.copy()
    for move in moves:
        board.push(move)
    return board


def _quiet(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> list[Balance]:
    """The player's material after each move of a line that no capture answers, first to last."""
    board, line = root.copy(), moves[:COUNTED]
    captures, counts = [], []
    for move in line:
        captures.append(board.is_capture(move) or move.promotion is not None)
        board.push(move)
        counts.append(_count(board, player))
    quiet = [Balance(0, _count(root, player))]
    for i, capture in enumerate(captures):
        last = i + 1 == len(line)
        if (last and not capture) or (not last and not captures[i + 1]):
            quiet.append(Balance(i + 1, counts[i]))
    return quiet


def _change(
    root: chess.Board,
    moves: Sequence[chess.Move],
    player: chess.Color,
    within: int = COUNTED,
) -> dict[int, int]:
    """Pieces won (or lost, below zero) by the player in the first moves of a line, by kind."""
    quiet = _quiet(root, moves, player)
    return _difference(quiet[0].pieces, [at.pieces for at in quiet if at.moves <= within][-1])


def _difference(before: dict[int, int], after: dict[int, int]) -> dict[int, int]:
    return {k: after[k] - before[k] for k in VALUE}


def _worth(change: dict[int, int]) -> int:
    return sum(VALUE[k] * n for k, n in change.items())


def _proof(
    root: chess.Board, moves: tuple[chess.Move, ...], player: chess.Color
) -> tuple[chess.Move, ...]:
    """The start of a line, up to the first quiet board with the material of the last one."""
    quiet = _quiet(root, moves, player)
    return moves[: next(at.moves for at in quiet if at.pieces == quiet[-1].pieces)]


def _gain(
    root: chess.Board,
    moves: Sequence[chess.Move],
    player: chess.Color,
    within: int = COUNTED,
) -> int:
    return _worth(_change(root, moves, player, within))


def material(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> str:
    """What the line wins for the player: "a pawn", "a rook for a knight", "a new queen"."""
    return _won(root, _after(root, moves[: _quiet(root, moves, player)[-1].moves]), player)


def _won(root: chess.Board, end: chess.Board, player: chess.Color) -> str:
    """What the player has won on the way from one board to the other."""
    change = _difference(_count(root, player), _count(end, player))
    if change[chess.QUEEN] > 0 and end.promoted & end.queens & end.occupied_co[player]:
        return "a new queen"
    names = {kind: chess.piece_name(kind) for kind in VALUE} | {MINOR: _minor(root, end, player)}

    def say(sign: int) -> str:
        return listed(
            "the queen"
            if kind == chess.QUEEN
            else f"{NUMBER.get(n, str(n))} {names[kind]}{'s' if n > 1 else ''}"
            for kind in sorted(change, key=lambda kind: -VALUE[kind])
            if (n := change[kind] * sign) > 0
        )

    return f"{say(1)} for {say(-1)}" if min(change.values()) < 0 else say(1)


def _minor(root: chess.Board, end: chess.Board, player: chess.Color) -> str:
    """Whether a won or lost minor piece is a knight or a bishop; "piece" when it is both."""

    def ahead(board: chess.Board, kind: int) -> int:
        return len(board.pieces(kind, player)) - len(board.pieces(kind, not player))

    knights, bishops = (
        ahead(end, kind) - ahead(root, kind) for kind in (chess.KNIGHT, chess.BISHOP)
    )
    if knights * bishops > 0 or not knights + bishops:
        return "piece"
    return "knight" if abs(knights) > abs(bishops) else "bishop"


def _present(motif: Hit, hits: Sequence[Hit]) -> bool:
    """The same motif for the same side, on at least one of the same squares."""
    return any(
        hit.number == motif.number
        and hit.side == motif.side
        and (not motif.focus or not hit.focus or bool(motif.focus & hit.focus))
        for hit in hits
    )


def _own(
    root: chess.Board,
    moves: Sequence[chess.Move],
    other: Sequence[chess.Move],
    player: chess.Color,
) -> tuple[Motif, ...]:
    """Motifs on the board after the reply, and still there two half-moves later.

    A motif that the other line's board shows after its reply too is no difference between
    the two moves.

    Their rank puts first what the line's first move changed, then what was there before the
    reply, then what is nearest to the move and the reply, then what is rarest on real boards.
    """
    before, at_once, now, later = (
        tuple(View(_after(root, moves[:plies])).hits()) for plies in (0, 1, PLIES, PLIES + 2)
    )
    shared = {(hit.number, hit.side) for hit in View(_after(root, other[:PLIES])).hits()}
    touched = chess.SquareSet({moves[0].from_square, *(m.to_square for m in moves[:PLIES])})
    found: dict[MotifKey, Motif] = {}
    for hit in now:
        key = (hit.number, hit.side)
        if key in shared or key in found or hit.number in JUDGEMENT or not _present(hit, later):
            continue
        was_there = _present(hit, before)
        found[key] = Motif(
            hit.number,
            POSITIONAL[hit.number],
            hit.side == player,
            names(hit.focus),
            before=was_there,
            rank=(
                int(was_there),
                int(not _present(hit, at_once)),
                -len(touched & hit.focus),
                SIDES_WITH_MOTIF.get(hit.number, 0),
            ),
        )
    return tuple(found.values())


def _threat(after: chess.Board, line: Line | None) -> str:
    """What the side that just moved threatens: mate, or material that the next move wins.

    The trades that follow at once are counted too. A pawn that takes a protected knight is taken
    back, and it has still won a knight for a pawn. The rest of the line may win more, but it
    doesn't give anything back.
    """
    passed = threat_board(after)
    if passed is None or line is None or not line.moves:
        return ""
    if line.score >= FORCED_MATE:
        return "mate" if line.mate == 1 else f"mate in {line.mate}"
    player = passed.turn
    start, *quiet = _quiet(passed, line.moves, player)
    if not quiet:
        return ""
    at_once = _worth(_difference(start.pieces, quiet[0].pieces))
    if not 1 <= at_once <= _worth(_difference(start.pieces, quiet[-1].pieces)):
        return ""
    won = _won(passed, _after(passed, line.moves[: quiet[0].moves]), player)
    return f"to get {won}" if won == "a new queen" else f"to win {won}"


def _tactics(
    root: chess.Board, moves: Sequence[chess.Move], shown: Sequence[chess.Move], *, decision: int
) -> tuple[Motif, ...]:
    """Tactics that explain a piece that the line's `decision`-th move wins.

    `shown` are the moves up to the point where the material is won. A fork or a pin explains
    only a capture that comes after it. That a piece had too little protection explains only the
    capture that the move makes itself, when nothing follows.
    """
    boards = [root.copy()]
    for move in moves[:SHOWN]:
        boards.append(_after(boards[-1], (move,)))
    start = boards[decision]
    # Where each captured piece stood before the move that starts the tactic.
    stood = {square: square for square in chess.SquareSet(start.occupied_co[not start.turn])}
    board, at_once, later = start.copy(), chess.SquareSet(), chess.SquareSet()
    for move in shown[decision:]:
        if board.turn == start.turn:
            if board.is_capture(move) and move.to_square in stood:
                (at_once if board.ply() == start.ply() else later).add(stood.pop(move.to_square))
        elif move.from_square in stood:
            stood[move.to_square] = stood.pop(move.from_square)
        board.push(move)
    return tuple(
        Motif(event.number, TACTICAL[event.number], event.side == root.turn, names(event.focus))
        for event in classify(boards)
        if event.decision == decision
        and event.status != "potential"
        and event.side == start.turn
        and (at_once if event.number in UNPROTECTED else later) & event.focus
        and (event.number not in UNPROTECTED or len(shown) == decision + 1)
    )


def _others(lines: Lines, played: chess.Move) -> tuple[tuple[chess.Move, ...], ...]:
    """The other moves of the first few that are about as good as the best of them."""
    top = max((line.win for line in lines.choices), default=0.0)
    mates = any(line.score >= FORCED_MATE for line in lines.choices)
    return tuple(
        line.moves
        for line in lines.choices
        if line.moves[0] not in (played, lines.best.moves[0])
        and top - line.win < MISTAKE
        and (line.score >= FORCED_MATE or not mates)
    )


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    player, best, reply = root.turn, lines.best, lines.reply
    best_line, played_line = best.moves, (played, *reply.moves)
    is_best = best_line[0] == played
    score_best, score_played = best.score, -reply.score
    win_best, win_played = best.win, best.win if is_best else 1 - reply.win
    mate = score_best >= FORCED_MATE > score_played or score_played <= -FORCED_MATE < score_best
    reasons = (
        *(m for m in _own(root, played_line, best_line, player) if not m.yours),
        *(m for m in _own(root, best_line, played_line, player) if m.yours),
    )
    gain_best = _gain(root, best_line, player)
    gain_played = _gain(root, played_line, player)
    won_line = _proof(root, best_line, player)
    lost_line = _proof(root, played_line, player)
    # Material is the reason only if the other line hasn't the same after as many moves.
    loses = gain_played <= -1 and gain_played < _gain(root, best_line, player, len(lost_line))
    wins = gain_best >= 1 and gain_best > _gain(root, played_line, player, len(won_line))
    kind: Kind
    tactics: tuple[Motif, ...] = ()
    if is_best or (not mate and win_best - win_played < MISTAKE):
        kind = "fine"
    elif loses or score_played <= -FORCED_MATE:
        kind, tactics = "tactical", _tactics(root, played_line, lost_line, decision=1)
    elif score_best >= FORCED_MATE or wins:
        kind, tactics = "missed tactic", _tactics(root, best_line, won_line, decision=0)
    else:
        kind = "positional"
    threat = _threat(_after(root, best_line[:1]), lines.threat_best)
    if not is_best and _threat(_after(root, (played,)), lines.threat_played):
        threat = ""
    return Lesson(
        root=root.copy(),
        kind=kind,
        played=played,
        best=best_line[0],
        win_best=win_best,
        win_played=win_played,
        score_best=score_best,
        score_played=score_played,
        best_line=best_line,
        played_line=played_line,
        won=won_line,
        lost=lost_line,
        threat=threat,
        others=_others(lines, played),
        tactics=tactics,
        reasons=tuple(sorted(reasons, key=lambda m: (m.rank, m.number, m.yours))),
    )
