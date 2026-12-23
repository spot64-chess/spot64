"""Bind complete teaching versions to checked lesson evidence, outside the live narrator."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from string import Formatter
from typing import Literal, Self

import chess
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim
from pydantic import BaseModel, ConfigDict, Field, model_validator

from spot64.chess.analysis.forced_mate import (
    DEFAULT_LIMITS,
    MateLimits,
    MateVerdict,
    check_forced_mate,
)
from spot64.explanations.lesson_frame_proofs import LessonFrameProof, mate_check_premise
from spot64.explanations.lesson_frames import (
    TEACHING_GUARDS,
    LessonTeachingFacts,
    RenderedLessonFrames,
    TeachingGuard,
    TeachingWitness,
    build_lesson_teaching_facts,
)
from spot64.learning.evidence.models import Evidence

_VICTIM_BLANKS = frozenset({"victim", "victim_square"})
_REPLY_BLANKS = _VICTIM_BLANKS | {"played", "reply"}
_ALTERNATIVE_BLANKS = _VICTIM_BLANKS | {"alternative", "moving_piece", "destination", "reply"}
_BLANKS = {
    TeachingGuard.PLAYED: frozenset({"played"}),
    TeachingGuard.ADVICE: frozenset(),
    TeachingGuard.HANGING_EXCHANGE: _REPLY_BLANKS,
    TeachingGuard.DIRECT_THREAT: _REPLY_BLANKS,
    TeachingGuard.ALTERNATIVE_CHECK: _ALTERNATIVE_BLANKS,
    TeachingGuard.ALTERNATIVE_CAPTURE: _ALTERNATIVE_BLANKS,
    TeachingGuard.KNIGHT_FORK: _ALTERNATIVE_BLANKS | {"targets", "target_count"},
    # No mate distance: one recorded line does not prove that mate is forced.
    TeachingGuard.MATING_LINE: _REPLY_BLANKS,
    # An upper bound. The check does not rule out a shorter mate.
    TeachingGuard.FORCED_MATE: _REPLY_BLANKS | {"mate_within"},
}


class TeachingSentence(BaseModel):
    """An authored sentence with an explicit guard and names drawn from that guard only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    guard: TeachingGuard
    template: str

    @cached_property
    def blanks(self) -> frozenset[str]:
        names: set[str] = set()
        for literal, name, spec, conversion in Formatter().parse(self.template):
            if "{" in literal or "}" in literal:
                raise ValueError("Teaching templates may not contain literal braces")
            if name is not None:
                if name not in _BLANKS[self.guard] or spec or conversion is not None:
                    raise ValueError(f"Invalid teaching blank {name!r} for {self.guard}")
                names.add(name)
        return frozenset(names)

    @model_validator(mode="after")
    def _validate_template(self) -> Self:
        if self.template.strip() != self.template or len(self.template.splitlines()) != 1:
            raise ValueError(
                "A teaching sentence needs one nonempty line without surrounding space"
            )
        # Parse at catalogue admission, not on a player's first matching lesson.
        if not self.blanks and self.guard != TeachingGuard.ADVICE:
            raise ValueError("A factual teaching sentence needs a checked blank")
        return self


class TeachingVersion(BaseModel):
    """One immutable revision, selected and rendered as a whole."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    revision: int = Field(strict=True, ge=1)
    diagnosis: str
    tier: Literal["full", "short"]
    sentences: tuple[TeachingSentence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_guards(self) -> Self:
        lead = TEACHING_GUARDS.get(self.diagnosis)
        guards = {sentence.guard for sentence in self.sentences}
        own = {lead, TeachingGuard.FORCED_MATE} if lead == TeachingGuard.MATING_LINE else {lead}
        if (
            lead is None
            or not guards & own
            or guards
            - own
            - {
                TeachingGuard.PLAYED,
                TeachingGuard.ADVICE,
            }
        ):
            raise ValueError("A teaching version needs its own diagnosis guard and no other kind")
        return self


@dataclass(frozen=True)
class RenderedTeachingVersion:
    id: str
    revision: int
    frames: RenderedLessonFrames


@dataclass(frozen=True)
class LessonTeachingOptions:
    # Today's checked wording, shown when no version binds. It needs no receipt.
    fallback: RenderedLessonFrames
    # The version to show without a model's choice, one of ``versions``.
    chosen: RenderedTeachingVersion | None = None
    versions: tuple[RenderedTeachingVersion, ...] = ()

    @property
    def default(self) -> RenderedLessonFrames:
        return self.fallback if self.chosen is None else self.chosen.frames


def _forced_mate_witness(
    line_witness: TeachingWitness, before: chess.Board, limits: MateLimits
) -> TeachingWitness | None:
    """Turn a mating line into a forced mate, if every legal defence ends the same way."""
    mating = line_witness.premises[0]
    played, *line = mating.moves
    within = len(mating.moves) // 2
    reached = before.copy()
    reached.push_uci(played)
    if check_forced_mate(reached, line, within, limits=limits) != MateVerdict.PROVED:
        return None
    return TeachingWitness(
        {**line_witness.blanks, "mate_within": str(within)},
        (mating, mate_check_premise(mating.moves)),
    )


def _bind_version(
    version: TeachingVersion, facts: LessonTeachingFacts, fen: str
) -> RenderedTeachingVersion | None:
    claims: list[ExplanationClaim] = []
    proofs: list[LessonFrameProof] = []
    for sentence in version.sentences:
        if sentence.guard == TeachingGuard.ADVICE:
            text = sentence.template
            proof = LessonFrameProof(text, "advice")
            line: tuple[str, ...] = ()
        else:
            witness = facts.witnesses.get(sentence.guard)
            if witness is None or not sentence.blanks <= witness.blanks.keys():
                return None
            text = sentence.template.format_map(witness.blanks)
            premises = witness.premises
            if witness.reply_premise is not None and "reply" in sentence.blanks:
                premises += (witness.reply_premise,)
            proof = LessonFrameProof(text, len(premises[0].moves), premises=premises)
            line = max((p.moves for p in premises), key=len)
        claims.append(
            ExplanationClaim(
                text=text, evidence_ref=facts.evidence_id, line=line, disclosure_level=1
            )
        )
        proofs.append(proof)
    explanation = Explanation(text=" ".join(claim.text for claim in claims), claims=claims)
    return RenderedTeachingVersion(
        version.id, version.revision, RenderedLessonFrames(explanation, tuple(proofs), fen)
    )


def lesson_teaching_options(
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    fen: str,
    versions: Sequence[TeachingVersion],
    *,
    lesson_key: str,
    game: chess.Board | None = None,
    mate_limits: MateLimits = DEFAULT_LIMITS,
) -> LessonTeachingOptions | None:
    """Choose only whole eligible versions; return checked fallback if none bind.

    `versions` is a caller-supplied catalogue, not model output. The live narrator
    does not call this path. `None` means that even the played-move fact could not
    be grounded for this diagnosis. A mating line is not a forced-mate guard.

    ``game`` is the lesson's position with the moves that led to it, for repetition
    draws. A version that claims a forced mate runs a search of up to
    ``mate_limits``, so call this when preparing a lesson, never when showing one.
    """
    if len({version.id for version in versions}) != len(versions):
        raise ValueError("A teaching catalogue must have unique active version IDs")
    facts = build_lesson_teaching_facts(diagnosis, evidence, fen)
    if facts is None:
        return None
    matching = [version for version in versions if version.diagnosis == diagnosis.primary]
    before = chess.Board(fen) if game is None else game
    if (
        any(s.guard == TeachingGuard.FORCED_MATE for v in matching for s in v.sentences)
        and before.fen() == chess.Board(fen).fen()
        and (line := facts.witnesses.get(TeachingGuard.MATING_LINE)) is not None
        and (forced := _forced_mate_witness(line, before, mate_limits)) is not None
    ):
        facts = replace(facts, witnesses={**facts.witnesses, TeachingGuard.FORCED_MATE: forced})
    for tier in ("full", "short"):
        eligible = [
            rendered
            for version in matching
            if version.tier == tier and (rendered := _bind_version(version, facts, fen)) is not None
        ]
        if eligible:
            eligible.sort(key=lambda version: version.id)
            index = 0
            if len(eligible) > 1:
                number = int.from_bytes(hashlib.sha256(lesson_key.encode()).digest()[:8], "big")
                index = number % len(eligible)
            return LessonTeachingOptions(facts.fallback, eligible[index], tuple(eligible))
    return LessonTeachingOptions(facts.fallback)
