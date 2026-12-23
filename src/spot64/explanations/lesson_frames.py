"""Choose complete lesson sentences, never provider-written prose or proof.

The catalogue binds checked narrator facts, replayed detector facts, or fixed
advice. The legacy free-prose validator is not the authority for these sentences.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from itertools import islice, zip_longest

import chess
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim

from spot64.explanations.citations import LineCitation, lesson_citations
from spot64.explanations.fact_sheet import (
    LessonFactSheet,
    LessonLine,
    SheetMove,
    available,
    fact_sheet_from_lesson,
    trimmed_sheets,
)
from spot64.explanations.factor_facts import MeasuredPoint
from spot64.explanations.facts import (
    MAX_LINE_PLIES,
    EvidenceFacts,
    Unavailable,
    build_narrator_facts,
)
from spot64.explanations.lesson_frame_proofs import (
    LessonFrameProof,
    PremiseMoment,
    ScoreMoment,
    SentencePremise,
    ply_moment,
)
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.explanations.slots import (
    evaluation_value,
    factor_point_prefixes,
    factor_value,
    move_event_slots,
    piece_phrase,
)
from spot64.explanations.validator import GroundedExplanationValidationError
from spot64.learning.evidence.composer import (
    allowed_mate_line,
    hanging_piece_proof,
    knight_fork_targets,
)
from spot64.learning.evidence.models import Evidence

logger = logging.getLogger(__name__)

DEFAULT_FRAME_LIMIT = 12
_HANGING = "board_awareness.hanging_piece"
_CHECK = "threat_processing.missed_check"
_CAPTURE = "threat_processing.missed_capture"
_THREAT = "threat_processing.missed_direct_threat"
_FORK = "tactics.fork.knight"
_MATE = "threat_processing.allowed_mate"
_DIAGNOSIS_LABELS = {
    _HANGING: "a hanging piece",
    _CHECK: "a missed check",
    _CAPTURE: "a missed capture",
    _THREAT: "a missed direct threat",
    _FORK: "a missed knight fork",
    _MATE: "an allowed mate",
}


@dataclass(frozen=True)
class _Context:
    sheet: LessonFactSheet
    evidence: Evidence
    item: EvidenceFacts
    board: chess.Board
    played: SheetMove
    best: SheetMove | None
    lines: tuple[LessonLine, ...]
    legacy_factor_wording: bool

    def pv(self, field: str, *, reply: bool = False) -> tuple[str, ...]:
        """The exact stored PV, not its merged display line or another search's PV."""
        raw = self.evidence.payload.get(field)
        if not isinstance(raw, list) or not raw or not all(isinstance(m, str) for m in raw):
            return ()
        return (self.played.uci, *raw) if reply else tuple(raw)

    def captured(self, role: str, move: SheetMove) -> bool:
        victim = move.captures
        return victim is not None and any(
            piece.role == role
            and (piece.square, piece.piece, piece.colour)
            == (victim.square, victim.piece, victim.colour)
            for piece in self.item.pieces
        )

    def move_at(self, prefix: tuple[str, ...]) -> SheetMove | None:
        return next(
            (
                line.moves[len(prefix) - 1]
                for line in self.lines
                if line.uci[: len(prefix)] == prefix
            ),
            None,
        )

    @cached_property
    def engine_lines(self) -> tuple[_Line, ...]:
        return tuple(_engine_lines(self))


@dataclass(frozen=True)
class _Binding:
    words: tuple[str, ...] = ()
    # The first premise is also the display proof in the v1 LessonSpec claim.
    premises: tuple[SentencePremise, ...] = ()


@dataclass(frozen=True)
class _Frame:
    code: str
    role: str
    template: str
    bind: Callable[[_Context], Iterable[_Binding]]


@dataclass(frozen=True)
class LessonFrameOffer:
    id: int
    code: str
    role: str
    claim: ExplanationClaim
    proof: LessonFrameProof
    # The fact-sheet IDs the sentence states (``fact_sheet.fact_ids``); none for advice.
    fact_ids: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return self.claim.text

    def replays(self, verified: Sequence[LineCitation], board: chess.Board) -> bool:
        """Disambiguate ranked search prefixes using the frame's known sources."""
        if self.role in {"factor_change", "factor_contribution"}:
            # Factor values describe the board, not the rank or score of a search.
            return any(citation.replays(board, self.claim.line) for citation in verified)
        for premise in self.proof.premises:
            source = _REPLAY_SOURCES.get(premise.source)
            if source is None:
                field, _, ordinal = premise.source.partition(":rank-")
                if not ordinal:
                    return False
                source = (field, int(ordinal) - 1)
            field, rank = source
            if not any(
                citation.analysis_field == field
                and citation.rank == rank
                and citation.replays(board, premise.moves)
                for citation in verified
            ):
                return False
        return bool(self.claim.line)


_REPLAY_SOURCES = {
    "fast_line": ("fast_analysis_id", 0),
    "fast_pass": ("fast_analysis_id", 0),
    "reply_pass": ("reply_analysis_id", 0),
    "proving_line": ("reply_analysis_id", 0),
    "mating_line": ("reply_analysis_id", 0),
    "mate_source_pass": ("mate_source_analysis_id", 0),
}


@dataclass(frozen=True)
class LessonFrameOffers:
    origin_fen: str
    frames: tuple[LessonFrameOffer, ...] = ()
    openers: tuple[LessonFrameOffer, ...] = ()
    factor_pairs: tuple[tuple[int, int], ...] = ()

    @property
    def detector_lead_id(self) -> int | None:
        return next((frame.id for frame in self.frames if frame.role == "detector_lead"), None)


@dataclass(frozen=True)
class RenderedLessonFrames:
    explanation: Explanation
    proofs: tuple[LessonFrameProof, ...]
    origin_fen: str

    def evidence(self) -> list[SentenceEvidence]:
        return [
            proof.evidence(self.origin_fen, claim.line)
            for claim, proof in zip(self.explanation.claims, self.proofs, strict=True)
        ]


def _premise(source: str, moment: PremiseMoment, moves: tuple[str, ...] = ()) -> SentencePremise:
    return SentencePremise(source=source, moment=moment, moves=moves)


def _score_premise(
    source: str, moment: ScoreMoment, moves: tuple[str, ...], detail: str
) -> SentencePremise:
    """The only way to name a score moment, so its label is always looked up as a score's."""
    return SentencePremise(source=source, moment=moment, moves=moves, detail=detail, score=True)


def _ply_premise(source: str, mover: str, ply: int, moves: tuple[str, ...]) -> SentencePremise:
    return SentencePremise(source=source, moment=ply_moment(mover, ply), moves=moves)


def _played(c: _Context) -> SentencePremise:
    return _premise("played_move", "played", (c.played.uci,))


def _best(best: SheetMove) -> SentencePremise:
    return _premise("fast_line", "best", (best.uci,))


def _played_move(c: _Context) -> Iterator[_Binding]:
    yield _Binding((c.played.san,), (_played(c),))


def _preferred(c: _Context) -> Iterator[_Binding]:
    if c.best is not None:
        yield _Binding((c.best.san,), (_best(c.best),))


def _root_events(c: _Context, *, best: bool, only: str | None = None) -> Iterator[_Binding]:
    move = c.best if best else c.played
    if move is None:
        return
    proof = _best(move) if best else _played(c)
    for slot in move_event_slots(proof.moment, move, proof.moves):
        if only is None or slot.name.partition(":")[0] == only:
            yield _Binding((slot.value,), (proof,))


@dataclass(frozen=True)
class _Line:
    source: str
    uci: tuple[str, ...]
    moves: tuple[SheetMove, ...]


def _engine_lines(c: _Context) -> Iterator[_Line]:
    # The mating and reply lines take precedence over a coincident focused line.
    # Use an exact excerpt of each source PV, never extend it with a merged line.
    seen = set()
    sources = [
        ("mating_line", c.pv("mating_line", reply=c.item.tactic == "allowed_mate")),
        ("proving_line", c.pv("proving_line", reply=True)),
        ("fast_line", c.pv("fast_line")),
    ]
    sources.extend(
        (f"{s.analysis_field}:rank-{s.rank + 1}", s.lead_in + s.pv)
        for s in lesson_citations(c.evidence, c.board)
        if s.rank is not None
    )
    for source, stored in sources:
        pv = stored[:MAX_LINE_PLIES]
        if not pv or pv in seen:
            continue
        for line in c.lines:
            if line.uci[: len(pv)] == pv:
                seen.add(pv)
                yield _Line(source, pv, line.moves[: len(pv)])
                break


def _continuations(c: _Context, *, after_played: bool) -> Iterator[_Binding]:
    for line in c.engine_lines:
        if (line.uci[0] == c.played.uci) != after_played:
            continue
        if after_played and len(line.moves) < 2:
            continue
        words = (c.played.san, line.moves[1].san) if after_played else (line.moves[0].san,)
        yield _Binding(words, (_premise(line.source, "continuation", line.uci),))


def _later_events(c: _Context, *, after_played: bool) -> Iterator[_Binding]:
    seen = set()
    for line in c.engine_lines:
        if (line.uci[0] == c.played.uci) != after_played:
            continue
        first = line.moves[0].san
        for move in line.moves[1:]:
            prefix = line.uci[: move.ply]
            if prefix in seen:
                continue
            seen.add(prefix)
            for slot in move_event_slots("ply", move, prefix):
                yield _Binding(
                    (first, slot.value),
                    (_ply_premise(line.source, move.mover, move.ply, prefix),),
                )


_SCORE_WHEN: dict[ScoreMoment, str] = {
    "before": "before your move",
    "after": "after your move",
    "best": "after the engine’s preferred move",
}


def _score(c: _Context, moment: ScoreMoment) -> tuple[str, SentencePremise] | None:
    position = c.sheet.position
    prefix: tuple[str, ...]
    if moment == "best":
        if c.best is None:
            return None
        score, prefix = position.best_move_evaluation, (c.best.uci,)
    elif moment == "after":
        score, prefix = position.evaluation_after, (c.played.uci,)
    else:
        score, prefix = position.evaluation_before, ()
    if isinstance(score, Unavailable):
        return None
    value = evaluation_value(score, side="you", other="your opponent")
    if value is None or moment == "best" and score.source != "fast_pass":
        return None
    # A score premise states its value, whichever search scored the position.
    detail = f"The engine’s score {_SCORE_WHEN[moment]}: {value}."
    return value, _score_premise(score.source, moment, prefix, detail)


def _score_at(c: _Context, moment: ScoreMoment) -> Iterator[_Binding]:
    score = _score(c, moment)
    if score is not None:
        value, premise = score
        move = c.best if moment == "best" else c.played if moment == "after" else None
        yield _Binding((move.san, value) if move is not None else (value,), (premise,))


def _score_change(c: _Context) -> Iterator[_Binding]:
    before = _score(c, "before")
    after = _score(c, "after")
    if before and after and before[0] != after[0]:
        yield _Binding((before[0], after[0], c.played.san), (after[1], before[1]))


def _factor(c: _Context) -> Iterator[_Binding]:
    factors = available(c.sheet.factors)
    if factors is None:
        return
    points = factor_point_prefixes(factors)
    played = points.get("played")
    if not played or played[0] != c.played.uci or points.get("before") != ():
        return

    # Only compare the quiet endpoint with the root on that same replay.
    lead = (
        "after your move, "
        if len(played) == 1
        else f"at ply {len(played)} of the continuation starting with {c.played.san}, "
    )
    for change in factors.changes:
        if change.compared_with == "before":
            if c.legacy_factor_wording:
                direction = "rose" if change.change_pawns > 0 else "fell"
                amount = abs(change.change_pawns)
                text = f"{lead}{change.name} {direction} by {amount:.2f} pawns for you"
            else:
                text = factor_value(change, "you", "", lead)
            yield _Binding(
                (text[0].upper() + text[1:],),
                (
                    _premise(factors.source, "played_quiet", played),
                    _premise(factors.source, "before_quiet"),
                ),
            )


type _FactorSentence = tuple[str, SentencePremise]


def _factor_pairs(
    c: _Context, measurements: Sequence[MeasuredPoint]
) -> Iterator[tuple[_FactorSentence, _FactorSentence]]:
    factors = available(c.sheet.factors)
    if factors is None or c.best is None:
        return
    played = next((m for m in measurements if m.point.point == "played"), None)
    best = next((m for m in measurements if m.point.point == "best"), None)
    if played is None or played.values is None or best is None or best.values is None:
        return
    played_line, best_line = played.point.uci, best.point.uci
    if played_line[:1] != (c.played.uci,) or best_line[:1] != (c.best.uci,):
        return
    played_end, best_end = c.move_at(played_line), c.move_at(best_line)
    if played_end is None or best_end is None:
        return

    played_at = (
        f"After you played {c.played.san}"
        if len(played_line) == 1
        else (
            f"After {played_end.san} (ply {len(played_line)} "
            f"of the line starting with your move {c.played.san})"
        )
    )
    best_at = (
        f"After {c.best.san} in the engine’s alternative"
        if len(best_line) == 1
        else (
            f"After {best_end.san} (ply {len(best_line)} "
            f"of the engine’s line starting with {c.best.san})"
        )
    )
    played_proof = _premise(factors.source, "played_quiet", played_line)
    best_proof = _premise(factors.source, "best_quiet", best_line)
    for change in factors.changes:
        if change.compared_with == "best":
            key = change.kind, change.guide_name
            if c.legacy_factor_wording:
                label, units = f"the {change.name} contribution is", "pawns from your side"
            else:
                label, units = f"your score for {change.display_name} is", "pawns"
            yield (
                (f"{played_at}, {label} {played.values[key]:+.2f} {units}.", played_proof),
                (f"{best_at}, {label} {best.values[key]:+.2f} {units}.", best_proof),
            )


def _label(c: _Context) -> Iterator[_Binding]:
    yield _Binding(
        (_DIAGNOSIS_LABELS[c.sheet.position.mistake_class.code],),
        (_premise("diagnosis", "lesson"),),
    )


def _material(c: _Context) -> Iterator[_Binding]:
    code = c.sheet.position.mistake_class.code
    if code == _CAPTURE and c.item.tactic == "capture" and c.best is not None:
        field, reply = "fast_line", False
    elif (code, c.item.tactic) in {
        (_HANGING, "hanging_piece_lost"),
        (_THREAT, "missed_direct_threat"),
    }:
        field, reply = "proving_line", True
    else:
        return
    pv = c.pv(field, reply=reply)
    # A material result needs the entire source line, not a bounded excerpt.
    end = c.move_at(pv) if pv else None
    if end is None:
        return
    start = c.sheet.position.material.learner_advantage
    finish = end.material_after.learner_advantage
    gain = finish - start
    # The detector prices a reply from the opponent's turn, after the played
    # move. Check that measurement at its own root, then state the full swing.
    source_gain = c.played.material_after.learner_advantage - finish if reply else gain
    if gain and source_gain and source_gain == c.item.material_gain:
        beneficiary = "your" if gain > 0 else "your opponent’s"
        branch = "your move and the engine’s reply line" if reply else "the engine’s preferred line"
        points = abs(gain)
        yield _Binding(
            (branch, str(points), "" if points == 1 else "s", beneficiary),
            (_premise(field, "material_end", pv),),
        )


def _hanging(c: _Context) -> Iterator[_Binding]:
    if c.item.tactic != "hanging_piece_lost":
        return
    pv = c.pv("proving_line", reply=True)
    reply = c.move_at(pv[:2]) if len(pv) >= 2 else None
    if reply is None or reply.mover != "opponent" or not c.captured("hanging_piece", reply):
        return
    after = c.board.copy(stack=False)
    after.push_uci(c.played.uci)
    if hanging_piece_proof(after, c.board.turn, list(pv[1:])) is None or reply.captures is None:
        return
    target = chess.Move.from_uci(reply.uci).to_square
    exchange_end = 1
    for uci in pv[1:]:
        move = chess.Move.from_uci(uci)
        if move.to_square != target or not after.is_capture(move):
            break
        after.push(move)
        exchange_end += 1
    yield _Binding(
        (c.played.san, piece_phrase(reply.captures)),
        (
            _premise("proving_line", "local_exchange", pv[:exchange_end]),
            _premise("proving_line", "full_reply_material", pv),
        ),
    )


def _missed_check(c: _Context) -> Iterator[_Binding]:
    if (
        c.best is not None
        and c.item.tactic == "check"
        and c.evidence.payload.get("best_move") == c.best.uci
    ):
        yield from _root_events(c, best=True, only="mate" if c.best.checkmate else "check")


def _missed_capture(c: _Context) -> Iterator[_Binding]:
    if (
        c.best is not None
        and c.item.tactic == "capture"
        and c.evidence.payload.get("best_move") == c.best.uci
        and c.captured("captured_piece", c.best)
    ):
        yield from _root_events(c, best=True, only="capture")


def _direct_threat(c: _Context) -> Iterator[_Binding]:
    if c.item.tactic != "missed_direct_threat":
        return
    pv = c.pv("proving_line", reply=True)
    reply = c.move_at(pv[:2]) if len(pv) >= 2 else None
    if (
        reply is not None
        and reply.mover == "opponent"
        and reply.captures is not None
        and c.evidence.payload.get("threat_move") == reply.uci
        and c.captured("threatened_piece", reply)
    ):
        yield _Binding(
            (c.played.san, reply.san, piece_phrase(reply.captures)),
            (_ply_premise("proving_line", "opponent", 2, pv[:2]),),
        )


def _fork(c: _Context) -> Iterator[_Binding]:
    if (
        c.item.tactic != "knight_fork"
        or c.best is None
        or c.evidence.payload.get("best_move") != c.best.uci
    ):
        return
    move = chess.Move.from_uci(c.best.uci)
    square = chess.square_name(move.to_square)
    if c.evidence.payload.get("fork_square") != square:
        return
    targets = knight_fork_targets(c.board, move)
    stored = c.evidence.payload.get("targets")
    if (
        len(targets) >= 2
        and isinstance(stored, list)
        and len(stored) == len(targets)
        and all(target in stored for target in targets)
    ):
        pieces = [piece_phrase(piece) for piece in c.item.pieces if piece.role == "targets"]
        yield _Binding(
            (c.best.san, square, " and ".join((", ".join(pieces[:-1]), pieces[-1]))),
            (_best(c.best),),
        )


def _tactic(c: _Context) -> Iterator[_Binding]:
    if c.sheet.position.mistake_class.code == _FORK:
        for binding in _fork(c):
            yield _Binding(("knight fork",), binding.premises)


def _mate(c: _Context) -> Iterator[_Binding]:
    pv = c.pv("mating_line", reply=True)
    if not pv or type(c.item.mate_in) is not int:
        return
    after = c.board.copy(stack=False)
    after.push_uci(c.played.uci)
    proving = c.pv("proving_line", reply=True)
    if (
        c.evidence.payload.get("after_fen") == after.fen()
        and allowed_mate_line(c.evidence.payload) is not None
        and c.evidence.payload.get("reply_score_mate") == c.item.mate_in
        and (not proving or proving[: len(pv)] == pv)
    ):
        yield _Binding(
            (c.played.san, str(c.item.mate_in)),
            (
                _premise("mating_line", "opponent_mate", pv),
                _premise("mate_source_pass", "before"),
            ),
        )


def _advice(_: _Context) -> tuple[_Binding, ...]:
    return (_Binding(),)


_BEST_EVENT = "In the engine’s alternative, {}."
_LEADS = {
    _HANGING: _Frame(
        "D1",
        "detector_lead",
        "In the engine’s reply line after {}, your opponent wins {} in the exchange.",
        _hanging,
    ),
    _CHECK: _Frame("D2", "detector_lead", _BEST_EVENT, _missed_check),
    _CAPTURE: _Frame("D3", "detector_lead", _BEST_EVENT, _missed_capture),
    _THREAT: _Frame(
        "D4", "detector_lead", "After {}, the engine’s reply is {}, capturing {}.", _direct_threat
    ),
    _FORK: _Frame(
        "D5",
        "detector_lead",
        "In the engine’s alternative {}, your knight on {} attacks {}.",
        _fork,
    ),
    _MATE: _Frame("D6", "detector_lead", "After {}, your opponent can force mate in {}.", _mate),
}

_CORE_MOVES = (
    _Frame("M1", "played", "You played {}.", _played_move),
    _Frame("M3", "alternative", "The engine preferred {}.", _preferred),
)

# Alternate candidates inside a tier so one branch cannot fill the menu.
_FRAME_TIERS = (
    (
        _Frame("L1", "diagnosis", "This lesson is about {}.", _label),
        _Frame("F1", "factor_change", "{}.", _factor),
    ),
    (
        _Frame("B1", "best_effect", _BEST_EVENT, lambda c: _root_events(c, best=True)),
        _Frame(
            "E1",
            "score_change",
            "From your side, the evaluation went from {} to {} after {}.",
            _score_change,
        ),
        _Frame(
            "E2b",
            "after_score",
            "After {}, the evaluation from your side was {}.",
            lambda c: _score_at(c, "after"),
        ),
        _Frame(
            "E4",
            "best_score",
            "The engine scored its top continuation, starting with {}, at {}.",
            lambda c: _score_at(c, "best"),
        ),
        _Frame("B2", "played_effect", "On your move, {}.", lambda c: _root_events(c, best=False)),
        _Frame(
            "G1",
            "material",
            "Across {}, the material swing is {} point{} in {} favour.",
            _material,
        ),
    ),
    (
        _Frame(
            "R1",
            "later_effect",
            "In one engine line after you played {}, {}.",
            lambda c: _later_events(c, after_played=True),
        ),
        _Frame(
            "R2",
            "continuation",
            "After you played {}, the engine’s line continues with {}.",
            lambda c: _continuations(c, after_played=True),
        ),
        _Frame(
            "R1",
            "later_effect",
            "In one engine line starting with {}, {}.",
            lambda c: _later_events(c, after_played=False),
        ),
        _Frame(
            "R2",
            "continuation",
            "The engine has a continuation beginning with {}.",
            lambda c: _continuations(c, after_played=False),
        ),
    ),
    (
        _Frame(
            "E2a",
            "before_score",
            "Before your move, the evaluation from your side was {}.",
            lambda c: _score_at(c, "before"),
        ),
        _Frame("L2", "tactic", "The engine’s alternative shows a {}.", _tactic),
    ),
)
_OPENERS = (
    _Frame("T1", "advice", "Take a closer look.", _advice),
    _Frame("T2", "advice", "Compare the options.", _advice),
    _Frame("T3", "advice", "Spot the difference.", _advice),
)


def _premise_fact(c: _Context, premise: SentencePremise) -> str:
    """The fact-sheet ID of the fact a premise states."""
    if premise.moment == "played":
        return "played"
    if premise.moment == "best" and premise.source == "fast_line":
        return "best"
    if premise.moment in {"before", "after", "best", "lesson"}:
        # A score of the position, or the mistake class.
        return "position"
    if premise.moment.endswith("_quiet"):
        return "factors"
    # A line premise depends on its line through its last ply; prefer the top line.
    for line in c.lines:
        if line.uci[: len(premise.moves)] == premise.moves:
            return f"{line.line_id}:{len(premise.moves)}"
    # A stored evidence line that no verified line holds.
    return c.item.evidence_id


def _offer(
    c: _Context,
    id_: int,
    code: str,
    role: str,
    text: str,
    premises: tuple[SentencePremise, ...],
) -> LessonFrameOffer:
    primary = premises[0].moves if premises else ()
    line = max((p.moves for p in premises), key=len, default=())
    facts = [_premise_fact(c, premise) for premise in premises]
    if role in {"detector_lead", "tactic"}:
        # The detector's own evidence item gates and words these sentences.
        facts.append(c.item.evidence_id)
    return LessonFrameOffer(
        id_,
        code,
        role,
        ExplanationClaim(text=text, evidence_ref=c.item.evidence_id, line=line, disclosure_level=1),
        LessonFrameProof(text, "advice" if role == "advice" else len(primary), premises=premises),
        tuple(dict.fromkeys(facts)),
    )


def _offers(
    c: _Context, tiers: Iterable[tuple[_Frame, ...]], seen: set[str], *, start: int = 1
) -> Iterator[LessonFrameOffer]:
    next_id = start
    for tier in tiers:
        for bindings in zip_longest(*(iter(frame.bind(c)) for frame in tier)):
            for frame, binding in zip(tier, bindings, strict=True):
                if binding is None or any(len(p.moves) > MAX_LINE_PLIES for p in binding.premises):
                    continue
                text = frame.template.format(*binding.words)
                if text in seen:
                    continue
                seen.add(text)
                yield _offer(c, next_id, frame.code, frame.role, text, binding.premises)
                next_id += 1


def build_lesson_frame_offers(
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    fen: str,
    *,
    limit: int = DEFAULT_FRAME_LIMIT,
    legacy_factor_wording: bool = False,
) -> LessonFrameOffers:
    """Build a lesson menu. Use legacy wording only to verify an already saved claim."""
    if limit < 0:
        raise ValueError("Frame limit cannot be negative")
    source = _frame_source(diagnosis, evidence, fen) if limit else None
    if source is None:
        return LessonFrameOffers(fen)
    return _menu(source, source.sheet, limit, legacy_factor_wording)


def lesson_frame_menus(
    diagnosis: Diagnosis, evidence: Sequence[Evidence], fen: str
) -> Iterator[LessonFrameOffers]:
    """The full menu, then smaller menus, most to least complete.

    First the menus of the trimmed fact sheets (``trimmed_sheets``), then the
    last of them without its lowest-ranked sentences. The detector lead and
    the played and preferred moves come first, so they stay longest.
    """
    source = _frame_source(diagnosis, evidence, fen)
    if source is None:
        yield LessonFrameOffers(fen)
        return
    sheet, menu = source.sheet, LessonFrameOffers(fen)
    for sheet in trimmed_sheets(source.sheet):
        menu = _menu(source, sheet, DEFAULT_FRAME_LIMIT, False)
        yield menu
    for limit in range(len(menu.frames) - 1, 0, -1):
        yield _menu(source, sheet, limit, False)


@dataclass(frozen=True)
class _FrameSource:
    fen: str
    lead: _Frame
    sheet: LessonFactSheet
    evidence: Evidence
    measurements: tuple[MeasuredPoint, ...]


def _frame_source(
    diagnosis: Diagnosis, evidence: Sequence[Evidence], fen: str
) -> _FrameSource | None:
    lead = _LEADS.get(diagnosis.primary)
    if lead is None:
        return None
    measurements: list[MeasuredPoint] = []
    try:
        facts = build_narrator_facts(diagnosis, evidence, fen, factor_measurements=measurements)
    except ValueError as error:
        logger.warning("Lesson frame facts unavailable: %s", error)
        return None
    sheet = fact_sheet_from_lesson(facts)
    item = sheet.evidence[0]
    stored = next(e for e in evidence if e.evidence_id == item.evidence_id)
    return _FrameSource(fen, lead, sheet, stored, tuple(measurements))


def _frame_context(
    source: _FrameSource, sheet: LessonFactSheet, *, legacy_factor_wording: bool = False
) -> _Context:
    position = sheet.position
    best, played = available(position.best_move), position.played_move
    item = sheet.evidence[0]
    lines = tuple(line for line in sheet.lines if line.line_id in item.line_ids)
    if best is not None and (
        best.uci == played.uci
        or not any("fast_line" in line.origins and line.uci[0] == best.uci for line in lines)
    ):
        best = None
    return _Context(
        sheet,
        source.evidence,
        item,
        chess.Board(source.fen),
        played,
        best,
        lines,
        legacy_factor_wording,
    )


def _menu(
    source: _FrameSource, sheet: LessonFactSheet, limit: int, legacy_factor_wording: bool
) -> LessonFrameOffers:
    fen, lead, measurements = source.fen, source.lead, source.measurements
    c = _frame_context(source, sheet, legacy_factor_wording=legacy_factor_wording)
    seen: set[str] = set()
    frames = list(islice(_offers(c, ((lead,), _CORE_MOVES), seen), limit))
    pairs: list[tuple[int, int]] = []
    for played_factor, best_factor in islice(
        _factor_pairs(c, measurements), min(2, (limit - len(frames)) // 2)
    ):
        left, right = len(frames) + 1, len(frames) + 2
        for id_, (text, proof) in zip((left, right), (played_factor, best_factor), strict=True):
            frames.append(_offer(c, id_, "F2", "factor_contribution", text, (proof,)))
            seen.add(text)
        pairs.append((left, right))
    frames.extend(
        islice(_offers(c, _FRAME_TIERS, seen, start=len(frames) + 1), limit - len(frames))
    )
    openers = _OPENERS if any(frame.code == "M3" for frame in frames) else _OPENERS[:1]
    return LessonFrameOffers(
        fen,
        tuple(frames),
        tuple(_offers(c, (openers,), set(), start=len(frames) + 1)),
        tuple(pairs),
    )


class TeachingGuard(StrEnum):
    PLAYED = "played"
    ADVICE = "advice"
    HANGING_EXCHANGE = "hanging_exchange"
    ALTERNATIVE_CHECK = "alternative_check"
    ALTERNATIVE_CAPTURE = "alternative_capture"
    DIRECT_THREAT = "direct_threat"
    KNIGHT_FORK = "knight_fork"
    MATING_LINE = "mating_line"


TEACHING_GUARDS: Mapping[str, TeachingGuard] = {
    _HANGING: TeachingGuard.HANGING_EXCHANGE,
    _CHECK: TeachingGuard.ALTERNATIVE_CHECK,
    _CAPTURE: TeachingGuard.ALTERNATIVE_CAPTURE,
    _THREAT: TeachingGuard.DIRECT_THREAT,
    _FORK: TeachingGuard.KNIGHT_FORK,
    _MATE: TeachingGuard.MATING_LINE,
}


@dataclass(frozen=True)
class TeachingWitness:
    blanks: Mapping[str, str]
    premises: tuple[SentencePremise, ...]
    reply_premise: SentencePremise | None = None


@dataclass(frozen=True)
class LessonTeachingFacts:
    evidence_id: str
    witnesses: Mapping[TeachingGuard, TeachingWitness]
    fallback: RenderedLessonFrames


def _teaching_witness(
    c: _Context, guard: TeachingGuard, binding: _Binding
) -> TeachingWitness | None:
    premises = binding.premises
    if any(len(p.moves) > MAX_LINE_PLIES for p in premises):
        return None
    prefix = premises[0].moves
    move: SheetMove | None
    reply_premise = None
    if guard in {
        TeachingGuard.HANGING_EXCHANGE,
        TeachingGuard.DIRECT_THREAT,
        TeachingGuard.MATING_LINE,
    }:
        reply = c.move_at(prefix[:2])
        if reply is None:
            return None
        blanks = {"played": c.played.san, "reply": reply.san}
        if guard == TeachingGuard.MATING_LINE:
            # Count the attacking moves in this recorded line, not in a proof tree.
            blanks["line_mate_distance"] = str(len(prefix) // 2)
        move = reply
    else:
        move = c.move_at(prefix)
        if move is None:
            return None
        blanks = {
            "alternative": move.san,
            "moving_piece": move.piece,
            "destination": chess.square_name(chess.Move.from_uci(move.uci).to_square),
        }
        if guard == TeachingGuard.KNIGHT_FORK:
            targets = [piece for piece in c.item.pieces if piece.role == "targets"]
            blanks["targets"] = binding.words[2]
            blanks["target_count"] = str(len(targets))
        follow = c.pv("fast_line")[:2]
        if len(follow) == 2 and follow[:1] == prefix and (reply := c.move_at(follow)) is not None:
            blanks["reply"] = reply.san
            reply_premise = _ply_premise("fast_line", "opponent", 2, follow)
    if (victim := move.captures) is not None:
        blanks["victim"] = f"{victim.colour} {victim.piece}"
        blanks["victim_square"] = victim.square
    return TeachingWitness(blanks, premises, reply_premise)


def build_lesson_teaching_facts(
    diagnosis: Diagnosis, evidence: Sequence[Evidence], fen: str
) -> LessonTeachingFacts | None:
    """Reuse the detector's checked branch without changing the live narrator menu."""
    source = _frame_source(diagnosis, evidence, fen)
    if source is None:
        return None
    c = _frame_context(source, source.sheet)
    guard = TEACHING_GUARDS[diagnosis.primary]
    witnesses = {
        TeachingGuard.PLAYED: TeachingWitness({"played": c.played.san}, (_played(c),)),
    }
    fallback = next(_offers(c, ((_CORE_MOVES[0],),), set()))
    if (binding := next(iter(source.lead.bind(c)), None)) is not None:
        witness = _teaching_witness(c, guard, binding)
        if witness is not None:
            witnesses[guard] = witness
            if guard != TeachingGuard.MATING_LINE:
                # Today's mate lead is absolute. A single line cannot back it here.
                text = source.lead.template.format(*binding.words)
                fallback = _offer(c, 1, source.lead.code, source.lead.role, text, binding.premises)
    return LessonTeachingFacts(
        c.item.evidence_id,
        witnesses,
        RenderedLessonFrames(
            Explanation(text=fallback.text, claims=[fallback.claim]), (fallback.proof,), fen
        ),
    )


def render_lesson_frame_choice(choice: object, offers: LessonFrameOffers) -> RenderedLessonFrames:
    """Accept offered IDs in first-occurrence order, using the exact JSON shape."""
    if not isinstance(choice, dict) or choice.keys() != {"frames", "opener"}:
        raise GroundedExplanationValidationError(
            "Expected frames and opener only", reason="unrecognised_claim"
        )
    ids, opener = choice["frames"], choice["opener"]
    if (
        not isinstance(ids, list)
        or not ids
        or any(type(id_) is not int for id_ in ids)
        or (opener is not None and type(opener) is not int)
    ):
        raise GroundedExplanationValidationError(
            "Expected non-empty frame IDs and a nullable opener ID", reason="unrecognised_claim"
        )
    selected_ids = dict.fromkeys(ids)
    by_id = {frame.id: frame for frame in offers.frames}
    openers = {frame.id: frame for frame in offers.openers}
    if any(id_ not in by_id for id_ in selected_ids) or (
        opener is not None and opener not in openers
    ):
        raise GroundedExplanationValidationError(
            "Frame ID was not offered in that role", reason="unsupported_claim"
        )
    lead = offers.detector_lead_id
    if lead is not None and lead not in selected_ids:
        raise GroundedExplanationValidationError(
            "The choice must include the offered detector lead", reason="unsupported_claim"
        )
    if any(
        (left in selected_ids) != (right in selected_ids) for left, right in offers.factor_pairs
    ):
        raise GroundedExplanationValidationError(
            "Choose both sentences in a factor pair, or neither", reason="unsupported_claim"
        )
    selected = [openers[opener]] if opener is not None else []
    selected.extend(by_id[id_] for id_ in selected_ids)
    texts = [frame.text for frame in selected]
    if len(texts) != len(set(texts)):
        raise GroundedExplanationValidationError(
            "Selected sentences must be unique", reason="unsupported_claim"
        )
    return RenderedLessonFrames(
        Explanation(
            text=" ".join(texts),
            claims=[frame.claim for frame in selected],
        ),
        tuple(frame.proof for frame in selected),
        offers.origin_fen,
    )
