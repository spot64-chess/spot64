"""The player archive: its format name, version, sections and published schema.

``POST /v1/exports`` writes a player archive and ``POST /v1/imports`` restores one
(``spot64.api.data_lifecycle``). ``docs/player-archive.md`` documents the format,
its version history and the compatibility policy. Write the schema with
``uv run python -m spot64.api.player_archive``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictStr,
    TypeAdapter,
    ValidationError,
    create_model,
)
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
from spot64.learning.foreign_reviews import ForeignReview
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
# 4: archives carry reviews brought in from another app's review log (`foreign_reviews`).
ARCHIVE_VERSION = 4
# The first version whose archives name their format; earlier ones never do.
FIRST_NAMED_VERSION = 3
# SHA-256 of the generated schema of each version from the first published one.
ARCHIVE_SCHEMA_DIGESTS = {
    3: "aa9a1da221697ba7c4063459649f715946dc156ca6704c1ff7c6bf6e74cf7873",
    4: "39bc252938cb41cc90b33324f1e878808407de95cd33b6824059f241c9595018",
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
    "foreign_reviews": ArchiveSection(ForeignReview, "many"),
}


# Fields of the archive itself rather than of a record section.
ENVELOPE_FIELDS = ("format", "archive_version", "timed_session_ids", "credential_hash")
# Written by every version for people reading the file; import ignores its text.
NOTICE_FIELD = "lesson_pack_notice"
# Lesson opportunities gained these in 0.3.2 (digest), 0.3.4 (outcome, reason and
# model) and 0.3.5 (sentence proofs).
EXPLANATION_FIELDS = (
    "explanation_digest",
    "explanation_sentence_proofs",
    "explanation_outcome",
    "explanation_reason",
    "explanation_model",
)
_TIMED_SESSION_IDS: TypeAdapter[list[UUID]] = TypeAdapter(list[UUID])
_TEXT: TypeAdapter[str] = TypeAdapter(StrictStr)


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


def _upgrade_0_to_1(archive: dict[str, Any]) -> None:
    # 0.1.0 recorded no repeat answers, so every attempt counted.
    archive.setdefault("uncounted_content_attempts", [])
    opportunities = archive.get("lesson_opportunities")
    if isinstance(opportunities, list):
        for opportunity in opportunities:
            # The fields arrived in 0.3.2, 0.3.4 and 0.3.5; one an archive lacks was
            # not recorded, which for the outcome is not `not_attempted`.
            if isinstance(opportunity, dict):
                for field in EXPLANATION_FIELDS:
                    opportunity.setdefault(field, None)


def _upgrade_1_to_2(archive: dict[str, Any]) -> None:
    # No checkpoint progress existed before version 2.
    archive.setdefault("checkpoint_attempts", [])
    archive.setdefault("checkpoint_positions", [])


def _upgrade_2_to_3(archive: dict[str, Any]) -> None:
    archive["format"] = ARCHIVE_FORMAT


def _upgrade_3_to_4(archive: dict[str, Any]) -> None:
    # No foreign review could be brought in before version 4.
    archive.setdefault("foreign_reviews", [])


# The step that turns each version into the next; nothing else is ever filled in.
UPGRADES: dict[int, Callable[[dict[str, Any]], None]] = {
    0: _upgrade_0_to_1,
    1: _upgrade_1_to_2,
    2: _upgrade_2_to_3,
    3: _upgrade_3_to_4,
}


@cache
def _strict_record(model: type[SQLModel]) -> type[BaseModel]:
    """The record's fields and types, checked strictly.

    Table models do not validate on their own, so a plain model with the same field
    types does it; the table model then validates values as before.
    """
    fields: dict[str, Any] = {
        name: (field.annotation, ...) for name, field in model.model_fields.items()
    }
    return create_model(
        f"Archived{model.__name__}",
        __config__=ConfigDict(extra="forbid", strict=True),
        **fields,
    )


def _check_record(name: str, section: ArchiveSection, record: object) -> None:
    if not isinstance(record, dict):
        raise ArchiveRefused(f"{name} must hold records")
    fields = section.model.model_fields
    if unknown := sorted(set(record) - set(fields)):
        raise ArchiveRefused(f"unknown field {unknown[0]} in {name}")
    if missing := [field for field in fields if field not in record]:
        raise ArchiveRefused(f"missing field {missing[0]} in {name}")
    try:
        # JSON rules, strictly: a number written as text, or a number where
        # true/false belongs, is refused rather than converted.
        _strict_record(section.model).model_validate_json(json.dumps(record))
    except ValidationError as error:
        location = error.errors()[0]["loc"]
        field = location[0] if location else "record"
        raise ArchiveRefused(f"malformed field {field} in {name}") from error


def _check_complete(archive: dict[str, Any]) -> None:
    # In archive order, so a refusal names the same field every time.
    expected = (*ENVELOPE_FIELDS, NOTICE_FIELD, *ARCHIVE_SECTIONS)
    if unknown := sorted(set(archive).difference(expected)):
        raise ArchiveRefused(f"unknown field {unknown[0]}")
    if missing := [field for field in expected if field not in archive]:
        raise ArchiveRefused(f"missing field {missing[0]}")
    try:
        _TIMED_SESSION_IDS.validate_json(json.dumps(archive["timed_session_ids"]), strict=True)
        _TEXT.validate_python(archive["credential_hash"])
        _TEXT.validate_python(archive[NOTICE_FIELD])
    except ValidationError as error:
        raise ArchiveRefused("malformed archive envelope") from error
    for name, section in ARCHIVE_SECTIONS.items():
        value = archive[name]
        if section.shape == "many":
            if not isinstance(value, list):
                raise ArchiveRefused(f"{name} must be a list")
            for record in value:
                _check_record(name, section, record)
        elif value is not None or section.shape == "one":
            _check_record(name, section, value)


def check_document_envelope(document: dict[str, Any]) -> int:
    """Refuse a document by its format name and version alone; return the version."""
    archive_format = document.get("format")
    if archive_format is not None and not isinstance(archive_format, str):
        raise ArchiveRefused("format must be text")
    version = document.get("archive_version", 0)
    if type(version) is not int or version < 0:
        raise ArchiveRefused("archive_version must be a whole number")
    check_envelope(archive_format, version)
    return version


def read_archive(document: dict[str, Any]) -> dict[str, Any]:
    """Check the envelope, upgrade an older archive in place and check it is complete.

    The result is an archive of the current version. Only the upgrade steps fill in
    anything; a field or section they do not add must be present, and an unknown one
    is refused.
    """
    version = check_document_envelope(document)
    for step in range(version, ARCHIVE_VERSION):
        UPGRADES[step](document)
        document["archive_version"] = step + 1
    _check_complete(document)
    return document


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
