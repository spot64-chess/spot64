"""A display sentence and only the proof that supports it."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self

import chess
from chess_lesson_spec import ExplanationClaim
from pydantic import BaseModel, ConfigDict, Field, model_validator


class SentenceEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    kind: Literal["line", "fact", "advice", "unavailable"]
    detail: str | None = None
    # The position a line replays from, or the one a fact describes.
    origin_fen: str | None = None
    moves: list[str]
    # Squares a fact marks on its position, or that a line's sentence names besides its moves.
    squares: list[str] = Field(default_factory=list)
    # Every line and fact behind the sentence, when it has more than its own proof.
    premises: list["SentenceEvidence"] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_premises(self) -> Self:
        if not self.premises:
            return self
        if self.kind not in ("line", "fact"):
            raise ValueError("Only line and fact evidence have premises")
        if len(self.premises) < 2:
            raise ValueError("A sentence whose own proof is its only premise lists none")
        for premise in self.premises:
            if premise.kind not in ("line", "fact") or premise.premises:
                raise ValueError("A premise is one line or one fact")
            if premise.origin_fen != self.origin_fen:
                raise ValueError("Premises start from the sentence's position")
        if not any(premise.moves == self.moves for premise in self.premises):
            raise ValueError("The sentence's own proof must be one of its premises")
        return self

    @model_validator(mode="after")
    def validate_proof(self) -> Self:
        if self.kind != "line" and self.moves:
            raise ValueError("Only line evidence can carry a replay")
        if self.squares and self.kind not in ("line", "fact"):
            raise ValueError("Only line and fact evidence can mark squares")
        for square in self.squares:
            chess.parse_square(square)
        if self.kind in ("advice", "unavailable"):
            if self.origin_fen is not None or self.detail is not None:
                raise ValueError("Advice and unavailable evidence cannot carry proof")
            return self
        if self.origin_fen is None:
            raise ValueError("Line and fact evidence require the position they describe")
        board = chess.Board(self.origin_fen)
        if self.kind == "fact":
            if not self.detail:
                raise ValueError("Fact evidence must name the fact")
            return self
        if not self.moves:
            raise ValueError("Line evidence requires at least one move")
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
    # Squares a root fact marks on its position.
    squares: tuple[str, ...] = ()

    def evidence(self, fen: str, line: Sequence[str]) -> SentenceEvidence:
        if self.through == "advice":
            return SentenceEvidence.advice(self.text)
        if self.through is None:
            return SentenceEvidence(text=self.text, kind="unavailable", moves=[])
        if self.through == 0:
            return SentenceEvidence(
                text=self.text,
                kind="fact",
                detail=self.detail or self.text,
                origin_fen=fen,
                moves=[],
                squares=list(self.squares),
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
