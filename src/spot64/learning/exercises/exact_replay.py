from __future__ import annotations

from chess_lesson_spec import (
    SPEC_VERSION,
    AcceptedMove,
    Diagnosis,
    Hint,
    Interaction,
    LessonSpec,
    Objective,
    Source,
    Verification,
)

from spot64.chess.analysis.exact_lesson_moves import EXACT_MOVE_REASON
from spot64.providers.engine.config import active_engine_profile


async def generate_exact_replay_exercise(
    diagnosis: Diagnosis,
    fen: str,
    lesson_id: str,
    accepted_moves_san: list[str],
    hints: list[Hint] | None = None,
    *,
    exact: bool = False,
    engine: str | None = None,
) -> LessonSpec:
    """
    Generate an exact-replay exercise from a diagnosed position.

    ``engine`` names the engine profile whose search the lesson is verified
    against; without it, the active engine profile.
    """
    if hints is None:
        hints = []

    source = Source(kind="player_game", fen=fen)
    objective = Objective(
        type="exact_replay",
        instruction=(
            # With the tables, every best-result move avoids a forced mate.
            (
                "Find a move that does not allow mate."
                if exact
                else "Find a sound move that does not allow mate."
            )
            if diagnosis.primary == "threat_processing.allowed_mate"
            else "Find a move that keeps the best endgame result."
            if exact
            else "Find a sound move."
        ),
    )
    reason = EXACT_MOVE_REASON if exact else "Within the engine soundness tolerance"
    accepted_moves = [AcceptedMove(san=san, reason=reason) for san in accepted_moves_san]
    interaction = Interaction(input="move", maximum_attempts=3, accepted_moves=accepted_moves)

    # Unverified until verify_lesson checks the accepted moves.
    verification = Verification(
        status="unverified",
        engine=engine if engine is not None else active_engine_profile().name,
    )

    return LessonSpec(
        schema_version=SPEC_VERSION,
        lesson_id=lesson_id,
        source=source,
        diagnosis=diagnosis,
        objective=objective,
        interaction=interaction,
        hints=hints,
        verification=verification,
    )
