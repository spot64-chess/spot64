"""Explain one owned game move with the experimental coach, on a search of its own."""

from collections.abc import Sequence

import chess
import chess.engine
from fastapi import HTTPException

from spot64.explanations.motifs.lesson import Lesson
from spot64.explanations.motifs.search import LessonTooSlowError, coach_lesson
from spot64.explanations.motifs.telling import Sentence, tell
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
        squares=[chess.square_name(square) for square in sentence.squares],
        premises=offered,
    )


def lesson_evidence(lesson: Lesson, tone: Tone) -> list[SentenceEvidence]:
    return [_evidence(lesson.root, sentence) for sentence in tell(lesson, tone).sentences]


async def read_coach_lesson(
    manager: EnginePoolManager, fen: str, played: str, tone: Tone
) -> list[SentenceEvidence]:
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
    return lesson_evidence(lesson, tone)
