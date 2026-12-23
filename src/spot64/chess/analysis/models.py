import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

import chess
from chess_lesson_spec import Explanation
from pydantic import BaseModel, ConfigDict, PrivateAttr
from sqlalchemy import Column, UniqueConstraint, inspect
from sqlmodel import JSON, Field, SQLModel

from spot64.chess.positions.models import Position
from spot64.chess.variants import STANDARD, VariantName, board_variant


class EngineAnalysisConfig(BaseModel):
    engine_name: str
    engine_version: str
    network: str | None = None
    options: dict[str, Any] = {}
    nodes: int | None = None
    depth: int | None = None
    time_ms: int | None = None
    multipv: int = 1
    # Absent (``None``) at the default scale of 1, so rows written before
    # ``engine.node_scale`` existed keep the same reuse key.
    node_scale: float | None = None
    # Absent at 1 too: ``engine.score_scale``, also stored on each line.
    score_scale: float | None = None
    # Absent for UCI, the default; "xboard" for an XBoard engine process.
    protocol: str | None = None


class EngineLine(BaseModel):
    """Typed read of one stored ``EngineAnalysis.raw_result`` line.

    Rows written before the line extension carry only ``pv`` and one of
    ``score_cp``/``score_mate``; every extended field is then ``None``. Scores
    and ``wdl`` (wins, draws, losses per mille) are from the side to move.
    ``nps`` is wall-clock dependent: record it, never compare or key on it.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    pv: list[str] = []
    score_cp: int | None = None
    score_mate: int | None = None
    wdl: tuple[int, int, int] | None = None
    depth: int | None = None
    seldepth: int | None = None
    nodes: int | None = None
    nps: int | None = None
    multipv: int | None = None
    # The profile's ``engine.score_scale`` when it was not 1; ``None`` means 1.
    score_scale: float | None = None


class EngineAnalysis(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    position_id: UUID = Field(foreign_key="position.id", index=True)
    config: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # One dict per MultiPV line, best first: {"pv": [...], "score_cp": 50} plus,
    # when the engine reports them, "wdl", "depth", "seldepth", "nodes", "nps"
    # and "multipv" (see ``EngineLine``). Absent keys mean "not reported".
    raw_result: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)

    # Fresh searches carry their root until persistence supplies the Position link.
    _search_root: tuple[str, VariantName] | None = PrivateAttr(default=None)

    @classmethod
    def from_search(
        cls,
        board: chess.Board,
        *,
        raw_result: list[dict[str, Any]],
        config: dict[str, Any] | None = None,
    ) -> "EngineAnalysis":
        analysis = cls(config=config or {}, raw_result=raw_result)
        analysis._search_root = board.fen(), board_variant(board)
        return analysis

    @property
    def search_root(self) -> tuple[str, VariantName] | None:
        # SQLAlchemy loads saved rows without initializing Pydantic private attributes.
        return self._search_root if self.__pydantic_private__ else None

    def link_position(self, position: Position, variant: VariantName = STANDARD) -> None:
        """Check the live search before its durable Position link takes over."""
        state = inspect(self)
        if state is not None and state.has_identity and self.position_id != position.id:
            raise ValueError("Cannot move a saved search to another position")
        if self.search_root is not None and self.search_root != (position.fen, variant):
            raise ValueError("The analysis was searched from a different position or variant")
        self.position_id = position.id

    def lines(self) -> list[EngineLine]:
        return [EngineLine.model_validate(line) for line in self.raw_result]


class AnalysisJob(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    game_id: UUID = Field(foreign_key="game.id")
    status: str = "pending"  # pending, running, completed, failed
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    error: str | None = None


class PersistedDiagnosis(BaseModel):
    primary: str
    secondary: list[str]
    confidence: float


def explanation_digest(explanation: Explanation | None) -> str | None:
    """Fingerprint the text and cited lines the server accepted for a saved lesson."""
    if explanation is None:
        return None
    accepted = {
        "text": explanation.text,
        "claims": [[c.text, c.evidence_ref, list(c.line)] for c in explanation.claims],
    }
    canonical = json.dumps(accepted, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


# Per claim, the exclusive display-text end offset and either witnessing plies
# (zero for a root fact), an advice marker, or None for an unisolated proof.
# Offsets retain no model prose.
type StoredSentenceProofs = list[list[tuple[int, int | Literal["advice"] | None]]]


class PersistedLessonOpportunity(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    game_id: UUID = Field(foreign_key="game.id", index=True)
    source_position_id: UUID = Field(foreign_key="position.id", index=True)
    player_id: str | None = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    lesson_spec: dict[str, Any] = Field(sa_type=JSON)
    verification_status: str = Field(default="unverified", index=True)
    verification_analysis_id: UUID | None = Field(default=None, index=True)
    verification_error: str | None = None
    # SHA-256 of the explanation text and claims the server accepted when it
    # saved this lesson. Older rows and edited text get the strict text check.
    # A ``teaching-<format>:`` digest also covers the receipt in the lesson's
    # evidence (``lesson_receipts``).
    explanation_digest: str | None = None
    # Per-claim sentence ends and witnessing plies from the slot validator.
    explanation_sentence_proofs: StoredSentenceProofs | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    # NULL means no outcome was recorded, not that no model was tried.
    explanation_outcome: str | None = None
    explanation_reason: str | None = None
    explanation_model: str | None = None


class GameMoveReview(SQLModel, table=True):
    """Immutable fast-pass inputs, identified by occurrence rather than FEN."""

    __table_args__ = (UniqueConstraint("game_id", "ply", name="uq_game_review_ply"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    game_id: UUID = Field(foreign_key="game.id", index=True)
    ply: int
    source_position_id: UUID = Field(foreign_key="position.id")
    reached_position_id: UUID = Field(foreign_key="position.id")
    before_analysis_id: UUID = Field(foreign_key="engineanalysis.id")
    after_analysis_id: UUID = Field(foreign_key="engineanalysis.id")
    move_uci: str
    san: str
    mover: str
    before_probability: float | None = None
    after_probability: float | None = None
    before_terminal: str | None = None
    after_terminal: str | None = None
