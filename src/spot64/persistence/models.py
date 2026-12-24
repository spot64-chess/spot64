from __future__ import annotations


def load_models() -> None:
    from spot64.api import middleware, models
    from spot64.chess.analysis import credit_models
    from spot64.chess.analysis import models as analysis_models
    from spot64.chess.games import assistance, clock_models
    from spot64.chess.games import models as game_models
    from spot64.chess.positions import models as position_models
    from spot64.coach import models as coach_models
    from spot64.content import models as content_models
    from spot64.content import puzzle_mode_models, puzzle_practice_models, puzzle_runs
    from spot64.explanations import settings as explanation_settings
    from spot64.learning import (
        blind_test_models,
        curriculum_models,
        habit_models,
        repertoire,
        sparring,
    )
    from spot64.learning.evaluation import transfer_measurement
    from spot64.learning.evidence import models as evidence_models
    from spot64.learning.exercises import transfer
    from spot64.learning.profiling import models as profiling_models
    from spot64.learning.scheduling import spaced_repetition
    from spot64.lesson_packs import models as lesson_pack_models

    _ = (
        middleware,
        models,
        credit_models,
        analysis_models,
        assistance,
        clock_models,
        game_models,
        position_models,
        coach_models,
        content_models,
        puzzle_runs,
        puzzle_mode_models,
        puzzle_practice_models,
        explanation_settings,
        blind_test_models,
        curriculum_models,
        habit_models,
        repertoire,
        sparring,
        transfer_measurement,
        evidence_models,
        transfer,
        profiling_models,
        spaced_repetition,
        lesson_pack_models,
    )
