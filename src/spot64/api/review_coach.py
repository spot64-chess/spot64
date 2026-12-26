"""Explain one owned game move with the experimental coach, on a search of its own."""

import chess
import chess.engine
from fastapi import HTTPException

from spot64.explanations.motifs.lesson import MATE, Lesson
from spot64.explanations.motifs.search import NODES, LessonTooSlowError, coach_lesson
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.providers.stockfish.pool import EnginePoolManager


def _score(score: int) -> str:
    """A score from the player's side, as the board shows it: "+1.3", "mate in 2"."""
    if abs(score) < MATE - 100:
        return f"{score / 100:+.1f}"
    moves = MATE - abs(score)
    return f"mate in {moves}" if score > 0 else f"mated in {moves}"


def lesson_evidence(fen: str, lesson: Lesson) -> list[SentenceEvidence]:
    """Each sentence with the moves that prove it, or with the scores behind the cost."""
    scores = (
        f"{lesson.best} {_score(lesson.score_best)}, {lesson.played} "
        f"{_score(lesson.score_played)}; {NODES:,} positions searched for each"
    )
    return [
        SentenceEvidence.line(sentence.text, fen, [move.uci() for move in sentence.moves])
        if sentence.moves
        else SentenceEvidence(
            text=sentence.text, kind="fact", detail=scores, origin_fen=fen, moves=[]
        )
        for sentence in lesson.sentences
    ]


async def read_coach_lesson(
    manager: EnginePoolManager, fen: str, played: str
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
    return lesson_evidence(fen, lesson)
