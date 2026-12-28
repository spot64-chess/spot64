"""Explain one owned game move with the experimental coach, on a search of its own."""

from collections.abc import Sequence
from dataclasses import replace

import chess
import chess.engine
from fastapi import HTTPException
from pydantic import BaseModel

from spot64.explanations.motifs.lesson import Lesson
from spot64.explanations.motifs.search import LessonTooSlowError, coach_lesson
from spot64.explanations.motifs.telling import Drawn, Sentence, tell
from spot64.explanations.motifs.wording import Tone
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.providers.stockfish.pool import EnginePoolManager


def _evidence(root: chess.Board, sentence: Sentence) -> SentenceEvidence:
    """A sentence with the moves that prove it, and with each move that it offers."""

    def line(text: str, moves: Sequence[chess.Move]) -> SentenceEvidence:
        return SentenceEvidence.line(text, root.fen(), [move.uci() for move in moves])

    if not sentence.moves:
        return SentenceEvidence(text=sentence.text, kind="advice", moves=[])
    offered = [line(root.san(moves[0]), moves) for moves in sentence.choices]
    return SentenceEvidence(
        text=sentence.text,
        kind="line",
        origin_fen=root.fen(),
        moves=[move.uci() for move in sentence.moves],
        premises=offered,
    )


def _shown(lesson: Lesson, sentences: Sequence[Sentence]) -> list[SentenceEvidence]:
    """The sentences, each line of moves with only one of them: the one that shows most of it."""
    kept: list[SentenceEvidence] = []
    for i, sentence in enumerate(sentences):
        moves = sentence.moves
        others = [*sentences[:i], *sentences[i + 1 :]]
        longer = any(len(o.moves) > len(moves) and o.moves[: len(moves)] == moves for o in others)
        same = any(o.moves == moves for o in sentences[:i])
        repeats = bool(moves) and not sentence.choices and (longer or same)
        kept.append(_evidence(lesson.root, replace(sentence, moves=()) if repeats else sentence))
    return kept


class LessonMovesRead(BaseModel):
    """Moves of one side to draw on the board, in order, and the squares they go for."""

    moves: list[str]
    squares: list[str]


class LessonQuestionRead(BaseModel):
    """What a beginner asks next. The answer shows on demand."""

    text: str
    answer: str


class CoachLessonRead(BaseModel):
    """The experimental coach's lesson for one played move."""

    headline: SentenceEvidence
    text: list[SentenceEvidence]  # why, and what was better
    also: SentenceEvidence | None  # what else was good
    # One thing to check in the next game. A lesson without a reason has none.
    habit: str | None
    question: LessonQuestionRead | None
    threat: LessonMovesRead | None  # what the opponent can do after the played move
    chance: LessonMovesRead | None  # the better move, on the board before the played one


def _drawn(drawn: Drawn | None) -> LessonMovesRead | None:
    if drawn is None:
        return None
    return LessonMovesRead(
        moves=[move.uci() for move in drawn.moves],
        squares=[chess.square_name(square) for square in drawn.squares],
    )


def lesson_read(lesson: Lesson, tone: Tone) -> CoachLessonRead:
    told = tell(lesson, tone)
    asked = told.question
    headline, *text = _shown(lesson, told.sentences)
    also = text.pop() if told.also else None
    return CoachLessonRead(
        headline=headline,
        text=text,
        also=also,
        habit=told.habit,
        question=LessonQuestionRead(text=asked.text, answer=asked.answer) if asked else None,
        threat=_drawn(told.threat),
        chance=_drawn(told.chance),
    )


async def read_coach_lesson(
    manager: EnginePoolManager, fen: str, played: str, tone: Tone
) -> CoachLessonRead:
    try:
        lesson = await coach_lesson(manager, fen, chess.Move.from_uci(played))
    except TimeoutError:
        raise HTTPException(
            status_code=503, detail="Analysis capacity is busy; try again shortly"
        ) from None
    except LessonTooSlowError:
        # Not a 503: asking again would only take as long again.
        raise HTTPException(
            status_code=504, detail="This computer needs too long to search for this lesson"
        ) from None
    except (ValueError, chess.engine.EngineError, OSError):
        raise HTTPException(
            status_code=503,
            detail="The analysis engine could not analyze this position; try again shortly",
        ) from None
    return lesson_read(lesson, tone)
