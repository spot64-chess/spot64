"""Put the facts of a lesson into sentences, each with the moves that prove it."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

import chess

from spot64.explanations.concepts import static_exchange
from spot64.explanations.motifs.change import (
    Undone,
    attacked,
    forked,
    standing,
)
from spot64.explanations.motifs.lesson import PLIES, Lesson, describe
from spot64.explanations.motifs.lines import MATE, MISTAKE, after
from spot64.explanations.motifs.material import material
from spot64.explanations.motifs.plain import (
    at,
    deed,
    effect,
    mate_words,
    move_words,
    takes_back,
)
from spot64.explanations.motifs.threats import Threat
from spot64.explanations.motifs.wording import FACTS, LESSON, TACTICS, Tone, fill, listed

MOST_WORDS = 45  # after the first sentence, without the other good moves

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
class Drawn:
    """What the opponent does on the board after the played move, and the squares they go for."""

    moves: tuple[chess.Move, ...]
    squares: tuple[chess.Square, ...]


@dataclass(frozen=True)
class Telling:
    happened: Sentence  # shows at once
    more: tuple[Sentence, ...]  # why, what you could have played and which move was best
    threat: Drawn | None = None  # if the played move allows something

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


def _tactic(lesson: Lesson, line: Sequence[chess.Move], winner: chess.Color) -> list[Sentence]:
    """The first tactic that fits, with the piece that falls to it."""
    named = {tactic.number: tactic.squares.split() for tactic in lesson.tactics}
    number = next((number for number in TACTICS if number in named), None)
    if number is None:
        return []
    board, victim = lesson.root.copy(), None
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
    needed = "{victim}" in TACTICS[number]
    if needed and victim is None:
        return []
    return [Sentence(fill(TACTICS[number], {"victim": victim or ""}))]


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


def _undone_words(lesson: Lesson, undone: Undone) -> dict[str, str]:
    """The facts for the sentences about what the moved piece did."""
    root = lesson.root
    square = chess.square_name(undone.about)
    kind = root.piece_type_at(undone.about)
    return {
        "piece": chess.piece_name(undone.piece[0]),
        "guarded": square if kind is None else f"your {at(kind, undone.about)}",
        "target": "piece" if kind is None else chess.piece_name(kind),
    }


def _fork(board: chess.Board, move: chess.Move, you: chess.Color) -> str:
    """The pieces that this move attacks at once: "your king and your rook on a8"."""
    whose = "your" if board.turn != you else f"{chess.COLOR_NAMES[not you].capitalize()}'s"
    targets = forked(board, move)
    return (
        listed(
            f"{whose} king" if piece[0] == chess.KING else f"{whose} {at(*piece)}"
            for piece in targets
        )
        if targets
        else ""
    )


class _Teller:
    """Puts one lesson into the words of one tone."""

    def __init__(self, lesson: Lesson, tone: Tone) -> None:
        self.lesson, self.words = lesson, FACTS | LESSON[tone]
        self.root, self.you = lesson.root, lesson.root.turn
        best = move_words(self.root, lesson.best, self.you)
        self.facts = {
            "Foe": chess.COLOR_NAMES[not self.you].capitalize(),
            "best": best,
            "Best": best[0].upper() + best[1:],
        }
        self.replied = lesson.played_line[:PLIES]
        if len(self.replied) > 1:
            there = after(self.root, self.replied[:1])
            reply = self.replied[1]
            self.facts["reply"] = move_words(there, reply, self.you)
            if self.root.is_capture(lesson.played) and reply.to_square == lesson.played.to_square:
                self.facts["reply"] = takes_back(there, reply)

    def say(
        self,
        key: str,
        moves: Sequence[chess.Move] = (),
        squares: tuple[chess.Square, ...] = (),
        facts: Mapping[str, str] = MappingProxyType({}),
        **more: str,
    ) -> Sentence:
        return Sentence(
            fill(self.words[key], {**self.facts, **facts, **more}), tuple(moves), squares=squares
        )

    def doing(self, key: str, moves: Sequence[chess.Move], deeds: tuple[str, str]) -> Sentence:
        return self.say(key, moves, do=deeds[0], done=deeds[1])

    def danger(self) -> list[Sentence]:
        """What the player had to deal with before the move."""
        if self.lesson.danger is None or self.lesson.why == "left":
            return []
        by, target = self.lesson.danger
        if target[0] == chess.KING:
            return [self.say("was checking", attacker=at(*by))]
        return [self.say("was attacking", attacker=at(*by), target=at(*target))]

    def better(self) -> Sentence:
        """The best move, and what it does about the reason."""
        lesson, line = self.lesson, self.lesson.best_line
        better, best = self.say("better", line), lesson.best
        undone = lesson.undone if lesson.why == "undone" else None
        if undone and undone.what == "guard" and best.from_square != undone.about:
            guarded = _undone_words(lesson, undone)["guarded"]
            stays = best.from_square != undone.piece[1]
            key = "still guards" if stays else "guards"
            does = self.say(key, guarded=guarded, keeper=at(*undone.piece))
            return replace(better, text=f"{better.text} {does.text}")
        targets = attacked(after(self.root, (best,)), best.to_square)
        taken = len(line) > 1 and line[1].to_square == best.to_square
        if not targets or targets[0][0] == chess.PAWN or taken:
            return better
        does = self.say("attacks", target=f"the {at(*targets[0])}")
        return replace(better, text=f"{better.text} {does.text}", squares=(targets[0][1],))

    def loss(self) -> str:
        return material(self.root, self.lesson.played_line, not self.you)

    def follow(self, threat: Threat) -> list[Sentence]:
        """What the opponent does after the reply if the player lets it happen."""
        by, there = self.replied[1], after(self.root, self.replied)
        there.turn = not self.you
        targets = _fork(there, threat.move, self.you)
        if targets and threat.move.from_square == by.to_square:
            taken = (
                f"take your {at(*threat.target)}"
                if threat.target
                else "go to " + (chess.square_name(threat.move.to_square))
            )
            return [
                self.say(
                    "then forks",
                    self.replied,
                    piece=at(*standing(there, by.to_square)),
                    deed=taken,
                    targets=targets,
                )
            ]
        squares = (threat.target[1],) if threat.target else ()
        return [
            self.say(
                "then", self.replied, squares, Effect=effect(threat, by, not self.you, self.you)
            )
        ]

    def tell(self) -> Telling:
        lesson = self.lesson
        if lesson.kind == "fine":
            return self.fine()
        happened, how = self.reason()
        # Counted in one tone, so every tone gives the same facts.
        _, counted = _Teller(lesson, "serious").reason()
        danger = self.danger()
        if sum(len(line.text.split()) for line in (*danger, *counted)) > MOST_WORDS:
            danger = []
        more = [*danger, *how]
        if lesson.others:
            others = [move_words(self.root, line[0], self.you) for line in lesson.others]
            more.append(
                replace(
                    self.say("also", lesson.others[0], others=listed(others, "or")),
                    choices=lesson.others if len(lesson.others) > 1 else (),
                )
            )
        return Telling(happened, tuple(more), self.threat())

    def threat(self) -> Drawn | None:
        """What the opponent does with the played move, to draw before the better move."""
        lesson, undone, answer = self.lesson, self.lesson.undone, self.lesson.answer
        allows = lesson.why in ("mate threat", "left", "check", "undone", "answer") or (
            lesson.kind == "tactical" and lesson.why in ("mate", "material")
        )
        if not allows or len(self.replied) < PLIES:
            return None
        if lesson.why == "undone" and undone and undone.what == "lines":
            return None
        reply, there = self.replied[1], after(self.root, self.replied)
        there.turn = not self.you
        then = None
        if lesson.why == "undone" and undone and len(undone.shown) > PLIES:
            then = undone.shown[-1]
        elif lesson.why in ("mate threat", "answer", "undone") and answer:
            then = answer.move if answer.mate in (None, 1) else None
        elif lesson.why == "material" and len(lesson.lost) > PLIES + 1:
            goes_on = lesson.lost[PLIES + 1]
            then = goes_on if goes_on.from_square == reply.to_square else None
        if then is not None and not there.is_legal(then):
            then = None  # it needs the player's next move
        squares = set[chess.Square]()
        for board, move in ((after(self.root, self.replied[:1]), reply), (there, then)):
            if move is not None:
                if board.color_at(move.to_square) == self.you:
                    squares.add(move.to_square)
                squares |= {square for _, square in forked(board, move)}
                king = board.king(self.you)
                if king is not None and board.gives_check(move):
                    squares.add(king)
        if lesson.why == "check" and lesson.blocked:
            squares.add(lesson.blocked[1])
        if lesson.why == "undone" and undone:
            squares.add(undone.about)
        return Drawn((reply, then) if then else (reply,), tuple(sorted(squares)))

    def reason(self) -> tuple[Sentence, list[Sentence]]:
        """What happened, and how it works up to the better move."""
        told: tuple[Sentence, list[Sentence]] = {
            "mate": self._mate,
            "mate threat": self._mate_threat,
            "left": self._left,
            "check": self._check,
            "undone": self._undone,
            "early": self._early,
            "material": self._material,
            "answer": self._answer,
            "threat": self._threat,
            "motif": self._motif,
            None: self._none,
        }[self.lesson.why]()
        return told

    def fine(self) -> Telling:
        lesson, played = self.lesson, self.replied[:1]
        if lesson.played == lesson.best or after(self.root, played).is_checkmate():
            return Telling(self.say("best move", played), ())
        if lesson.decided:
            real = lesson.win_best - lesson.win_played >= MISTAKE
            return Telling(
                self.say(f"{lesson.decided} anyway", played), (self.better(),) if real else ()
            )
        little = self.say("little better", lesson.best_line[:1])
        return Telling(self.say("good move", played), (little,))

    def _mate(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        if lesson.kind == "tactical":
            n = MATE + lesson.score_played
            lets = self.doing("lets", lesson.played_line[: 2 * n], _mate(n, "you"))
            how = self.say("reply mates" if n == 1 else "first reply", self.replied)
            return lets, [how, self.better()]
        n = MATE - lesson.score_best
        mating = lesson.best_line[: 2 * n - 1]
        could = self.doing("could", mating, _mate(n, self.facts["Foe"]))
        return could, [self.say("best mates" if n == 1 else "best", mating)]

    def _mate_threat(self) -> tuple[Sentence, list[Sentence]]:
        threat = self.lesson.answer
        assert threat
        by = self.replied[1]
        lets = self.doing("lets", self.replied, deed(threat, by, False, not self.you, self.you))
        there = after(self.root, self.replied)
        there.turn = not self.you
        how = [self.say("reply", self.replied)]
        if threat.mate == 1:
            how.append(
                self.say("then mates", self.replied, move=move_words(there, threat.move, self.you))
            )
        return lets, [*how, self.better()]

    def _left(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        assert lesson.left and lesson.left.target
        piece = lesson.left.target[0]
        how = [self.say("reply", self.replied)]
        # You can win something back for the piece, or lose more after it.
        if lesson.kind == "tactical":
            loss = self.loss()
            if loss != ("the queen" if piece == chess.QUEEN else f"a {chess.piece_name(piece)}"):
                how.append(self.doing("lets", lesson.lost, _win(loss)))
        return self.say("left", self.replied, piece=at(*lesson.left.target)), [
            *how,
            self.better(),
        ]

    def _undone(self) -> tuple[Sentence, list[Sentence]]:
        lesson, undone = self.lesson, self.lesson.undone
        assert undone
        words = _undone_words(lesson, undone)
        if undone.what == "lines":
            shown = lesson.best_line[:1]
            pieces = listed(chess.piece_name(piece) for piece, _ in undone.pieces)
            opened = listed(f"your {at(*piece)}" for piece in undone.pieces)
            happened = self.say("undone lines", shown, pieces=pieces)
            return happened, [self.say("best opens", shown, opened=opened)]
        happened = self.say(f"undone {undone.what}", undone.shown, facts=words)
        now = "now reply"
        if undone.what == "king":
            how = [self.say(now, self.replied)]
            if len(undone.shown) > PLIES:
                there = after(self.root, undone.shown[:-1])
                check = move_words(there, undone.shown[-1], self.you)
                how.append(self.say("then can", undone.shown, move=check))
            return happened, [*how, self.better()]
        how = [self.say(now, self.replied)]
        if len(undone.shown) > PLIES:
            there = after(self.root, undone.shown[:-1])
            move = move_words(there, undone.shown[-1], self.you)
            how.append(self.say("then can", undone.shown, move=move))
        elif lesson.kind == "tactical":
            how.append(self.say("wins", lesson.lost, loss=self.loss()))
        elif lesson.answer:
            how += self.follow(lesson.answer)
        return happened, [*how, self.better()]

    def _check(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        assert lesson.blocked
        blocks = self.say("blocks", self.replied, (lesson.blocked[1],), target=at(*lesson.blocked))
        how = [blocks]
        if lesson.kind == "tactical":
            how.append(self.say("wins", lesson.lost, loss=self.loss()))
        return self.say("check helped", self.replied), [*how, self.better()]

    def _early(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        there = after(self.root, (lesson.best,))
        taken = standing(self.root, lesson.played.to_square)
        capture = standing(self.root, lesson.played.from_square)
        there.turn = self.you
        guards = lesson.played.to_square in after(there, (lesson.played,)).attacks(
            lesson.best.to_square
        )
        first = self.say(
            "first",
            lesson.best_line,
            piece=at(*capture),
            target=at(*taken),
            facts={"keeper": at(*standing(there, lesson.best.to_square))} if guards else {},
        )
        how = [self.say("now reply", self.replied)] if len(self.replied) > 1 else []
        return self.say("early", self.replied), [*how, first]

    def _material(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        if lesson.kind == "tactical":
            line, winner, start = lesson.lost, not self.you, 1
            happened = self.doing("lets", line, _win(self.loss()))
            how = [self.say("reply" if len(line) == PLIES else "first reply", self.replied)]
        else:
            line, winner, start = lesson.won, self.you, 0
            happened = self.doing(
                "could", line, _win(material(self.root, lesson.best_line, self.you))
            )
            how = [self.say("best", line)]
        for ply in (start, start + 2):
            if ply >= len(line):
                break
            there = after(self.root, line[:ply])
            if targets := _fork(there, line[ply], self.you):
                if ply == start:
                    how.append(self.say("forks", line[: ply + 1], targets=targets))
                else:
                    move = move_words(there, line[ply], self.you)
                    key = "you can fork" if winner == self.you else "foe can fork"
                    how.append(self.say(key, line[: ply + 1], move=move, targets=targets))
                break
        else:
            how += _tactic(lesson, line, winner) or self.can_fork() or self.goes_for()
        return happened, [*how, self.better()] if lesson.kind == "tactical" else how

    def goes_for(self) -> list[Sentence]:
        """What the reply attacks, if the opponent takes it later in the line."""
        lesson = self.lesson
        if lesson.kind != "tactical" or len(lesson.lost) <= PLIES:
            return []
        board = after(self.root, self.replied)
        targets = {square: piece for piece, square in attacked(board, self.replied[1].to_square)}
        for i, move in enumerate(lesson.lost[PLIES:]):
            if i % 2 and board.is_capture(move) and move.to_square in targets:
                target = at(targets[move.to_square], move.to_square)
                shown = lesson.lost[: PLIES + i + 1]
                return [self.say("attacks", shown, (move.to_square,), target=f"your {target}")]
            targets.pop(move.from_square, None)
            targets.pop(move.to_square, None)
            board.push(move)
        return []

    def can_fork(self) -> list[Sentence]:
        """The fork that the best move prepares, if the opponent avoids it in the line."""
        lesson = self.lesson
        if lesson.kind != "missed tactic":
            return []
        there = after(self.root, (lesson.best,))
        if there.is_check():
            return []
        there.turn = self.you
        for move in there.generate_legal_moves(chess.BB_SQUARES[lesson.best.to_square]):
            if targets := _fork(there, move, self.you):
                if static_exchange(there, move) >= 0:
                    return [
                        self.say(
                            "threatens fork",
                            lesson.best_line[:1],
                            move=move_words(there, move, self.you),
                            targets=targets,
                        )
                    ]
        return []

    def _answer(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        threat = lesson.answer
        assert threat
        runs = _runs(self.root, lesson.played_line[:3], threat.target)
        shown = lesson.played_line[: 3 if runs else 2]
        deeds = deed(threat, self.replied[1], runs, not self.you, self.you)
        there = after(self.root, self.replied)
        there.turn = not self.you
        if forks := forked(there, threat.move):
            pieces = listed(chess.piece_name(piece) for piece, _ in forks)
            deeds = f"threaten your {pieces}", f"threatened your {pieces}"
        happened = self.doing("lets", shown, deeds)
        return happened, [self.say("reply", self.replied), *self.follow(threat), self.better()]

    def _threat(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        threat = lesson.threat
        assert threat
        runs = _runs(self.root, lesson.best_line[:2], threat.target)
        shown = lesson.best_line[: 2 if runs else 1]
        happened = self.doing("could", shown, deed(threat, lesson.best, runs, self.you, self.you))
        does = effect(threat, lesson.best, self.you, self.you)
        return happened, [self.say("best threatens", shown, _marks(lesson), Effect=does)]

    def _motif(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        reason = lesson.reasons[0]
        proof = (lesson.best_line if reason.yours else lesson.played_line)[:PLIES]
        idea, matters = describe(self.root, proof, reason)
        return self.say("missed idea" if reason.yours else "has", proof, idea=idea), [
            Sentence(matters),
            self.better(),
        ]

    def _none(self) -> tuple[Sentence, list[Sentence]]:
        return self.say("no reason", self.replied[:1]), [self.better()]


def tell(lesson: Lesson, tone: Tone = "serious") -> Telling:
    """The lesson in one tone. The tone chooses the words and never a fact."""
    return _Teller(lesson, tone).tell()
