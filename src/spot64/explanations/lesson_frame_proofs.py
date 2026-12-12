"""In-memory lesson frame witnesses; existing saved sentence evidence is unchanged."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self

import chess
from pydantic import BaseModel, ConfigDict, model_validator

from spot64.explanations.sentence_evidence import SentenceEvidence, SentenceProof


class SentencePremise(BaseModel):
    """One source and moment behind a sentence, relative to the lesson's origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    moment: str
    moves: tuple[str, ...] = ()


class LessonFrameEvidence(SentenceEvidence):
    """A usual display proof plus all premises (not a fabricated composite line)."""

    schema_version: Literal["lesson-frame-proof/2"] = "lesson-frame-proof/2"
    premises: tuple[SentencePremise, ...]

    @model_validator(mode="after")
    def validate_premises(self) -> Self:
        if not self.premises or self.kind not in ("line", "fact"):
            raise ValueError("Frame evidence needs at least one factual premise")
        primary = tuple(self.moves)
        if not any(premise.moves == primary for premise in self.premises):
            raise ValueError("The display proof must be one of the premises")
        for prefix in {premise.moves for premise in self.premises} - {primary, ()}:
            if self.origin_fen is None:
                raise ValueError("Replaying a premise requires the lesson origin")
            board = chess.Board(self.origin_fen)
            for uci in prefix:
                if not board.push_uci(uci):
                    raise ValueError("Null moves cannot be replayed")
        return self


@dataclass(frozen=True)
class LessonFrameProof(SentenceProof):
    """A frame's proof before projection into display evidence."""

    premises: tuple[SentencePremise, ...] = ()

    def evidence(self, fen: str, line: Sequence[str]) -> SentenceEvidence:
        if self.through == "advice":
            return SentenceEvidence.advice(self.text)
        if self.through is None or not 0 <= self.through <= len(line):
            raise ValueError("A frame's display proof must be a prefix of its claim line")
        if any(tuple(line[: len(p.moves)]) != p.moves for p in self.premises):
            raise ValueError("A frame's premises must share one replay")
        display = line[: self.through]
        return LessonFrameEvidence(
            text=self.text,
            kind="line" if display else "fact",
            detail=self.detail or (None if display else self.text),
            origin_fen=fen if display else None,
            moves=list(display),
            premises=self.premises,
        )
