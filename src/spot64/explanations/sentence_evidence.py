"""A display sentence and only the proof that supports it."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self

import chess
from chess_lesson_spec import ExplanationClaim
from pydantic import BaseModel, ConfigDict, model_validator


class SentenceEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    kind: Literal["line", "fact", "advice", "unavailable"]
    detail: str | None = None
    origin_fen: str | None = None
    moves: list[str]

    @model_validator(mode="after")
    def validate_proof(self) -> Self:
        if self.kind != "line":
            if self.moves or self.origin_fen is not None:
                raise ValueError("Only line evidence can carry a replay")
            if self.kind == "fact" and not self.detail:
                raise ValueError("Fact evidence must name the fact")
            if self.kind in ("advice", "unavailable") and self.detail is not None:
                raise ValueError("Advice and unavailable evidence cannot carry proof")
            return self
        if self.origin_fen is None or not self.moves:
            raise ValueError("Line evidence requires an origin and at least one move")
        board = chess.Board(self.origin_fen)
        san = []
        for uci in self.moves:
            move = board.parse_uci(uci)
            if not move:
                raise ValueError("Null moves cannot be replayed")
            if self.detail is None:
                san.append(board.san(move))
            board.push(move)
        if self.detail is None:
            object.__setattr__(self, "detail", " ".join(san))
        return self

    @classmethod
    def line(cls, text: str, fen: str, moves: Sequence[str], *, detail: str | None = None) -> Self:
        return cls(text=text, kind="line", detail=detail, origin_fen=fen, moves=list(moves))

    @classmethod
    def advice(cls, text: str) -> Self:
        return cls(text=text, kind="advice", moves=[])


def joined_sentence_text(sentences: Sequence[SentenceEvidence]) -> str:
    return " ".join(sentence.text for sentence in sentences)


@dataclass(frozen=True)
class SentenceProof:
    """The producer's witness within its claim: zero plies means a root fact."""

    text: str
    through: int | Literal["advice"] | None
    detail: str | None = None

    def evidence(self, fen: str, line: Sequence[str]) -> SentenceEvidence:
        if self.through == "advice":
            return SentenceEvidence.advice(self.text)
        if self.through is None:
            return SentenceEvidence(text=self.text, kind="unavailable", moves=[])
        if self.through == 0:
            return SentenceEvidence(
                text=self.text, kind="fact", detail=self.detail or self.text, moves=[]
            )
        if not 0 < self.through <= len(line):
            raise ValueError(f"Witness of {self.through} plies is outside a {len(line)}-ply line")
        return SentenceEvidence.line(self.text, fen, line[: self.through], detail=self.detail)


@dataclass(frozen=True)
class SentenceClaim:
    """Keep the proof beside the existing claim, without changing LessonSpec."""

    claim: ExplanationClaim
    proofs: tuple[SentenceProof, ...]

    def __post_init__(self) -> None:
        if " ".join(proof.text for proof in self.proofs) != self.claim.text:
            raise ValueError("Sentence proofs must join to the claim text")

    def evidence(self, fen: str) -> list[SentenceEvidence]:
        return [proof.evidence(fen, self.claim.line) for proof in self.proofs]
