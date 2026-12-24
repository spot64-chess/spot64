"""The player archive: its format name, version, sections and published schema.

``POST /v1/exports`` writes a player archive and ``POST /v1/imports`` restores one
(``spot64.api.data_lifecycle``). ``docs/player-archive.md`` documents the format,
its version history and the compatibility policy. Write the schema with
``uv run python -m spot64.api.player_archive``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictStr, TypeAdapter, ValidationError, create_model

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
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition, UnitOpening
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.evidence.models import Evidence
from spot64.learning.exchange_records import (
    ExchangeRefused,
    RecordSection,
    check_section,
    close_record_definitions,
    section_type,
)
from spot64.learning.exchange_records import (
    write_schema as write_json_schema,
)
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
# 4: archives carry foreign reviews (`foreign_reviews`).
# 5: archives carry no foreign reviews; a version 4 archive's are dropped on import.
# 6: archives carry the player's blind transfer tests and their positions, and when
#    the player opened each foundations unit.
ARCHIVE_VERSION = 6
# The first version whose archives name their format; earlier ones never do.
FIRST_NAMED_VERSION = 3
# SHA-256 of the generated schema of each version from the first published one.
ARCHIVE_SCHEMA_DIGESTS = {
    3: "aa9a1da221697ba7c4063459649f715946dc156ca6704c1ff7c6bf6e74cf7873",
    4: "39bc252938cb41cc90b33324f1e878808407de95cd33b6824059f241c9595018",
    5: "268bef54ebc46a6d36735200bb26c3b970a5fc26a276a5c9a8f3e7301976143d",
    6: "4bc81a7230c687d36f511bbf1383eecbec07b5707941d5063ddaaece45c2bf1c",
}

# The export's response header naming a written archive that import would refuse as too large.
ARCHIVE_NOTICE_HEADER = "Spot64-Archive-Notice"

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "player-archive.schema.json"
SCHEMA_ID = f"urn:spot64:player-archive:{ARCHIVE_VERSION}"


ARCHIVE_SECTIONS: dict[str, RecordSection] = {
    "player": RecordSection(Player, "one"),
    "profile": RecordSection(PlayerProfile, "optional"),
    "onboarding": RecordSection(PlayerOnboarding, "optional"),
    "play_sessions": RecordSection(PlaySession, "many"),
    "play_clocks": RecordSection(PlayClock, "many"),
    "session_hint_reveals": RecordSection(SessionHintReveal, "many"),
    "positive_move_credits": RecordSection(PositiveMoveCredit, "many"),
    "sparring_attempts": RecordSection(SparringAttempt, "many"),
    "checkpoint_attempts": RecordSection(CheckpointAttempt, "many"),
    "checkpoint_positions": RecordSection(CheckpointPosition, "many"),
    "unit_openings": RecordSection(UnitOpening, "many"),
    "blind_tests": RecordSection(BlindTest, "many"),
    "blind_test_positions": RecordSection(BlindTestPosition, "many"),
    "repertoires": RecordSection(Repertoire, "many"),
    "repertoire_attempts": RecordSection(RepertoireAttempt, "many"),
    "games": RecordSection(Game, "many"),
    "positions": RecordSection(Position, "many"),
    "engine_analyses": RecordSection(EngineAnalysis, "many"),
    "review_moves": RecordSection(GameMoveReview, "many"),
    "analysis_jobs": RecordSection(AnalysisJob, "many"),
    "lesson_opportunities": RecordSection(PersistedLessonOpportunity, "many"),
    "evidence": RecordSection(Evidence, "many"),
    "profile_observations": RecordSection(ProfileObservation, "many"),
    "lesson_attempts": RecordSection(LessonAttempt, "many"),
    "transfer_positions": RecordSection(TransferPosition, "many", reference=True),
    "transfer_measurements": RecordSection(TransferMeasurement, "many"),
    "coach_student_links": RecordSection(CoachStudentLink, "many"),
    "skill_states": RecordSection(SkillState, "many"),
    "review_schedules": RecordSection(ReviewSchedule, "many"),
    "schedule_review_observations": RecordSection(ScheduleReviewObservation, "many"),
    "study_sessions": RecordSection(StudySession, "many"),
    "content_attempts": RecordSection(ContentAttempt, "many"),
    "uncounted_content_attempts": RecordSection(UncountedContentAttempt, "many"),
    "puzzle_runs": RecordSection(PuzzleRun, "many"),
    "puzzle_mode_bindings": RecordSection(PuzzleModeBinding, "many"),
    "puzzle_content_items": RecordSection(ContentItem, "many", reference=True),
    "puzzle_rating": RecordSection(PuzzleRating, "optional"),
    "puzzle_daily_sets": RecordSection(PuzzleDailySet, "many"),
    "puzzle_daily_slots": RecordSection(PuzzleDailySlot, "many"),
    "puzzle_rating_events": RecordSection(PuzzleRatingEvent, "many"),
    "habit_policy": RecordSection(HabitPolicy, "optional"),
    "habit_goals": RecordSection(HabitGoal, "many"),
    "habit_days": RecordSection(HabitDay, "many"),
    "habit_credits": RecordSection(HabitCredit, "many"),
    "pattern_targets": RecordSection(PatternTarget, "many"),
    "pattern_awards": RecordSection(PatternAward, "many"),
    "pattern_award_evidence": RecordSection(PatternAwardEvidence, "many"),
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


class ArchiveRefused(ExchangeRefused):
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


def _upgrade_4_to_5(archive: dict[str, Any]) -> None:
    # Version 5 keeps no foreign reviews: a version 4 archive's are dropped.
    if "foreign_reviews" not in archive:
        raise ArchiveRefused("missing field foreign_reviews")
    del archive["foreign_reviews"]


def _upgrade_5_to_6(archive: dict[str, Any]) -> None:
    # No blind test could be taken before version 6, and no opened unit was recorded.
    archive.setdefault("unit_openings", [])
    archive.setdefault("blind_tests", [])
    archive.setdefault("blind_test_positions", [])


# The step that turns each version into the next; nothing else is ever filled in or
# dropped.
UPGRADES: dict[int, Callable[[dict[str, Any]], None]] = {
    0: _upgrade_0_to_1,
    1: _upgrade_1_to_2,
    2: _upgrade_2_to_3,
    3: _upgrade_3_to_4,
    4: _upgrade_4_to_5,
    5: _upgrade_5_to_6,
}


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
        check_section(name, section, archive[name], ArchiveRefused)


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


def player_archive_document() -> type[BaseModel]:
    """The archive's fields for the API contract: every section required, records untyped.

    The published schema types every record.
    """
    shapes: dict[str, Any] = {
        "one": dict[str, Any],
        "optional": dict[str, Any] | None,
        "many": list[dict[str, Any]],
    }
    fields: dict[str, Any] = {
        "format": (Literal[ARCHIVE_FORMAT], ...),
        "archive_version": (Literal[ARCHIVE_VERSION], ...),
    }
    for name, section in ARCHIVE_SECTIONS.items():
        fields[name] = (shapes[section.shape], ...)
    fields |= {
        "timed_session_ids": (list[UUID], ...),
        "credential_hash": (str, ...),
        "lesson_pack_notice": (str, ...),
    }
    return create_model("PlayerArchive", __config__=ConfigDict(extra="forbid"), **fields)


def player_archive_schema() -> dict[str, Any]:
    """JSON Schema of the archive this version writes, from the record models."""
    fields: dict[str, Any] = {
        "format": (Literal[ARCHIVE_FORMAT], ...),
        "archive_version": (Literal[ARCHIVE_VERSION], ...),
    }
    for name, section in ARCHIVE_SECTIONS.items():
        fields[name] = (section_type(section), ...)
    fields |= {
        "timed_session_ids": (list[UUID], ...),
        "credential_hash": (str, ...),
        "lesson_pack_notice": (str, ...),
    }
    archive = create_model("PlayerArchive", __config__=ConfigDict(extra="forbid"), **fields)
    schema: dict[str, Any] = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    schema.update(archive.model_json_schema(mode="serialization"))
    close_record_definitions(schema, ARCHIVE_SECTIONS.values())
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


def write_schema(path: Path = SCHEMA_PATH) -> None:
    write_json_schema(player_archive_schema(), path)


if __name__ == "__main__":
    write_schema()
