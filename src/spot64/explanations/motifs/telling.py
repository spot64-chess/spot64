"""Put the facts of a lesson into sentences, each with the moves that prove it."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

import chess

from spot64.explanations.motifs.lesson import DECIDED, PLIES, Lesson, describe
from spot64.explanations.motifs.lines import FORCED_MATE, MATE, after
from spot64.explanations.motifs.material import material
from spot64.explanations.motifs.plain import at, deed, effect, mate_words, move_words
from spot64.explanations.motifs.wording import LESSON, TACTICS, Tone, fill, listed

type Target = tuple[chess.PieceType, chess.Square] | None


@dataclass(frozen=True)
class Sentence:
    """A sentence and the moves that prove it, from the board before the move.

    A sentence without moves says why the first one matters, so it shares that one's proof.
    `choices` are the lines of the moves that the sentence offers, when there are several.
    """

    text: str
    moves: tuple[chess.Move, ...] = ()
    choices: tuple[tuple[chess.Move, ...], ...] = ()
    squares: tuple[chess.Square, ...] = ()  # that the sentence names besides the move


@dataclass(frozen=True)
class Telling:
    happened: Sentence  # shows at once
    more: tuple[Sentence, ...]  # why, what you could have played and which move was best

    @property
    def sentences(self) -> tuple[Sentence, ...]:
        return self.happened, *self.more

    @property
    def text(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)


def _runs(root: chess.Board, line: Sequence[chess.Move], target: Target) -> bool:
    """Whether the attacked piece leaves with the last move of this line, without a capture."""
    if target is None or not line or line[-1].from_square != target[1]:
        return False
    return not after(root, line[:-1]).is_capture(line[-1])


def _win(material: str) -> tuple[str, str]:
    """What a side does, and what it could have done."""
    if material == "a new queen":
        return "get a new queen", "got a new queen"
    return f"win {material}", f"won {material}"


def _mate(moves: int, king: str) -> tuple[str, str]:
    if moves == 1:
        return f"checkmate {king} at once", f"checkmated {king} at once"
    return f"force checkmate{mate_words(moves)}", f"forced checkmate{mate_words(moves)}"


def _attacks(board: chess.Board, side: chess.Color) -> set[tuple[chess.Square, chess.Square]]:
    foe = board.occupied_co[not side]
    return {
        (square, target)
        for square in chess.SquareSet(board.occupied_co[side])
        for target in board.attacks(square) & foe
    }


def _played_does(lesson: Lesson) -> str:
    """What the played move does, when it threatens nothing."""
    root, board = lesson.root, after(lesson.root, (lesson.played,))
    if board.is_check():
        return "gave check"
    # Another piece can attack something too, once the move has opened its line.
    attacks = _attacks(board, root.turn) - _attacks(root, root.turn)
    return "made no threat" if attacks or root.is_capture(lesson.played) else "attacked nothing"


def _tactic(lesson: Lesson, line: Sequence[chess.Move], winner: chess.Color) -> list[Sentence]:
    """The first tactic that fits, with the piece that falls to it."""
    named = {tactic.number: tactic.squares.split() for tactic in lesson.tactics}
    number = next((number for number in TACTICS if number in named), None)
    if number is None:
        return []
    board, victim = lesson.root.copy(), "piece"
    stood: dict[chess.Square, chess.Square] = {}
    for move in line:
        if board.turn != winner:
            stood[move.to_square] = stood.pop(move.from_square, move.from_square)
        elif board.is_capture(move) and (piece := board.piece_type_at(move.to_square)):
            square = stood.get(move.to_square, move.to_square)
            # A pawn is taken on the way; the tactic is about a piece.
            if piece != chess.PAWN and chess.square_name(square) in named[number]:
                victim = at(piece, square)
                break
        board.push(move)
    return [Sentence(fill(TACTICS[number], {"victim": victim}))]


def _marks(lesson: Lesson) -> tuple[chess.Square, ...]:
    """What to mark on the board before the best move: the attacked piece, and the attacker if it
    stands there already."""
    threat = lesson.threat
    if threat is None or threat.target is None:
        return ()
    attacker, root = threat.move.from_square, lesson.root
    # The piece that the best move moves has the arrow, and a rook that castles isn't there yet.
    stands = root.piece_at(attacker) == chess.Piece(threat.piece, root.turn)
    if attacker == lesson.best.to_square or not stands:
        return (threat.target[1],)
    return attacker, threat.target[1]


def tell(lesson: Lesson, tone: Tone = "serious") -> Telling:
    """The lesson in one tone. The tone chooses the words and never a fact."""
    words = LESSON[tone]
    root, you = lesson.root, lesson.root.turn
    best_line, played_line = lesson.best_line, lesson.played_line
    foe = chess.COLOR_NAMES[not you].capitalize()
    best = move_words(root, lesson.best, you)
    facts = {"Foe": foe, "best": best, "Best": best[0].upper() + best[1:]}
    if len(played_line) > 1:
        facts["reply"] = move_words(after(root, played_line[:1]), played_line[1], you)

    def say(key: str, moves: Sequence[chess.Move], **more: str) -> Sentence:
        return Sentence(fill(words[key], facts | more), tuple(moves))

    def doing(key: str, moves: Sequence[chess.Move], deeds: tuple[str, str]) -> Sentence:
        return say(key, moves, do=deeds[0], done=deeds[1])

    if lesson.kind == "fine":
        if lesson.played == lesson.best or after(root, played_line[:1]).is_checkmate():
            return Telling(say("best move", played_line[:1]), ())
        if lesson.win_best < DECIDED or lesson.win_played > 1 - DECIDED:
            lost = lesson.win_best < DECIDED
            return Telling(say("lost anyway" if lost else "won anyway", played_line[:1]), ())
        return Telling(say("good move", played_line[:1]), (say("little better", best_line[:1]),))

    more: list[Sentence] = []
    better = say("better", best_line)
    if lesson.kind == "tactical" and lesson.score_played <= -FORCED_MATE:
        n = MATE + lesson.score_played
        mated = played_line[: 2 * n]
        happened = doing("lets", mated, _mate(n, "you"))
        more += [say("reply mates" if n == 1 else "first reply", played_line[:2]), better]
    elif lesson.left and lesson.left.target:
        happened = say("left", played_line[:2], piece=at(*lesson.left.target))
        more.append(say("reply", played_line[:2]))
        if lesson.kind == "tactical":
            loss, piece = material(root, played_line, not you), lesson.left.target[0]
            # You can win something back for the piece, or lose more after it.
            if loss != ("the queen" if piece == chess.QUEEN else f"a {chess.piece_name(piece)}"):
                more.append(doing("lets", lesson.lost, _win(loss)))
        more.append(better)
    elif lesson.kind == "tactical":
        happened = doing("lets", lesson.lost, _win(material(root, played_line, not you)))
        more.append(say("reply" if len(lesson.lost) == PLIES else "first reply", played_line[:2]))
        more += [*_tactic(lesson, lesson.lost, not you), better]
    elif lesson.kind == "missed tactic" and lesson.score_best >= FORCED_MATE:
        n = MATE - lesson.score_best
        mating = best_line[: 2 * n - 1]
        happened = doing("could", mating, _mate(n, foe))
        more.append(say("best mates" if n == 1 else "best", mating))
    elif lesson.kind == "missed tactic":
        happened = doing("could", lesson.won, _win(material(root, best_line, you)))
        more += [say("best", lesson.won), *_tactic(lesson, lesson.won, you)]
    elif lesson.threat:
        runs = _runs(root, best_line[:2], lesson.threat.target)
        shown = best_line[: 2 if runs else 1]
        happened = doing("could", shown, deed(lesson.threat, lesson.best, runs, you, you))
        does = effect(lesson.threat, lesson.best, you, you)
        more.append(replace(say("best threatens", shown, Effect=does), squares=_marks(lesson)))
        instead = _played_does(lesson)
        if lesson.answer:
            runs = _runs(root, played_line[:3], lesson.answer.target)
            deeds = deed(lesson.answer, played_line[1], runs, not you, you)
            shown = played_line[: 3 if runs else 2]
            more.append(say("contrast lets", shown, does=instead, do=deeds[0]))
        else:
            more.append(say("contrast", played_line[:1], does=instead))
    elif lesson.answer:
        runs = _runs(root, played_line[:3], lesson.answer.target)
        shown = played_line[: 3 if runs else 2]
        happened = doing("lets", shown, deed(lesson.answer, played_line[1], runs, not you, you))
        does = effect(lesson.answer, played_line[1], not you, you)
        more += [say("reply threatens", shown, Effect=does), better]
    elif lesson.reasons:
        reason = lesson.reasons[0]
        proof = (best_line if reason.yours else played_line)[:PLIES]
        idea, matters = describe(root, proof, reason)
        if reason.yours:
            key = "gives up" if reason.before else "missed idea"
        else:
            key = "still has" if reason.before else "has"
        happened = say(key, proof, idea=idea)
        more += [Sentence(matters), better]
    else:
        happened = say("no reason", played_line[:1])
        more.append(better)

    if lesson.others:
        others = [move_words(root, line[0], you) for line in lesson.others]
        more.append(
            Sentence(
                fill(words["also"], {"others": listed(others, "or")}),
                lesson.others[0],
                lesson.others if len(lesson.others) > 1 else (),
            )
        )
    return Telling(happened, tuple(more))
