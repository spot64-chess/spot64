"""Explain one owned game move with the experimental coach, on a search of its own."""

from collections.abc import Sequence

import chess
import chess.engine
from fastapi import HTTPException
from pydantic import BaseModel

from spot64.explanations.motifs.lesson import Lesson
from spot64.explanations.motifs.search import LessonTooSlowError, coach_lesson
from spot64.explanations.motifs.telling import Sentence, tell
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.providers.stockfish.pool import EnginePoolManager


class CoachLessonRead(BaseModel):
    """What happened, and then why, what else was good and which move was best."""

    happened: SentenceEvidence
    more: list[SentenceEvidence]


def _evidence(root: chess.Board, sentence: Sentence) -> SentenceEvidence:
    """A sentence with the moves that prove it, and with each move that it offers."""

    def line(text: str, moves: Sequence[chess.Move]) -> SentenceEvidence:
        return SentenceEvidence.line(text, root.fen(), [move.uci() for move in moves])

    if not sentence.moves:
        return SentenceEvidence(text=sentence.text, kind="advice", moves=[])
    offered = [line(root.san(moves[0]), moves) for moves in sentence.choices]
    return line(sentence.text, sentence.moves).model_copy(update={"premises": offered})


def lesson_read(lesson: Lesson) -> CoachLessonRead:
    told = tell(lesson)
    return CoachLessonRead(
        happened=_evidence(lesson.root, told.happened),
        more=[_evidence(lesson.root, sentence) for sentence in told.more],
    )


async def read_coach_lesson(manager: EnginePoolManager, fen: str, played: str) -> CoachLessonRead:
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
    return lesson_read(lesson)
