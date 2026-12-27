"""Put the facts of a lesson into sentences, each with the moves that prove it."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from spot64.explanations.motifs.lesson import DECIDED, PLIES, Lesson, describe
from spot64.explanations.motifs.lines import FORCED_MATE, MATE
from spot64.explanations.motifs.material import material
from spot64.explanations.motifs.threats import Threat
from spot64.explanations.motifs.wording import LESSON, TACTICS, Tone, fill, listed

AT_ONCE = 4  # half-moves within which the reply itself wins the material


@dataclass(frozen=True)
class Sentence:
    """A sentence and the moves that prove it, from the board before the move.

    A sentence without moves says why the first one matters, so it shares that one's proof.
    `choices` are the lines of the moves that the sentence offers, when there are several.
    """

    text: str
    moves: tuple[chess.Move, ...] = ()
    choices: tuple[tuple[chess.Move, ...], ...] = ()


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


def _threatens(threat: Threat) -> str:
    if threat.mate:
        return "mate" if threat.mate == 1 else f"mate in {threat.mate}"
    return f"to get {threat.won}" if threat.won == "a new queen" else f"to win {threat.won}"


def tell(lesson: Lesson, tone: Tone = "serious") -> Telling:
    """The lesson in one tone. The tone chooses the words and never a fact."""
    words = LESSON[tone]
    root, you = lesson.root, lesson.root.turn
    best_line, played_line = lesson.best_line, lesson.played_line
    after = root.copy()
    after.push(lesson.played)
    facts = {
        "played": root.san(lesson.played),
        "best": root.san(lesson.best),
        "Foe": chess.COLOR_NAMES[not you].capitalize(),
        "threat": _threatens(lesson.threat) if lesson.threat else "",
    }
    if len(played_line) > 1:
        facts["reply"] = after.san(played_line[1])

    def say(key: str, moves: Sequence[chess.Move], **more: str) -> Sentence:
        return Sentence(fill(words[key], facts | more), tuple(moves))

    if lesson.kind == "fine":
        if lesson.played == lesson.best or after.is_checkmate():
            key = "best move"
        elif lesson.win_best < DECIDED:
            key = "lost anyway"
        else:
            key = "good move" if lesson.win_played <= 1 - DECIDED else "won anyway"
        return Telling(say(key, played_line[:1]), ())

    why: list[Sentence] = []
    found = {tactic.number for tactic in lesson.tactics}
    tactic = next((number for number in TACTICS if number in found), None)
    if lesson.kind == "tactical" and lesson.score_played <= -FORCED_MATE:
        n = MATE + lesson.score_played
        mated = played_line[: 2 * n]
        happened = say("mated at once" if n == 1 else "mated", mated, n=str(n))
        best = say("best: no mate" if lesson.score_best > -FORCED_MATE else "best", best_line[:1])
    elif lesson.kind == "tactical":
        won = material(root, played_line, not you)
        soon = "loses" if len(lesson.lost) <= AT_ONCE else "loses later"
        key = "loses to a queen" if won == "a new queen" else soon
        happened = say(key, lesson.lost, material=won)
        best = say("best: avoids", best_line)
        if tactic:
            why.append(Sentence(TACTICS[tactic]))
    elif lesson.kind == "missed tactic" and lesson.score_best >= FORCED_MATE:
        n = MATE - lesson.score_best
        mating = best_line[: 2 * n - 1]
        happened = say("missed mate at once" if n == 1 else "missed mate", mating, n=str(n))
        best = say("best: mate", mating)
    elif lesson.kind == "missed tactic":
        won = material(root, best_line, you)
        queen = won == "a new queen"
        happened = say("missed a queen" if queen else "missed", lesson.won, material=won)
        best = say("best", lesson.won)
        if tactic:
            why.append(Sentence(TACTICS[tactic]))
    elif lesson.left and lesson.left.target:
        piece, square = lesson.left.target
        where = f"{chess.piece_name(piece)} on {chess.square_name(square)}"
        happened = say("left", played_line[:2], piece=where)
        best = say("best: avoids", best_line[:1])
    elif lesson.threat:
        happened = say("missed a threat", best_line[:1])
        best = say("best: threatens", best_line[:1])
    elif lesson.answer:
        happened = say("lets threaten", played_line[:2], answer=_threatens(lesson.answer))
        best = say("best: avoids", best_line[:2])
    elif lesson.reasons:
        reason = lesson.reasons[0]
        proof = (best_line if reason.yours else played_line)[:PLIES]
        idea, matters = describe(root, proof, reason)
        if reason.yours:
            key, close = (
                ("gives up", "best: keeps") if reason.before else ("missed idea", "best: gets")
            )
        else:
            key, close = "still has" if reason.before else "has", "best: takes away"
        happened = say(key, proof, idea=idea)
        why.append(Sentence(matters))
        best = say(close, best_line[:PLIES])
    else:
        happened = say("no reason", played_line[:1])
        best = say("best", best_line)

    if lesson.others:
        choices = (best_line, *lesson.others)
        moves = listed([root.san(line[0]) for line in choices], "or")
        why.append(Sentence(fill(words["could"], {"moves": moves}), best_line, choices))
    return Telling(happened, (*why, best))
