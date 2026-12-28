"""Put the facts of a lesson into sentences, each with the moves that prove it."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

import chess

from spot64.explanations.concepts import static_exchange
from spot64.explanations.motifs.advice import aimed_at, habit, idea, job, question
from spot64.explanations.motifs.change import (
    VALUES,
    Standing,
    Undone,
    attacked,
    forked,
    reply_hits,
    standing,
    to_move,
    wins,
)
from spot64.explanations.motifs.lesson import PLIES, Lesson, describe
from spot64.explanations.motifs.lines import MATE, MISTAKE, after
from spot64.explanations.motifs.material import balance, exchange, material, won
from spot64.explanations.motifs.plain import (
    at,
    deed,
    effect,
    mate_words,
    move_words,
    takes_back,
)
from spot64.explanations.motifs.threats import Threat
from spot64.explanations.motifs.wording import (
    FACTS,
    HABITS,
    LESSON,
    NEXT_TIME,
    QUESTIONS,
    TACTICS,
    Tone,
    fill,
    listed,
)

MOST_WORDS = 45  # after the first sentence, without the other good moves
# Reasons that tell what the engine's best move does, so no other move can stand in for it.
ABOUT_BEST = ("early", "piece", "escaped", "threat", "motif")

# Reasons that tell what the played move allows, whatever it costs.
ALLOWS = (
    "mate threat",
    "left",
    "check",
    "undone",
    "took",
    "into",
    "answer",
    "trade",
    "escaped",
)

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
    extra: bool = False  # left out of a lesson that gets too long


@dataclass(frozen=True)
class Drawn:
    """The moves of one side in order, and the squares they go for."""

    moves: tuple[chess.Move, ...]
    squares: tuple[chess.Square, ...]


@dataclass(frozen=True)
class Question:
    """What a beginner asks next. It shows its answer on demand."""

    text: str
    answer: str


@dataclass(frozen=True)
class Telling:
    happened: Sentence  # the headline
    more: tuple[Sentence, ...]  # why, and what was better
    threat: Drawn | None = None  # if the played move allows something
    chance: Drawn | None = None  # what the better move does, on the board before the played one
    habit: str | None = None  # for the next game, if the lesson has a reason
    question: Question | None = None
    also: Sentence | None = None  # what else was good

    @property
    def sentences(self) -> tuple[Sentence, ...]:
        return self.happened, *self.more, *([self.also] if self.also else [])

    @property
    def text(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)


def _words(sentences: Iterable[Sentence]) -> int:
    return sum(len(sentence.text.split()) for sentence in sentences)


def _runs(root: chess.Board, line: Sequence[chess.Move], target: Target) -> bool:
    """Whether the attacked piece leaves with the last move of this line, without a capture."""
    if target is None or not line or line[-1].from_square != target[1]:
        return False
    return not after(root, line[:-1]).is_capture(line[-1])


def _win(material: str) -> tuple[str, str]:
    """What a side does, and what it could have done."""
    if material in ("a new queen", "the better side of a trade"):
        return f"get {material}", f"got {material}"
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


def _count(number: int, name: str) -> str:
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
    return f"{words.get(number, number)} {name}{'s' if number > 1 else ''}"


class _Teller:
    """Puts one lesson into the words of one tone."""

    def __init__(self, lesson: Lesson, tone: Tone) -> None:
        self.lesson, self.words = lesson, FACTS | LESSON[tone]
        self.root, self.you = lesson.root, lesson.root.turn
        # When other moves are as good, castling is the easiest one to understand.
        castles = (line for line in lesson.others if self.root.is_castling(line[0]))
        self.lead_line = lesson.best_line
        if lesson.kind in ("tactical", "positional") and lesson.why not in ABOUT_BEST:
            self.lead_line = next(castles, lesson.best_line)
        self.lead = self.lead_line[0]
        best = move_words(self.root, self.lead, self.you)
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
        facts: Mapping[str, str] = MappingProxyType({}),
        **more: str,
    ) -> Sentence:
        return Sentence(fill(self.words[key], {**self.facts, **facts, **more}), tuple(moves))

    def doing(self, key: str, moves: Sequence[chess.Move], deeds: tuple[str, str]) -> Sentence:
        return self.say(key, moves, do=deeds[0], done=deeds[1])

    def danger(self) -> list[Sentence]:
        """What the player had to deal with before the move."""
        if self.lesson.danger is None or self.lesson.why == "left":
            return []
        by, target = self.lesson.danger
        if target[0] == chess.KING:
            return [self.say("was checking", attacker=at(*by))]
        there = after(self.root, (self.lead,))
        if self.lead.from_square != target[1] and any(
            wins(there, move)
            for move in there.generate_legal_captures(to_mask=chess.BB_SQUARES[target[1]])
        ):
            return []  # the better move leaves it there, for a reason that the lesson can't give
        return [self.say("was attacking", attacker=at(*by), target=at(*target))]

    def better(self) -> Sentence:
        """The better move, and what it does about the reason."""
        line = self.lead_line
        better, does = self.say("better", line), job(self.lesson, self.lead)
        if does is None:
            return better
        told = self.say(does.key, facts=does.facts)
        return replace(better, text=f"{better.text} {told.text}")

    def loss(self) -> str:
        return material(self.root, self.lesson.played_line, not self.you)

    def wins(self) -> list[Sentence]:
        """What the line loses, unless the reply has just taken exactly that."""
        loss, taken = (
            self.loss(),
            after(self.root, self.replied[:1]).piece_type_at(self.replied[1].to_square),
        )
        if taken and loss == (
            "the queen" if taken == chess.QUEEN else f"a {chess.piece_name(taken)}"
        ):
            return []
        return [self.say("wins", self.lesson.lost, do=_win(loss)[0])]

    def takes(self) -> Sentence:
        """The reply, and what the exchange that it starts wins.

        If the player wins some of it back later, only what the whole line loses counts.
        """
        lesson = self.lesson
        shown = exchange(self.root, lesson.played_line, self.you)
        taken = won(self.root, after(self.root, shown), not self.you)
        if balance(self.root, shown, self.you) < balance(self.root, lesson.lost, self.you):
            shown, taken = lesson.lost, self.loss()
        return self.say("can take it", shown, do=_win(taken)[0])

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
        return [self.say("then", self.replied, Effect=effect(threat, by, not self.you, self.you))]

    def tell(self) -> Telling:
        lesson = self.lesson
        if lesson.kind == "fine":
            return self.fine()
        happened, how = self.reason()
        # Counted in one tone, so every tone gives the same facts.
        _, counted = _Teller(lesson, "serious").reason()
        idea, danger = self.idea(), self.danger()
        # With too many words, the player's idea goes first, then what the reason can do without,
        # then the danger. A check stays: it was why the player had to move.
        if _words((*idea, *danger, *counted)) > MOST_WORDS:
            idea = []
        if _words((*danger, *counted)) > MOST_WORDS:
            how = [line for line in how if not line.extra]
            counted = [line for line in counted if not line.extra]
        if _words((*danger, *counted)) > MOST_WORDS and not self.root.is_check():
            danger = []
        more = [*idea, *danger, *how]
        also = None
        if lesson.others:
            lines = [line for line in (lesson.best_line, *lesson.others) if line != self.lead_line][
                : len(lesson.others)
            ]
            others = [move_words(self.root, line[0], self.you) for line in lines]
            offer = self.say("also", lines[0], others=listed(others, "or"))
            also = replace(offer, choices=tuple(lines) if len(lines) > 1 else ())
        key = habit(lesson)
        return Telling(
            happened,
            tuple(more),
            self.threat(),
            self.chance(),
            fill(NEXT_TIME, {"habit": HABITS[key]}) if key else None,
            self.question(),
            also,
        )

    def idea(self) -> list[Sentence]:
        """What the player wanted, if the move attacked something and the reason isn't that."""
        lesson = self.lesson
        if lesson.why in (None, "mate", "threat", "motif", "took", "piece"):
            return []
        found = None if lesson.kind == "missed tactic" else idea(lesson)
        if found is None or (lesson.danger and lesson.danger[0] == found[1]):
            return []
        target = f"{self.facts['Foe']}'s {at(*found[1])}"
        return [self.say(f"idea {found[0]}", self.replied[:1], target=target)]

    def question(self) -> Question | None:
        found = question(self.lesson)
        if found is None:
            return None
        asked, answer = QUESTIONS[found[0]]
        facts = {**self.facts, **found[1]}
        return Question(fill(asked, facts), fill(answer, facts))

    def chance(self) -> Drawn | None:
        """The better move, and what it prepares or attacks, to draw before the played move."""
        lesson = self.lesson
        if lesson.kind == "fine" and lesson.played == lesson.best:
            return None
        then = None
        if lesson.why == "only guard":
            then = lesson.won[2]
        elif lesson.why == "early":
            then = lesson.played
        elif lesson.why == "material" and lesson.kind == "missed tactic" and len(lesson.won) > 2:
            goes_on = lesson.won[2]
            then = goes_on if goes_on.from_square == lesson.best.to_square else None
            passed = to_move(after(self.root, (lesson.best,)), self.you)
            if then and not passed.is_legal(then):
                then = None  # it needs the opponent's move first
        squares = set(_marks(lesson)) if lesson.why == "threat" else set[chess.Square]()
        if then is None and (does := job(lesson, self.lead)):
            squares |= set(does.squares)
        board = self.root.copy()
        for move in (self.lead, then):
            if move is None:
                break
            if board.color_at(move.to_square) == (not self.you):
                squares.add(move.to_square)
            if lesson.why == "material":
                squares |= {square for _, square in forked(board, move)}
            board = after(board, (move,))
            board.turn = self.you
        return Drawn((self.lead, then) if then else (self.lead,), tuple(sorted(squares)))

    def threat(self) -> Drawn | None:
        """What the opponent does with the played move, to draw before the better move."""
        lesson, undone, answer = self.lesson, self.lesson.undone, self.lesson.answer
        allows = (
            lesson.why in ALLOWS
            or (lesson.kind == "tactical" and lesson.why in ("mate", "material"))
            or (lesson.why == "piece" and reply_hits(self.root, self.lesson.played_line))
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
                if move == reply and lesson.why != "answer":
                    hits = attacked(after(board, (move,)), move.to_square)
                    squares |= {square for piece, square in hits if piece != chess.PAWN}
                king = board.king(self.you)
                if king is not None and board.gives_check(move):
                    squares.add(king)
        if not squares and lesson.kind == "tactical":
            named = self.taken_later()
            first = named[0][1] if named else aimed_at(self.lesson)
            squares |= set() if first is None else {first}
        if lesson.why == "check" and lesson.blocked:
            squares.add(lesson.blocked[1])
        if lesson.why == "undone" and undone:
            squares.add(undone.about)
        if lesson.why == "left" and lesson.left and lesson.left.target:
            squares.add(lesson.left.target[1])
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
            "took": self._took,
            "into": self._into,
            "piece": self._piece,
            "only guard": self._only_guard,
            "trade": self._trade,
            "escaped": self._escaped,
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
        square = lesson.left.target[1]
        if self.replied[1].to_square != square:
            taken = lesson.played_line[: PLIES + 2]
            capture = move_words(after(self.root, taken[:-1]), taken[-1], self.you)
            how = [
                self.say("first reply", self.replied),
                self.say("then can", taken, move=capture),
            ]
        else:
            how = [self.say("reply", self.replied)]
            if hits := self.hits():
                how.append(replace(hits, extra=True))
        # The line can lose more than the piece, or win most of it back.
        lost = -balance(self.root, lesson.lost, self.you)
        if lesson.kind == "tactical" and abs(lost - VALUES[piece]) > 1:
            how.append(self.doing("lets", lesson.lost, _win(self.loss())))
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
            how += self.wins()
        elif hits := self.hits():
            how.append(hits)
        elif lesson.answer:
            how += self.follow(lesson.answer)
        back = lesson.played_line[PLIES : PLIES + 1]
        undoes = chess.Move(lesson.played.to_square, lesson.played.from_square)
        if undone.what == "line" and back == (undoes,):
            square = chess.square_name(undoes.to_square)
            how.append(self.say("two moves", lesson.played_line[:3], square=square, facts=words))
        return happened, [*how, self.better()]

    def hits(self) -> Sentence | None:
        """What the reply attacks from its new square, all of it."""
        there, square = after(self.root, self.replied), self.replied[1].to_square
        pieces = [piece for piece in attacked(there, square) if piece[0] != chess.PAWN]
        if not pieces:
            return None
        targets = listed(f"your {at(*piece)}" for piece in pieces)
        return self.say("there attacks", self.replied, target=targets)

    def _check(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        assert lesson.blocked
        blocks = self.say("blocks", self.replied, target=at(*lesson.blocked))
        how = [blocks]
        if lesson.kind == "tactical":
            how += self.wins()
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
        # A piece that is given up is taken back in both lines, so that says nothing.
        how = [self.say("now reply", self.replied)] if wins(there, lesson.played) else []
        return self.say("early", self.replied), [*how, first]

    def _took(self) -> tuple[Sentence, list[Sentence]]:
        square = self.lesson.played.to_square
        kind, guard = standing(self.root, square)[0], self.replied[1].from_square
        happened = self.say("took", self.replied, piece=chess.piece_name(kind))
        how = [self.takes()]
        if guard in self.root.attackers(not self.you, square):
            words = {"guard": at(*standing(self.root, guard)), "target": at(kind, square)}
            how.insert(0, self.say("was guarding", self.replied, facts=words))
        return happened, [*how, self.better()]

    def _into(self) -> tuple[Sentence, list[Sentence]]:
        played = self.lesson.played
        square, there = played.to_square, after(self.root, (played,))
        kind = standing(self.root, played.from_square)[0]
        name = chess.square_name(square)
        happened = self.say("into", self.replied, piece=chess.piece_name(kind), square=name)
        how = [self.takes()]
        attackers = len(there.attackers(not self.you, square))
        guards = len(there.attackers(self.you, square))
        if attackers > guards > 0:
            counted = self.say(
                "counts",
                self.replied,
                attackers=_count(attackers, "piece"),
                guards=_count(guards, "guard"),
            )
            how.append(replace(counted, extra=True))
        return happened, [*how, self.better()]

    def _piece(self) -> tuple[Sentence, list[Sentence]]:
        """Another piece should have taken."""
        lesson = self.lesson
        right, wrong = (standing(self.root, m.from_square) for m in (lesson.best, lesson.played))
        if right[0] == wrong[0]:
            words = {"right": at(*right), "wrong": f"one on {chess.square_name(wrong[1])}"}
        else:
            words = {"right": chess.piece_name(right[0]), "wrong": chess.piece_name(wrong[0])}
        happened = self.say("other piece", self.replied, facts=words)
        how = (
            [self.say("now reply", self.replied)]
            if reply_hits(self.root, self.lesson.played_line)
            else []
        )
        if lesson.kind == "tactical":
            how += self.wins()
        return happened, [*how, self.better()]

    def _only_guard(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        assert lesson.guard
        guard, target = lesson.guard
        move = move_words(after(self.root, lesson.won[:2]), lesson.won[2], self.you)
        words = {"guard": at(*guard), "target": at(*target)}
        gained = material(self.root, lesson.best_line, self.you)
        return self.say("only guard", lesson.won, piece=chess.piece_name(target[0])), [
            self.say("one guard", lesson.won[:1], facts=words),
            self.say("then take", lesson.won, move=move, do=_win(gained)[0]),
        ]

    def _trade(self) -> tuple[Sentence, list[Sentence]]:
        assert self.lesson.trade
        (kind, square), target = self.lesson.trade
        happened = self.say(
            "trade", self.replied, piece=chess.piece_name(kind), square=chess.square_name(square)
        )
        hits = self.say("there attacks", self.replied, target=f"your {at(*target)}")
        return happened, [self.say("reply", self.replied), hits, self.better()]

    def _escaped(self) -> tuple[Sentence, list[Sentence]]:
        assert self.lesson.escaped
        name = chess.piece_name(self.lesson.escaped[0])
        how = [self.say("now reply", self.replied), self.better()]
        return self.say("escaped", self.replied, piece=name), how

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
            how += (
                _tactic(lesson, line, winner)
                or self.can_fork()
                or self.goes_for()
                or self.aims_at()
            )
        return happened, [*how, self.better()] if lesson.kind == "tactical" else how

    def goes_for(self) -> list[Sentence]:
        """What the reply attacks, if the opponent takes it later in the line."""
        if (found := self.taken_later()) is None:
            return []
        target, shown = found
        return [self.say("attacks", shown, target=f"your {at(*target)}")]

    def taken_later(self) -> tuple[Standing, tuple[chess.Move, ...]] | None:
        """The piece that the reply attacks and the opponent takes later, and the moves to it."""
        lesson = self.lesson
        if lesson.kind != "tactical" or len(lesson.lost) <= PLIES:
            return None
        board = after(self.root, self.replied)
        targets = {square: piece for piece, square in attacked(board, self.replied[1].to_square)}
        for i, move in enumerate(lesson.lost[PLIES:]):
            if i % 2 and board.is_capture(move) and move.to_square in targets:
                return (targets[move.to_square], move.to_square), lesson.lost[: PLIES + i + 1]
            targets.pop(move.from_square, None)
            targets.pop(move.to_square, None)
            board.push(move)
        return None

    def aims_at(self) -> list[Sentence]:
        """The piece that falls first, if the reply prepares it without attacking it."""
        lesson = self.lesson
        if lesson.kind != "tactical" or len(lesson.lost) <= PLIES:
            return []
        first = aimed_at(lesson)
        if first is None or first == self.replied[1].to_square:
            return []
        target = at(*standing(after(self.root, self.replied[:1]), first))
        return [self.say("target", lesson.lost, target=f"your {target}")]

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
        how = [self.say("reply", self.replied), *self.follow(threat)]
        if runs and threat.target:
            runs_away = self.say("runs", shown, piece=chess.piece_name(threat.target[0]))
            how.append(replace(runs_away, extra=True))
        return happened, [*how, self.better()]

    def _threat(self) -> tuple[Sentence, list[Sentence]]:
        lesson = self.lesson
        threat = lesson.threat
        assert threat
        runs = _runs(self.root, lesson.best_line[:2], threat.target)
        shown = lesson.best_line[: 2 if runs else 1]
        happened = self.doing("could", shown, deed(threat, lesson.best, runs, self.you, self.you))
        does = effect(threat, lesson.best, self.you, self.you)
        how = [self.say("best threatens", shown, Effect=does)]
        if lesson.late and len(self.replied) > 1:
            do = deed(threat, lesson.best, runs, self.you, self.you)[0]
            happened = self.say("now", shown, do=do, facts={"Do": do[0].upper() + do[1:]})
            how.append(self.say("gave time", self.replied))
        return happened, how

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
