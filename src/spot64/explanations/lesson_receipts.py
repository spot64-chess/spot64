"""The saved proof of a teaching version: what was shown and which search backs each sentence.

A receipt is written with the lesson and read without the catalogue, so a later
wording change can't alter or lose the evidence of an older lesson.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal, Self

import chess
from chess_lesson_spec import Explanation
from pydantic import BaseModel, ConfigDict, Field, model_validator

from spot64.chess.analysis.forced_mate import MAX_ATTACKING_MOVES
from spot64.chess.analysis.models import explanation_digest
from spot64.explanations.lesson_frame_proofs import (
    MATE_CHECK,
    LessonFrameProof,
    SentencePremise,
    mate_check_premise,
    premise_label,
    replay_source,
)
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.learning.evidence.models import Evidence

if TYPE_CHECKING:
    from spot64.explanations.citations import LineCitation
    from spot64.explanations.lesson_teaching import RenderedTeachingVersion

RECEIPT_KEY = "lesson_teaching_receipt"
# Every receipt format starts with this, so a reader refuses formats it does not know.
_DIGEST_PREFIX = "teaching-"
_PLAYED = "played_move"


class _SavedSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # The evidence field that names the search, its ID then, and the zero-based rank.
    field: str
    analysis_id: str = Field(min_length=1)
    rank: int = Field(strict=True, ge=0)


class _SavedPremise(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # None for the move played in the game and for the check of every defence.
    search: _SavedSearch | None
    premise: SentencePremise

    @model_validator(mode="after")
    def _validate_premise(self) -> Self:
        if (self.search is None) != (self.premise.source in (_PLAYED, MATE_CHECK)):
            raise ValueError("Only the played move and the mate check have no search")
        try:
            premise_label(self.premise)
        except KeyError as error:
            raise ValueError("Unknown premise moment") from error
        return self


class _SavedSentence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    # Empty for advice, which claims nothing about the position.
    premises: tuple[_SavedPremise, ...]

    def proof(self) -> LessonFrameProof:
        premises = tuple(saved.premise for saved in self.premises)
        return LessonFrameProof(
            self.text, len(premises[0].moves) if premises else "advice", premises=premises
        )

    def line(self) -> tuple[str, ...]:
        return max((saved.premise.moves for saved in self.premises), key=len, default=())

    def _proves_mate(self, board: chess.Board) -> bool:
        """The search is not repeated here, but its claim must fit the line it was made for."""
        line = self.line()
        checks = [saved.premise for saved in self.premises if saved.premise.source == MATE_CHECK]
        if not checks:
            return True
        if checks != [mate_check_premise(line)] or len(line) % 2:
            return False
        replay = board.copy(stack=False)
        for uci in line:
            replay.push_uci(uci)
        return len(line) <= 2 * MAX_ATTACKING_MOVES and replay.is_checkmate()

    def holds(
        self, evidence: Evidence, verified: Sequence[LineCitation], board: chess.Board
    ) -> bool:
        return self._proves_mate(board) and all(
            _still_holds(saved, evidence, verified, board) for saved in self.premises
        )


class TeachingReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal[1] = 1
    version_id: str
    revision: int = Field(strict=True, ge=1)
    evidence_id: str
    origin_fen: str
    sentences: tuple[_SavedSentence, ...] = Field(min_length=1)


def _receipt_digest(receipt: TeachingReceipt, explanation: Explanation) -> str:
    """Fingerprint the receipt together with the text and lines it was written for."""
    canonical = json.dumps(
        [explanation_digest(explanation), receipt.model_dump(mode="json")],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"{_DIGEST_PREFIX}{receipt.format}:{hashlib.sha256(canonical.encode()).hexdigest()}"


def _search_id(evidence: Evidence, field: str) -> object:
    # The evidence row itself names the focused search.
    own = evidence.engine_analysis_id if field == "focused_analysis_id" else None
    return evidence.payload.get(field, own)


def _saved_premise(premise: SentencePremise, evidence: Evidence) -> _SavedPremise:
    if premise.source in (_PLAYED, MATE_CHECK):
        return _SavedPremise(search=None, premise=premise)
    source = replay_source(premise.source)
    if source is None:
        raise ValueError(f"No saved search supplies {premise.source!r}")
    field, rank = source
    search_id = _search_id(evidence, field)
    if not isinstance(search_id, str) or not search_id:
        raise ValueError(f"The evidence does not name the search in {field}")
    return _SavedPremise(
        search=_SavedSearch(field=field, analysis_id=search_id, rank=rank), premise=premise
    )


def save_teaching_receipt(version: RenderedTeachingVersion, evidence: Evidence) -> str:
    """Add the version's receipt to its evidence; return the lesson's ``explanation_digest``.

    The digest marks the lesson as needing its receipt. Without a match it shows
    its words and no evidence. Raises ``ValueError`` when a sentence has no saved source.
    """
    frames = version.frames
    if any(claim.evidence_ref != evidence.evidence_id for claim in frames.explanation.claims):
        raise ValueError("A receipt belongs to the evidence its claims cite")
    receipt = TeachingReceipt(
        version_id=version.id,
        revision=version.revision,
        evidence_id=evidence.evidence_id,
        origin_fen=frames.origin_fen,
        sentences=tuple(
            _SavedSentence(
                text=proof.text,
                premises=tuple(_saved_premise(premise, evidence) for premise in proof.premises),
            )
            for proof in frames.proofs
        ),
    )
    stored: dict[str, Any] = receipt.model_dump(mode="json")
    if evidence.payload.get(RECEIPT_KEY, stored) != stored:
        raise ValueError("The evidence already has another lesson's receipt")
    # A new dict: SQLAlchemy does not see changes made inside a JSON value.
    evidence.payload = {**evidence.payload, RECEIPT_KEY: stored}
    return _receipt_digest(receipt, frames.explanation)


def needs_teaching_receipt(digest: str | None, evidence: Sequence[Evidence]) -> bool:
    """Either half marks the lesson, so losing one can't pass it to the older reader."""
    return (digest or "").startswith(_DIGEST_PREFIX) or any(
        RECEIPT_KEY in item.payload for item in evidence
    )


def read_teaching_receipt(
    explanation: Explanation,
    digest: str | None,
    evidence: Sequence[Evidence],
    verified: Mapping[str, Sequence[LineCitation]],
    board: chess.Board,
) -> list[SentenceEvidence] | None:
    """Each sentence with its evidence, or None unless every part still checks out.

    ``verified`` holds the lines already checked against this game's saved searches.
    """
    holders = [item for item in evidence if RECEIPT_KEY in item.payload]
    if len(holders) != 1:
        return None
    (item,) = holders
    claims = explanation.claims
    try:
        receipt = TeachingReceipt.model_validate(item.payload[RECEIPT_KEY])
        if (
            digest != _receipt_digest(receipt, explanation)
            or receipt.evidence_id != item.evidence_id
            or receipt.origin_fen != board.fen()
            or [(claim.text, claim.evidence_ref, tuple(claim.line)) for claim in claims]
            != [(saved.text, item.evidence_id, saved.line()) for saved in receipt.sentences]
            or not all(
                sentence.holds(item, verified.get(item.evidence_id, ()), board)
                for sentence in receipt.sentences
            )
        ):
            return None
        return [
            sentence.proof().evidence(receipt.origin_fen, sentence.line())
            for sentence in receipt.sentences
        ]
    except ValueError:
        # Not a receipt this version can read, or its lines don't replay.
        return None


def _still_holds(
    saved: _SavedPremise, evidence: Evidence, verified: Sequence[LineCitation], board: chess.Board
) -> bool:
    moves, search = saved.premise.moves, saved.search
    if search is None:
        # A verified search from this lesson's game also vouches for the move that led to it.
        # A mate check starts with that move too; its line is another premise.
        played = evidence.payload.get(_PLAYED)
        return (
            bool(verified)
            and isinstance(played, str)
            and moves[:1] == (board.parse_san(played).uci(),)
            and (saved.premise.source == MATE_CHECK or len(moves) == 1)
        )
    return _search_id(evidence, search.field) == search.analysis_id and any(
        citation.analysis_id == search.analysis_id
        and citation.analysis_field == search.field
        and citation.rank == search.rank
        and citation.replays(board, moves)
        for citation in verified
    )
