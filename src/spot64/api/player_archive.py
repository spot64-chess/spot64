"""The player archive: its format name, version, sections and published schema.

``POST /v1/exports`` writes a player archive and ``POST /v1/imports`` restores one
(``spot64.api.data_lifecycle``). ``docs/player-archive.md`` documents the format,
its version history and the compatibility policy. Write the schema with
``uv run python -m spot64.api.player_archive``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import ConfigDict, create_model
from sqlmodel import SQLModel

from spot64.api.models import Player, PlayerOnboarding, PlayerProfile
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.games.assistance import SessionHintReveal
from spot64.chess.games.clock_models import PlayClock
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.coach.models import CoachStudentLink
from spot64.content.models import (
    ContentAttempt,
    ContentItem,
    LessonAttempt,
    StudySession,
    UncountedContentAttempt,
)
from spot64.content.puzzle_mode_models import PuzzleModeBinding
from spot64.content.puzzle_practice_models import (
    PuzzleDailySet,
    PuzzleDailySlot,
    PuzzleRating,
    PuzzleRatingEvent,
)
from spot64.content.puzzle_runs import PuzzleRun
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.evidence.models import Evidence
from spot64.learning.exercises.transfer import TransferPosition
from spot64.learning.habit_models import (
    HabitCredit,
    HabitDay,
    HabitGoal,
    HabitPolicy,
    PatternAward,
    PatternAwardEvidence,
    PatternTarget,
)
from spot64.learning.profiling.models import ProfileObservation, SkillState
from spot64.learning.repertoire import Repertoire, RepertoireAttempt
from spot64.learning.scheduling.spaced_repetition import (
    ReviewSchedule,
    ScheduleReviewObservation,
)
from spot64.learning.sparring import SparringAttempt

ARCHIVE_FORMAT = "spot64-player-archive"

# The archive format this version writes and the newest it imports. Raise it with
# any change to what an archive may contain (a section, a field, or a value an
# earlier version does not accept), so that version refuses the archive by name
# instead of dropping or misreading part of it. Each version has a line here, a
# schema digest below and a row in docs/player-archive.md.
# 0: written by 0.1.0 to 0.3.5, before archives recorded their version.
# 1: lessons may record a request too large for their model (`request_too_large`).
# 2: archives carry the player's foundations checkpoint attempts and positions.
# 3: archives name their format (`format`).
ARCHIVE_VERSION = 3
# The first version whose archives name their format; earlier ones never do.
FIRST_NAMED_VERSION = 3
# SHA-256 of the generated schema of each version from the first published one.
ARCHIVE_SCHEMA_DIGESTS = {
    3: "aa9a1da221697ba7c4063459649f715946dc156ca6704c1ff7c6bf6e74cf7873",
}

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "player-archive.schema.json"
SCHEMA_ID = "https://github.com/spot64-chess/spot64/schemas/player-archive.schema.json"


@dataclass(frozen=True)
class ArchiveSection:
    """One record type in an archive: one record, an optional one, or a list."""

    model: type[SQLModel]
    shape: Literal["one", "optional", "many"]
    # Shared catalogue rows the player's records name, carried so the archive is
    # closed; import never changes the installed catalogue.
    reference: bool = False


ARCHIVE_SECTIONS: dict[str, ArchiveSection] = {
    "player": ArchiveSection(Player, "one"),
    "profile": ArchiveSection(PlayerProfile, "optional"),
    "onboarding": ArchiveSection(PlayerOnboarding, "optional"),
    "play_sessions": ArchiveSection(PlaySession, "many"),
    "play_clocks": ArchiveSection(PlayClock, "many"),
    "session_hint_reveals": ArchiveSection(SessionHintReveal, "many"),
    "positive_move_credits": ArchiveSection(PositiveMoveCredit, "many"),
    "sparring_attempts": ArchiveSection(SparringAttempt, "many"),
    "checkpoint_attempts": ArchiveSection(CheckpointAttempt, "many"),
    "checkpoint_positions": ArchiveSection(CheckpointPosition, "many"),
    "repertoires": ArchiveSection(Repertoire, "many"),
    "repertoire_attempts": ArchiveSection(RepertoireAttempt, "many"),
    "games": ArchiveSection(Game, "many"),
    "positions": ArchiveSection(Position, "many"),
    "engine_analyses": ArchiveSection(EngineAnalysis, "many"),
    "review_moves": ArchiveSection(GameMoveReview, "many"),
    "analysis_jobs": ArchiveSection(AnalysisJob, "many"),
    "lesson_opportunities": ArchiveSection(PersistedLessonOpportunity, "many"),
    "evidence": ArchiveSection(Evidence, "many"),
    "profile_observations": ArchiveSection(ProfileObservation, "many"),
    "lesson_attempts": ArchiveSection(LessonAttempt, "many"),
    "transfer_positions": ArchiveSection(TransferPosition, "many", reference=True),
    "transfer_measurements": ArchiveSection(TransferMeasurement, "many"),
    "coach_student_links": ArchiveSection(CoachStudentLink, "many"),
    "skill_states": ArchiveSection(SkillState, "many"),
    "review_schedules": ArchiveSection(ReviewSchedule, "many"),
    "schedule_review_observations": ArchiveSection(ScheduleReviewObservation, "many"),
    "study_sessions": ArchiveSection(StudySession, "many"),
    "content_attempts": ArchiveSection(ContentAttempt, "many"),
    "uncounted_content_attempts": ArchiveSection(UncountedContentAttempt, "many"),
    "puzzle_runs": ArchiveSection(PuzzleRun, "many"),
    "puzzle_mode_bindings": ArchiveSection(PuzzleModeBinding, "many"),
    "puzzle_content_items": ArchiveSection(ContentItem, "many", reference=True),
    "puzzle_rating": ArchiveSection(PuzzleRating, "optional"),
    "puzzle_daily_sets": ArchiveSection(PuzzleDailySet, "many"),
    "puzzle_daily_slots": ArchiveSection(PuzzleDailySlot, "many"),
    "puzzle_rating_events": ArchiveSection(PuzzleRatingEvent, "many"),
    "habit_policy": ArchiveSection(HabitPolicy, "optional"),
    "habit_goals": ArchiveSection(HabitGoal, "many"),
    "habit_days": ArchiveSection(HabitDay, "many"),
    "habit_credits": ArchiveSection(HabitCredit, "many"),
    "pattern_targets": ArchiveSection(PatternTarget, "many"),
    "pattern_awards": ArchiveSection(PatternAward, "many"),
    "pattern_award_evidence": ArchiveSection(PatternAwardEvidence, "many"),
}


class ArchiveRefused(ValueError):
    """An archive this version of Spot64 does not restore, with the reason."""


def check_envelope(archive_format: str | None, version: int) -> None:
    """Refuse another kind of file, a newer version, or a name that does not fit."""
    if archive_format is not None and archive_format != ARCHIVE_FORMAT:
        raise ArchiveRefused("this file is not a Spot64 player archive")
    if version > ARCHIVE_VERSION:
        raise ArchiveRefused(
            f"made by a newer version of Spot64 (archive format {version}); "
            "update Spot64 to import it"
        )
    if archive_format is None and version >= FIRST_NAMED_VERSION:
        raise ArchiveRefused(f"archive format {version} must name its format")
    if archive_format is not None and version < FIRST_NAMED_VERSION:
        raise ArchiveRefused(f"archive format {version} cannot name its format")


def _section_type(section: ArchiveSection) -> Any:
    record: Any = section.model
    if section.shape == "one":
        return record
    if section.shape == "optional":
        return record | None
    return list[record]


def player_archive_schema() -> dict[str, Any]:
    """JSON Schema of the archive this version writes, from the record models."""
    fields: dict[str, Any] = {
        "format": (Literal[ARCHIVE_FORMAT], ...),
        "archive_version": (Literal[ARCHIVE_VERSION], ...),
    }
    for name, section in ARCHIVE_SECTIONS.items():
        fields[name] = (_section_type(section), ...)
    fields |= {
        "timed_session_ids": (list[UUID], ...),
        "credential_hash": (str, ...),
        "lesson_pack_notice": (str, ...),
    }
    archive = create_model("PlayerArchive", __config__=ConfigDict(extra="forbid"), **fields)
    schema: dict[str, Any] = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    schema.update(archive.model_json_schema(mode="serialization"))
    # An export writes every field of every record; null means not recorded.
    records = {section.model.__name__ for section in ARCHIVE_SECTIONS.values()}
    for name, definition in schema["$defs"].items():
        if name in records:
            definition["required"] = list(definition["properties"])
            definition["additionalProperties"] = False
    schema["$id"] = SCHEMA_ID
    schema["title"] = "Spot64 player archive"
    schema["description"] = (
        f"A Spot64 player archive, format version {ARCHIVE_VERSION}: every record a "
        "player owns, written by POST /v1/exports and restored by POST /v1/imports. "
        "Every field is present and null means not recorded. Rules that span records "
        "(ownership, references between records, replayed moves and schedules) and "
        "earlier versions are in docs/player-archive.md."
    )
    return schema


def schema_digest(schema: dict[str, Any]) -> str:
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_schema(path: Path = SCHEMA_PATH) -> None:
    path.write_text(
        json.dumps(player_archive_schema(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    write_schema()
