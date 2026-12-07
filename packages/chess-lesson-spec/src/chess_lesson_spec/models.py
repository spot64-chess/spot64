from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from chess_lesson_spec.claims import ExplanationClaim

SPEC_VERSION = "1.0.0"
"""The newest lesson specification version this package implements."""

SUPPORTED_VERSIONS: tuple[str, ...] = ("0.1.0", "0.2.0", "1.0.0")
"""Lesson versions a 1.0 reader accepts (SPEC.md section 7). PATCH is ignored."""

VERSION_PATTERN = r"^(0\.1|0\.2|1\.0)\.(0|[1-9][0-9]*)$"

Square = Annotated[str, Field(pattern=r"^[a-h][1-8]$")]


class DomainEventEnvelope(BaseModel):
    """Standard envelope for internal domain events."""

    # Not part of the lesson specification (SPEC.md section 1).

    event_id: str
    occurred_at: datetime
    schema_version: str
    correlation_id: str
    causation_id: str
    event_type: str
    payload: dict[str, Any]


class _LessonPart(BaseModel):
    """Lesson objects refuse unknown fields (SPEC.md section 7)."""

    model_config = ConfigDict(extra="forbid")


class Source(_LessonPart):
    kind: Literal["player_game", "custom", "external"]
    fen: str


class Diagnosis(_LessonPart):
    primary: str
    secondary: list[str] = Field(default_factory=list)
    confidence: float
    evidence_refs: list[str] = Field(default_factory=list)


class Objective(_LessonPart):
    type: str
    instruction: str


class AcceptedMove(_LessonPart):
    san: str
    lan: str | None = None
    reason: str | None = None


class VisualizationCommand(_LessonPart):
    """Base class for visualization commands."""

    command: str
    description: str = Field(
        ...,
        min_length=1,
        description="Human-readable description for screen readers and text-only clients",
    )


class HighlightSquareCommand(VisualizationCommand):
    command: Literal["highlight_square"] = "highlight_square"
    square: Square


class HighlightRegionCommand(VisualizationCommand):
    command: Literal["highlight_region"] = "highlight_region"
    squares: list[Square]


class HighlightPieceCommand(VisualizationCommand):
    command: Literal["highlight_piece"] = "highlight_piece"
    square: Square


class DimIrrelevantPiecesCommand(VisualizationCommand):
    command: Literal["dim_irrelevant_pieces"] = "dim_irrelevant_pieces"


class DrawArrowCommand(VisualizationCommand):
    command: Literal["draw_arrow"] = "draw_arrow"
    origin: Square
    target: Square


class DrawAttackMapCommand(VisualizationCommand):
    command: Literal["draw_attack_map"] = "draw_attack_map"
    square: Square


class DrawDefenceMapCommand(VisualizationCommand):
    command: Literal["draw_defence_map"] = "draw_defence_map"
    square: Square


class ShowGhostPieceCommand(VisualizationCommand):
    command: Literal["show_ghost_piece"] = "show_ghost_piece"
    square: Square
    piece: str = Field(pattern=r"^[PNBRQKpnbrqk]$")


class AnimateLineCommand(VisualizationCommand):
    command: Literal["animate_line"] = "animate_line"
    moves: list[str]


class FlipBoardCommand(VisualizationCommand):
    command: Literal["flip_board"] = "flip_board"


class HideCoordinatesCommand(VisualizationCommand):
    command: Literal["hide_coordinates"] = "hide_coordinates"


class TemporarilyHidePiecesCommand(VisualizationCommand):
    command: Literal["temporarily_hide_pieces"] = "temporarily_hide_pieces"
    squares: list[Square]


class ComparePositionsCommand(VisualizationCommand):
    command: Literal["compare_positions"] = "compare_positions"
    fen_a: str
    fen_b: str


VisualizationType = Annotated[
    HighlightSquareCommand
    | HighlightRegionCommand
    | HighlightPieceCommand
    | DimIrrelevantPiecesCommand
    | DrawArrowCommand
    | DrawAttackMapCommand
    | DrawDefenceMapCommand
    | ShowGhostPieceCommand
    | AnimateLineCommand
    | FlipBoardCommand
    | HideCoordinatesCommand
    | TemporarilyHidePiecesCommand
    | ComparePositionsCommand,
    Field(discriminator="command"),
]


class Interaction(_LessonPart):
    input: str = Field(
        description=(
            "move or none. Lessons before 1.0 may hold any string; every value but none means move."
        )
    )
    maximum_attempts: int = Field(ge=0)
    accepted_moves: list[AcceptedMove] = Field(default_factory=list)
    solution: list[Annotated[str, Field(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")]] = Field(
        default_factory=list,
        description="UCI line from source.fen, alternating solver moves and automatic replies.",
    )


class Hint(_LessonPart):
    level: int = Field(ge=1)
    kind: str
    text: str
    squares: list[Square] = Field(default_factory=list)
    visualizations: list[VisualizationType] = Field(default_factory=list)


class Explanation(_LessonPart):
    text: str
    deterministic_text: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "The explanation built by fixed rules from the checked facts. Required from 1.0.0 "
            "in a move lesson that has an explanation; equal to text unless text is narrated."
        ),
    )
    claims: list[ExplanationClaim] = Field(default_factory=list)
    visualizations: list[VisualizationType] = Field(default_factory=list)


class Verification(_LessonPart):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"properties": {"status": {"const": "source_verified"}}},
            "then": {
                "properties": {
                    "engine": {"type": "null"},
                    "engine_binary_digest": {"type": "null"},
                    "nodes": {"type": "null"},
                    "multipv": {"type": "null"},
                }
            },
            "else": {
                "required": ["engine"],
                "properties": {"engine": {"type": "string", "minLength": 1}},
            },
        }
    )

    status: Literal["verified", "unverified", "source_verified"]
    engine: str | None = None
    engine_binary_digest: str | None = None
    nodes: int | None = None
    multipv: int | None = None
    verified_at: datetime | None = None

    @model_validator(mode="after")
    def require_engine_provenance(self) -> Self:
        if self.status == "source_verified" and any(
            value is not None
            for value in (self.engine, self.engine_binary_digest, self.nodes, self.multipv)
        ):
            raise PydanticCustomError(
                "inconsistent_verification", "Source verification cannot claim engine provenance"
            )
        if self.status != "source_verified" and not self.engine:
            raise PydanticCustomError(
                "inconsistent_verification", "Engine verification requires an engine"
            )
        return self


class MasteryImpact(_LessonPart):
    skill_key: str
    delta: float


class LessonSpec(_LessonPart):
    model_config = ConfigDict(
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"schema_version": {"pattern": r"^1\."}}},
                    "then": {
                        "properties": {
                            "interaction": {"properties": {"input": {"enum": ["move", "none"]}}}
                        }
                    },
                },
                {
                    "if": {
                        "properties": {"source": {"properties": {"kind": {"const": "player_game"}}}}
                    },
                    "then": {
                        "required": ["diagnosis"],
                        "properties": {"diagnosis": {"type": "object"}},
                    },
                },
                {
                    "if": {
                        "properties": {
                            "verification": {"properties": {"status": {"const": "source_verified"}}}
                        }
                    },
                    "then": {
                        "properties": {
                            "source": {"properties": {"kind": {"const": "external"}}},
                            "interaction": {
                                "required": ["solution"],
                                "properties": {
                                    "solution": {"minItems": 1},
                                    "accepted_moves": {"maxItems": 0},
                                },
                            },
                            "mastery": {"type": "null"},
                        }
                    },
                },
            ]
        }
    )

    schema_version: str = Field(
        pattern=VERSION_PATTERN,
        description="MAJOR.MINOR.PATCH; this package reads 0.1, 0.2 and 1.0 lessons.",
    )
    lesson_id: str
    source: Source
    diagnosis: Diagnosis | None = None
    objective: Objective
    interaction: Interaction
    hints: list[Hint] = Field(default_factory=list)
    explanation: Explanation | None = None
    verification: Verification
    mastery: MasteryImpact | None = None

    @model_validator(mode="after")
    def validate_source_contract(self) -> Self:
        if self.source.kind == "player_game" and self.diagnosis is None:
            raise PydanticCustomError("malformed", "Player-game lessons require a diagnosis")
        if self.schema_version.startswith("1.") and self.interaction.input not in {"move", "none"}:
            raise PydanticCustomError("malformed", "A 1.0 lesson's input is move or none")
        if self.verification.status == "source_verified":
            if self.source.kind != "external":
                raise PydanticCustomError(
                    "inconsistent_verification", "Source verification requires an external source"
                )
            if not self.interaction.solution:
                raise PydanticCustomError(
                    "inconsistent_verification", "Source verification requires a solution line"
                )
            if self.interaction.accepted_moves or self.mastery is not None:
                raise PydanticCustomError(
                    "inconsistent_verification",
                    "Source verification cannot claim accepted moves or mastery",
                )
        return self


def lesson_json_schema() -> dict[str, Any]:
    """The published JSON schema for LessonSpec documents (schemas/lesson-spec.schema.json).

    It expresses structure only; SPEC.md section 3 lists the rules it cannot express.
    """
    minor = ".".join(SPEC_VERSION.split(".")[:2])
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:spot64:lesson-spec:{minor}",
        **LessonSpec.model_json_schema(),
        "title": f"Spot64 LessonSpec {minor}",
    }
