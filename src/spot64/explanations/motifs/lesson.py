"""One lesson for one move: what it cost, what to play instead, and the reason.

Two boards decide the reason: the board after the played move and the board after the best move,
each with the reply. Mate and material are plain statements read from the lines. Otherwise the
positional motifs that differ between the two boards are the reason.

Pure: the caller searches the lines (`search.py`) and this module starts no engine.
"""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

import chess

from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF
from spot64.explanations.motifs.motif_rules import NAMES as POSITIONAL
from spot64.explanations.motifs.motif_rules import Hit, View, names
from spot64.explanations.motifs.tactic_rules import NAMES as TACTICAL
from spot64.explanations.motifs.tactic_rules import classify
from spot64.explanations.motifs.texts import positional

MATE = 10_000
FORCED_MATE = MATE - 100
SMALL_COST = 40  # centipawns; a smaller difference is no mistake
PLIES = 2  # compare the boards after the move and the reply
COUNTED = 10  # half-moves of a line in which material is counted
SHOWN = 6  # half-moves of a line in which tactics are named
MINOR = chess.BISHOP  # stands for a knight too: a lesson calls both "a piece"
VALUE = {chess.PAWN: 1, MINOR: 3, chess.ROOK: 5, chess.QUEEN: 9}
NUMBER = {1: "a", 2: "two", 3: "three"}
# Motifs that judge the whole position. The score already says that, so no lesson names them.
JUDGEMENT = {*range(91, 101), *range(106, 116)}

type Kind = Literal["fine", "missed tactic", "tactical", "positional"]
type MotifKey = tuple[int, bool]


@dataclass(frozen=True)
class Line:
    """An engine line from one board, with its score for the side to move there."""

    moves: tuple[chess.Move, ...]
    cp: int | None = None
    mate: int | None = None  # full moves; 0 or less: the side to move is mated

    @property
    def score(self) -> int:
        if self.mate is not None:
            return MATE - self.mate if self.mate > 0 else -MATE - self.mate
        if self.cp is None:
            raise ValueError("An engine line needs a score")
        return self.cp


@dataclass(frozen=True)
class Lines:
    """What the engine says about one played move.

    `best` starts on the board before the move and `reply` on the board after it. The threat lines
    start on `threat_board` of the boards after the best move and after the played one.
    """

    best: Line
    reply: Line
    threat_best: Line | None
    threat_played: Line | None


@dataclass(frozen=True)
class Motif:
    number: int
    name: str
    yours: bool
    squares: str
    before: bool = False  # it was on the board before the move too
    rank: tuple[int, ...] = ()  # the motif with the lowest rank gives the reason


@dataclass(frozen=True)
class Sentence:
    """A sentence and the moves that prove it; no moves means that it states the score."""

    text: str
    moves: tuple[chess.Move, ...] = ()


@dataclass(frozen=True)
class Lesson:
    kind: Kind
    played: str
    best: str
    cost: int  # centipawns, for the player
    score_best: int
    score_played: int
    best_line: tuple[str, ...]
    played_line: tuple[str, ...]
    threat_best: str
    threat_played: str
    words_best: str  # what the best line wins: "wins a pawn"
    words_played: str  # what the played line loses: "you lose a pawn"
    tactics: tuple[Motif, ...]
    # What the opponent has only after the played move, and what is yours only after the best move.
    # The first one is the reason.
    reasons: tuple[Motif, ...]
    sentences: tuple[Sentence, ...] = ()

    @property
    def text(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)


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
    before, after = quiet[0].pieces, [at.pieces for at in quiet if at.moves <= within][-1]
    return {k: after[k] - before[k] for k in VALUE}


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
    return sum(VALUE[k] * n for k, n in _change(root, moves, player, within).items())


def _words(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> str:
    """What the line wins for the player: "a pawn", "the exchange", "a piece for two pawns"."""
    change = _change(root, moves, player)
    order = sorted(change.items(), key=lambda item: -VALUE[item[0]])
    won = [(k, n) for k, n in order if n > 0]
    lost = [(k, -n) for k, n in order if n < 0]

    def say(items: list[tuple[int, int]]) -> str:
        parts = []
        for kind, n in items:
            if kind == chess.QUEEN:
                parts.append("the queen")
                continue
            name = "piece" if kind == MINOR else chess.piece_name(kind)
            parts.append(f"{NUMBER.get(n, str(n))} {name}{'s' if n > 1 else ''}")
        return " and ".join(parts)

    if (
        len(won) == len(lost) == 1
        and won[0][0] == chess.ROOK
        and lost[0][0] == MINOR
        and won[0][1] == lost[0][1]
    ):
        return "the exchange"
    if not won:
        return "material"
    return say(won) + (f" for {say(lost)}" if lost else "")


def _new_queen(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> bool:
    """Whether the line leaves the player a queen more because a pawn became one."""
    end = _after(root, moves[: _quiet(root, moves, player)[-1].moves])
    promoted = end.promoted & end.queens & end.occupied_co[player]
    return bool(promoted) and _change(root, moves, player)[chess.QUEEN] > 0


def _san(root: chess.Board, moves: Sequence[chess.Move]) -> tuple[str, ...]:
    board, out = root.copy(), []
    for move in moves[:COUNTED]:
        out.append(board.san(move))
        board.push(move)
    return tuple(out)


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


def _tactics(
    root: chess.Board, moves: Sequence[chess.Move], player: chess.Color, *, decision: int
) -> tuple[Motif, ...]:
    """Tactics of the side that makes the line's `decision`-th move with that move."""
    boards = [root.copy()]
    for move in moves[:SHOWN]:
        boards.append(_after(boards[-1], (move,)))
    actor = root.turn if decision % 2 == 0 else not root.turn
    return tuple(
        Motif(event.number, TACTICAL[event.number], event.side == player, names(event.focus))
        for event in classify(boards)
        if event.decision == decision and event.status != "potential" and event.side == actor
    )


def _threat(after: chess.Board, line: Line | None) -> str:
    """What the side that just moved threatens: a mate, or material that the next move wins."""
    passed = threat_board(after)
    if passed is None or line is None or not line.moves:
        return ""
    if line.score >= FORCED_MATE:
        n = MATE - line.score
        return passed.san(line.moves[0]) if n == 1 else f"mate in {n}"
    at_once = len(_proof(passed, line.moves, passed.turn)) == 1
    if at_once and _gain(passed, line.moves, passed.turn) >= 1:
        if _new_queen(passed, line.moves, passed.turn):
            return "to make a queen"
        return f"to win {_words(passed, line.moves, passed.turn)}"
    return ""


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    player, best, reply = root.turn, lines.best, lines.reply
    best_line, played_line = best.moves, (played, *reply.moves)
    is_best = best_line[0] == played
    score_best, score_played = best.score, -reply.score
    cost = 0 if is_best else score_best - score_played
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
    if cost < SMALL_COST:
        kind = "fine"
    elif loses or score_played <= -FORCED_MATE:
        kind, tactics = "tactical", _tactics(root, played_line, player, decision=1)
    elif score_best >= FORCED_MATE or wins:
        kind, tactics = "missed tactic", _tactics(root, best_line, player, decision=0)
    else:
        kind = "positional"
    threat = _threat(_after(root, best_line[:1]), lines.threat_best)
    lesson = Lesson(
        kind=kind,
        played=root.san(played),
        best=root.san(best_line[0]),
        cost=cost,
        score_best=score_best,
        score_played=score_played,
        best_line=_san(root, best_line),
        played_line=_san(root, played_line),
        threat_best=threat,
        threat_played=threat if is_best else _threat(_after(root, (played,)), lines.threat_played),
        words_best="makes a queen"
        if _new_queen(root, best_line, player)
        else f"wins {_words(root, best_line, player)}",
        words_played="your opponent makes a queen"
        if _new_queen(root, played_line, not player)
        else f"you lose {_words(root, played_line, not player)}",
        tactics=tactics,
        reasons=tuple(sorted(reasons, key=lambda m: (m.rank, m.number, m.yours))),
    )
    return replace(
        lesson, sentences=_sentences(lesson, best_line, played_line, won_line, lost_line)
    )


def _sentences(
    lesson: Lesson,
    best_line: tuple[chess.Move, ...],
    played_line: tuple[chess.Move, ...],
    won: tuple[chess.Move, ...],
    lost: tuple[chess.Move, ...],
) -> tuple[Sentence, ...]:
    """What the lesson says. `won` and `lost` are the moves that show the material."""
    played, best = lesson.played, lesson.best
    to_best, to_played = best_line[:1], played_line[:1]
    cost = Sentence(f"Cost: {lesson.cost / 100:.1f} pawns.")
    if lesson.kind == "fine" and played == best:
        says = [Sentence(f"{played} is the best move.", to_played)]
        if lesson.threat_best:
            says.append(Sentence(f"It threatens {lesson.threat_best}.", to_played))
        return tuple(says)
    if lesson.kind == "fine":
        return (
            Sentence(f"{played} is fine.", to_played),
            Sentence(f"The engine prefers {best}, but the difference is small.", to_best),
        )
    if lesson.kind == "missed tactic":
        if lesson.score_best >= FORCED_MATE:
            n = MATE - lesson.score_best
            line = " ".join(lesson.best_line[:5])
            return (
                Sentence(f"{best} is mate in {n}: {line}.", best_line[:5]),
                Sentence(f"{played} misses it.", to_played),
            )
        threat = lesson.threat_best
        mate = threat if threat.startswith("mate") or "#" in threat else ""
        start = f"{best} threatens {mate} and" if mate else best
        miss = Sentence(f"{played} misses it.", to_played)
        if mate and not lesson.threat_played and len(lesson.played_line) > 1:
            miss = Sentence(
                f"{played} lets it go: {' '.join(lesson.played_line[:2])}.", played_line[:2]
            )
        line = " ".join(lesson.best_line[: len(won)])
        return (Sentence(f"{start} {lesson.words_best}: {line}.", won), miss, cost)
    if lesson.kind == "tactical":
        better = Sentence(f"Better: {best}.", to_best)
        if lesson.score_played <= -FORCED_MATE:
            line = " ".join(lesson.played_line[1:4])
            text = f"After {played}, {line} and you are mated."
            return Sentence(text, played_line[:4]), better
        line = " ".join(lesson.played_line[1 : len(lost)])
        loss = Sentence(f"After {played}, {line} and {lesson.words_played}.", lost)
        return loss, better, cost
    if lesson.threat_best and not lesson.threat_played:
        text = f"{best} threatens {lesson.threat_best}; {played} lets it go."
        return Sentence(text, to_best), cost
    if not lesson.reasons:
        text = f"{best} is better than {played}: {' '.join(lesson.best_line[:5])}."
        return Sentence(text, best_line[:5]), cost
    reason = lesson.reasons[0]
    idea = positional(reason.number, reason.squares, mine=reason.yours)
    if reason.yours:
        text = (
            f"{best} keeps {idea}; {played} gives it up."
            if reason.before
            else f"{best} gets you {idea}; {played} misses it."
        )
        return Sentence(text, best_line[:PLIES]), cost
    if reason.before:
        still = Sentence(f"After {played}, the opponent still has {idea}.", played_line[:PLIES])
        return still, Sentence(f"{best} takes that away.", best_line[:PLIES]), cost
    return Sentence(f"After {played}, the opponent gets {idea}.", played_line[:PLIES]), cost
