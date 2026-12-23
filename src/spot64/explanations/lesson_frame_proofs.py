"""In-memory lesson frame witnesses; saved lessons keep only the display proof."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from spot64.explanations.sentence_evidence import SentenceEvidence, SentenceProof


class SentencePremise(BaseModel):
    """One source and moment behind a sentence, relative to the lesson's origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    moment: str
    moves: tuple[str, ...] = ()
    # What a premise states, when its label alone does not say it.
    detail: str | None = None
    # An engine score of a position, from whichever search scored it.
    score: bool = False


# Every moment a premise can be taken at, so each has a label; a line to a given
# ply is named by its ply instead (``ply_moment``).
PremiseMoment = Literal[
    "played",
    "best",
    "continuation",
    "before",
    "played_quiet",
    "before_quiet",
    "best_quiet",
    "lesson",
    "material_end",
    "local_exchange",
    "full_reply_material",
    "opponent_mate",
    "mate_check",
]
ScoreMoment = Literal["before", "after", "best"]


def ply_moment(mover: str, ply: int) -> str:
    return f"{mover}:ply:{ply}"


_SCORE_LABELS = {
    "before": "The score before your move",
    "after": "The score after your move",
    "best": "The score after the engine’s preferred move",
}
_LABELS = {
    "played": "Your move",
    "best": "The engine’s preferred move",
    "continuation": "The engine’s line",
    "before": "The position before your move",
    "played_quiet": "The factors after your move",
    "before_quiet": "The factors before your move",
    "best_quiet": "The factors after the engine’s preferred move",
    "lesson": "The diagnosis",
    "material_end": "The material at the end of the line",
    "local_exchange": "The exchange",
    "full_reply_material": "The full reply",
    "opponent_mate": "The mating line",
    "mate_check": "Every defence checked",
}
MATE_CHECK = "mate_check"


def premise_label(premise: SentencePremise) -> str:
    """The plain name of a premise's moment; an unknown moment is an error."""
    if premise.score:
        return _SCORE_LABELS[premise.moment]
    _, _, ply = premise.moment.partition(":ply:")
    if ply:
        return f"The engine’s line to ply {ply}"
    return _LABELS[premise.moment]


_REPLAY_SOURCES = {
    "fast_line": ("fast_analysis_id", 0),
    "fast_pass": ("fast_analysis_id", 0),
    "reply_pass": ("reply_analysis_id", 0),
    "proving_line": ("reply_analysis_id", 0),
    "mating_line": ("reply_analysis_id", 0),
    "mate_source_pass": ("mate_source_analysis_id", 0),
}


def mate_check_premise(line: tuple[str, ...]) -> SentencePremise:
    """What the check of every defence adds to a mating line that starts with the played move."""
    within = len(line) // 2
    detail = (
        "This is checkmate."
        if within == 1
        else f"Every legal defence was checked: checkmate follows within {within} moves."
    )
    return SentencePremise(source=MATE_CHECK, moment=MATE_CHECK, moves=line[:2], detail=detail)


def replay_source(source: str) -> tuple[str, int] | None:
    """The evidence field and zero-based rank of the search a premise reads, if it reads one."""
    known = _REPLAY_SOURCES.get(source)
    if known is not None:
        return known
    field, _, ordinal = source.partition(":rank-")
    return (field, int(ordinal) - 1) if ordinal else None


@dataclass(frozen=True)
class LessonFrameProof(SentenceProof):
    """A frame's proof before projection into display evidence."""

    premises: tuple[SentencePremise, ...] = ()

    def premise_evidence(self, fen: str) -> list[SentenceEvidence]:
        """Each premise as its own line or fact from the lesson's position.

        None when the display proof is the only premise.
        """
        if len(self.premises) < 2:
            return []
        return [
            SentenceEvidence(
                text=premise_label(premise),
                kind="line" if premise.moves else "fact",
                detail=premise.detail
                if premise.moves
                else premise.detail or premise_label(premise),
                origin_fen=fen,
                moves=list(premise.moves),
            )
            for premise in self.premises
        ]

    def evidence(self, fen: str, line: Sequence[str]) -> SentenceEvidence:
        if self.through == "advice":
            return SentenceEvidence.advice(self.text)
        if self.through is None or not 0 <= self.through <= len(line):
            raise ValueError("A frame's display proof must be a prefix of its claim line")
        if not self.premises:
            raise ValueError("Frame evidence needs at least one factual premise")
        if any(tuple(line[: len(p.moves)]) != p.moves for p in self.premises):
            raise ValueError("A frame's premises must share one replay")
        display = line[: self.through]
        return SentenceEvidence(
            text=self.text,
            kind="line" if display else "fact",
            detail=self.detail or (None if display else self.text),
            origin_fen=fen,
            moves=list(display),
            squares=[] if display else list(self.squares),
            premises=self.premise_evidence(fen),
        )
