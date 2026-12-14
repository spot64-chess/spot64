"""Explain the Analysis Board's engine lines for any position.

The engine and python-chess decide every fact; this module only arranges them.
``scored_legal_lines`` keeps the MultiPV lines whose whole principal variation
replays legally; ``build_board_lines_facts`` turns them into a
:class:`BoardLinesFacts` document (``schemas/board-lines-facts.schema.json``,
regenerate with ``uv run python -m spot64.explanations.board_lines``) holding,
for every line, the per-move facts and what the line wins, loses or
threatens; ``template_board_explanation`` words those facts deterministically.

Each candidate owns one evidence item and its replay. On a board with competing
candidates the provider chooses from verified wording for each item.

Coordinates: every line starts at the board position; "you" and "the learner"
in claim grammar mean the side to move. Evaluations are the engine's MultiPV
scores from the side to move's point of view: a line's score is recorded as the
evaluation after its first move. Later plies, up to ``MAX_LINE_PLIES``, carry
the small per-position searches the endpoint ran within its deadline
(``board_line_positions``, ``line_scores``); a ply no search reached is
``unknown``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import chess
import httpx
from chess_lesson_spec import Explanation, ExplanationClaim
from pydantic import Field, PrivateAttr
from sqlmodel import Session

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.chess.variants import (
    STANDARD,
    UnsupportedVariantError,
    VariantName,
    board_class,
    board_variant,
    display_name,
    variant_of,
)
from spot64.explanations.assembly import (
    ExplanationOutcome,
    TemplateFallbackReason,
    outcome_for_failure,
    record_narrator_attempt,
    record_narrator_outcome,
    run_with_explanation_provider,
)
from spot64.explanations.citations import LineCitation
from spot64.explanations.claims import ClaimFacts, Prefix
from spot64.explanations.fact_sheet import (
    BoardFactSheet,
    BoardLine,
    available,
    fact_sheet_from_board,
    trimmed_sheets,
)
from spot64.explanations.factor_facts import (
    FactorFacts,
    PointScore,
    evaluation_cp,
    line_factor_facts,
)
from spot64.explanations.facts import (
    MAX_LINE_PLIES,
    UNKNOWN,
    CentipawnEvaluation,
    ColourName,
    Evaluation,
    LineEvaluationChange,
    LineOutcome,
    MateEvaluation,
    Material,
    MoveFacts,
    StoredEvaluations,
    _colour_name,
    _Facts,
    _move_facts,
    _position_key,
    evaluation_as_cp,
    line_evaluation_change,
    material,
)
from spot64.explanations.request_budget import fitted, prompt_token_budget
from spot64.explanations.reviewed_theme import reviewed_idea_for_line
from spot64.explanations.reviewed_voice import (
    choice_is_offered,
    generate_reviewed_claim,
    reviewed_claim,
)
from spot64.explanations.sentence_evidence import SentenceClaim, SentenceProof
from spot64.explanations.slots import (
    Slot,
    SlotCatalogue,
    evaluation_value,
    factor_names,
    factor_point_prefixes,
    factor_slots,
    line_slots,
    numbered_san,
    pawn_units,
    render,
)
from spot64.explanations.validator import (
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.explanations.voice import DEFAULT_NARRATOR_VOICE, NarratorVoice, with_voice
from spot64.learning.evidence.composer import line_material_gain
from spot64.learning.evidence.models import Evidence
from spot64.learning.insights import extract_reasons
from spot64.providers.llm import ExplanationRequest, LLMMessage, LLMProviderError
from spot64.providers.llm.adapters import LLMExplanationProvider
from spot64.providers.llm.contracts import GeneratedExplanation

BOARD_SCHEMA_VERSION: Literal["board-lines-facts/1"] = "board-lines-facts/1"
BOARD_SCHEMA_PATH = (
    Path(__file__).resolve().parents[3] / "schemas" / "board-lines-facts.schema.json"
)
# The explanation is requested explicitly and shown at once, as in assembly.py.
_FULL_DISCLOSURE_HINT_LEVEL = 3


class BoardLinesError(ValueError):
    """The engine lines cannot be turned into board-checked facts."""


# Built-in board wording covers every supported variant except these. A
# Crazyhouse drop places a piece from a pocket, and pockets hold material:
# the facts (the moved piece and its square, material on the board) describe
# neither (#399).
_UNWORDED_VARIANTS: frozenset[VariantName] = frozenset({"crazyhouse"})


# --- Engine lines --------------------------------------------------------------


@dataclass(frozen=True)
class ScoredLine:
    """One MultiPV line with a score and a principal variation legal to its end.

    Scores and ``wdl`` are from the side to move, as stored by the adapters.
    """

    score_cp: int | None
    score_mate: int | None
    moves: tuple[chess.Move, ...]
    depth: int | None
    seldepth: int | None
    wdl: tuple[int, int, int] | None
    citation: LineCitation | None

    @property
    def provenance(self) -> Literal["available", "unavailable"]:
        return "available" if self.citation is not None else "unavailable"

    @property
    def uci(self) -> tuple[str, ...]:
        return tuple(move.uci() for move in self.moves)


def _strict_int(value: object) -> int | None:
    return value if type(value) is int else None


def _wdl(value: object) -> tuple[int, int, int] | None:
    if isinstance(value, list | tuple) and len(value) == 3 and all(type(v) is int for v in value):
        return (value[0], value[1], value[2])
    return None


def stored_legal_lines(session: Session, board: chess.Board, analysis_id: UUID) -> list[ScoredLine]:
    """Resolve the search root through the stored links, never from the display board."""
    analysis = session.get(EngineAnalysis, analysis_id)
    if analysis is None:
        return []
    position = session.get(Position, analysis.position_id)
    root = None
    if position is not None:
        if position.fen != board.fen():
            return []
        game = session.get(Game, position.game_id) if position.game_id is not None else None
        if game is not None:
            try:
                root = (position.fen, variant_of(game.headers))
            except UnsupportedVariantError:
                return []
    if analysis.search_root is not None and analysis.search_root != (
        board.fen(),
        board_variant(board),
    ):
        return []
    return _scored_legal_lines(board, analysis, root, stored=True)


def scored_legal_lines(board: chess.Board, analysis: EngineAnalysis) -> list[ScoredLine]:
    """Only a live search can supply its root without looking up saved links."""
    return _scored_legal_lines(board, analysis, analysis.search_root, stored=False)


def _scored_legal_lines(
    board: chess.Board,
    analysis: EngineAnalysis,
    root: tuple[str, VariantName] | None,
    *,
    stored: bool,
) -> list[ScoredLine]:
    """Engine-ranked lines with exactly one score kind and a fully legal PV.

    A line with any malformed, null or illegal move is dropped whole: a cut
    line would no longer be the line the engine scored.
    """
    if root is not None and root != (board.fen(), board_variant(board)):
        return []
    lines: list[ScoredLine] = []
    entries: object = analysis.raw_result
    if stored and isinstance(entries, dict):
        # Old single-object results have no recorded rank. They can supply
        # built-in wording but cannot authenticate a claim.
        entries = [entries]
        root = None
    if not isinstance(entries, list):
        return lines
    for rank, result in enumerate(entries):
        if not isinstance(result, dict):
            continue
        cp = result.get("score_cp")
        mate = result.get("score_mate")
        if not ((type(cp) is int and mate is None) or (cp is None and type(mate) is int)):
            continue
        pv = result.get("pv")
        if not isinstance(pv, list) or not pv:
            continue
        replay = board.copy(stack=False)
        moves: list[chess.Move] = []
        for uci in pv:
            if not isinstance(uci, str):
                break
            try:
                move = replay.parse_uci(uci)
            except ValueError:
                break
            # parse_uci accepts the null move, which is not a legal continuation.
            if move not in replay.legal_moves:
                break
            moves.append(move)
            replay.push(move)
        else:
            lines.append(
                ScoredLine(
                    score_cp=_strict_int(cp),
                    score_mate=_strict_int(mate),
                    moves=tuple(moves),
                    depth=_strict_int(result.get("depth")),
                    seldepth=_strict_int(result.get("seldepth")),
                    wdl=_wdl(result.get("wdl")),
                    citation=LineCitation(
                        root[0],
                        str(analysis.id),
                        tuple(pv),
                        root[1],
                        rank=rank,
                        score_cp=_strict_int(cp),
                        score_mate=_strict_int(mate),
                    )
                    if root is not None
                    else None,
                )
            )
    return lines


# --- Facts -----------------------------------------------------------------------


class BoardLineFacts(_Facts):
    line_id: str
    rank: int = Field(ge=1, description="Engine MultiPV rank, 1 is the engine's first choice.")
    evaluation: Evaluation = Field(description="Engine score of the line, side to move's view.")
    difference_from_best_cp: int | None = Field(
        default=None,
        description="Best line's score minus this line's, side to move's view; absent unless "
        "both are centipawn scores.",
    )
    depth: int | None = None
    seldepth: int | None = None
    wdl: tuple[int, int, int] | None = Field(
        default=None, description="Win, draw, loss per mille for the side to move."
    )
    uci: tuple[str, ...] = Field(
        min_length=1, description="The full engine line. Cite it, or a prefix, as a claim line."
    )
    moves: tuple[MoveFacts, ...] = Field(min_length=1)
    evaluation_change: LineEvaluationChange | None = Field(
        default=None,
        description="The board position's score (line 1) against this line's last scored "
        "move, side to move's view.",
    )
    outcome: LineOutcome
    factors: FactorFacts | None = Field(
        default=None,
        description="Factor changes of this line against line 1; lines 2 and later.",
    )


class BoardPositionFacts(_Facts):
    fen: str
    side_to_move: ColourName
    material: Material
    evaluation: Evaluation = Field(description="Best line's engine score, side to move's view.")


class BoardLinesFacts(_Facts):
    """Every chess fact an Analysis Board explanation may state."""

    schema_version: Literal["board-lines-facts/1"]
    position: BoardPositionFacts
    lines: tuple[BoardLineFacts, ...] = Field(min_length=1)
    # The V1 fact sheet is display data. Only its producer has the search rows.
    _citations: tuple[LineCitation, ...] = PrivateAttr(default=())
    _variant: VariantName = PrivateAttr(default=STANDARD)

    @property
    def variant(self) -> VariantName:
        return self._variant

    def to_prompt_json(self) -> str:
        """Compact JSON; fields equal to their schema default are omitted."""
        return self.model_dump_json(exclude_defaults=True)


def board_lines_facts_schema() -> dict[str, Any]:
    schema = BoardLinesFacts.model_json_schema()
    schema["$id"] = "https://github.com/spot64-chess/spot64/schemas/board-lines-facts.schema.json"
    return schema


def write_schema(path: Path = BOARD_SCHEMA_PATH) -> None:
    path.write_text(
        json.dumps(board_lines_facts_schema(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def _evaluation(line: ScoredLine) -> CentipawnEvaluation | MateEvaluation:
    if line.score_mate is not None:
        return MateEvaluation(status="mate", mate_in=line.score_mate, source="analysis_board_pass")
    if line.score_cp is None:
        raise BoardLinesError("An engine line has no score")
    return CentipawnEvaluation(
        status="centipawns", centipawns=line.score_cp, source="analysis_board_pass"
    )


def _difference_cp(best: ScoredLine, line: ScoredLine) -> int | None:
    if best.score_cp is None or line.score_cp is None:
        return None
    return best.score_cp - line.score_cp


def board_line_positions(board: chess.Board, lines: Sequence[ScoredLine]) -> list[chess.Board]:
    """Positions along ``lines`` that the MultiPV scores do not cover, to score per move.

    Plies 2 to ``MAX_LINE_PLIES`` of each line, ordered by ply, then by line, so
    a deadline that stops scoring early leaves the plies nearest the board
    position scored. Each board keeps its moves from ``board`` (repetition
    history). A position appears once; game-over positions are skipped.
    """
    first = set()
    for line in lines:
        after = board.copy(stack=False)
        after.push(line.moves[0])
        first.add(_position_key(after))
    seen: set[str] = set()
    positions: list[chess.Board] = []
    for ply in range(2, MAX_LINE_PLIES + 1):
        for line in lines:
            if len(line.moves) < ply:
                continue
            replay = board.copy()
            for move in line.moves[:ply]:
                replay.push(move)
            key = _position_key(replay)
            if key in first or key in seen or replay.is_game_over(claim_draw=False):
                continue
            seen.add(key)
            positions.append(replay)
    return positions


def line_scores(
    positions: Sequence[chess.Board], analyses: Sequence[EngineAnalysis | None]
) -> dict[str, tuple[chess.Color, str, int]]:
    """Position key -> ``(side to move, kind, score)`` of each completed search."""
    scores: dict[str, tuple[chess.Color, str, int]] = {}
    for position, analysis in zip(positions, analyses, strict=True):
        if analysis is None or analysis.search_root != (position.fen(), board_variant(position)):
            continue
        best = analysis.raw_result[0] if analysis.raw_result else {}
        mate, cp = _strict_int(best.get("score_mate")), _strict_int(best.get("score_cp"))
        if mate is not None:
            scores[_position_key(position)] = (position.turn, "mate", mate)
        elif cp is not None:
            scores[_position_key(position)] = (position.turn, "cp", cp)
    return scores


def _stored_evaluations(
    board: chess.Board,
    lines: Sequence[ScoredLine],
    scores: Mapping[str, tuple[chess.Color, str, int]],
) -> StoredEvaluations:
    by_position: dict[str, CentipawnEvaluation | MateEvaluation] = {}
    for line in lines:
        after = board.copy(stack=False)
        after.push(line.moves[0])
        by_position.setdefault(_position_key(after), _evaluation(line))
    for key, (turn, kind, value) in scores.items():
        signed = value if turn == board.turn else -value
        if kind == "mate":
            by_position.setdefault(
                key, MateEvaluation(status="mate", mate_in=signed, source="line_pass")
            )
        else:
            by_position.setdefault(
                key, CentipawnEvaluation(status="centipawns", centipawns=signed, source="line_pass")
            )
    return StoredEvaluations(
        before=_evaluation(lines[0]), after_played=UNKNOWN, by_position=by_position
    )


def _line_facts(
    board: chess.Board,
    rank: int,
    line: ScoredLine,
    best: ScoredLine,
    evaluations: StoredEvaluations,
    point_score: PointScore,
) -> BoardLineFacts:
    side = board.turn
    replay = board
    moves: list[MoveFacts] = []
    for ply, move in enumerate(line.moves, start=1):
        fact, replay = _move_facts(replay, move, ply, side, evaluations)
        if ply > MAX_LINE_PLIES:
            # Scores past the scored plies would come from another line's search.
            fact = fact.model_copy(update={"evaluation_after": UNKNOWN})
        moves.append(fact)
    gain = line_material_gain(board, list(line.uci))
    if gain is None:
        raise BoardLinesError(f"Engine line {rank} does not replay legally")
    outcome = LineOutcome(
        material_change=gain,
        material_at_end=moves[-1].material_after,
        checks_by_side_to_move=sum(1 for m in moves if m.check and m.mover == "learner"),
        checks_by_opponent=sum(1 for m in moves if m.check and m.mover == "opponent"),
        ends_in_checkmate=replay.is_checkmate(),
        ends_in_stalemate=replay.is_stalemate(),
        first_move_threats=moves[0].new_threats,
    )
    return BoardLineFacts(
        line_id=f"line-{rank}",
        rank=rank,
        evaluation=_evaluation(line),
        difference_from_best_cp=_difference_cp(best, line) if rank > 1 else None,
        depth=line.depth,
        seldepth=line.seldepth,
        wdl=line.wdl,
        uci=line.uci,
        moves=tuple(moves),
        evaluation_change=line_evaluation_change(evaluations.before, moves),
        outcome=outcome,
        factors=_line_factors(board, best, line, point_score) if rank > 1 else None,
    )


def _score_cp(line: ScoredLine) -> int | None:
    if line.score_mate is not None:
        return evaluation_cp("mate", line.score_mate)
    return line.score_cp


def _line_factors(
    board: chess.Board, best: ScoredLine, line: ScoredLine, point_score: PointScore
) -> FactorFacts:
    """Factor changes of ``line`` against line 1.

    The swing is the score at this line's measured position minus the score at
    line 1's, else this line's score minus line 1's.
    """
    best_cp, line_cp = _score_cp(best), _score_cp(line)
    swing = line_cp - best_cp if best_cp is not None and line_cp is not None else None
    return line_factor_facts(board, best.uci, line.uci, swing, point_score=point_score)


def build_board_lines_facts(
    board: chess.Board,
    lines: Sequence[ScoredLine],
    scores: Mapping[str, tuple[chess.Color, str, int]] | None = None,
) -> BoardLinesFacts:
    """Facts for ``lines`` (engine order, best first) searched from ``board``.

    ``scores`` (``line_scores``) holds the per-position searches along the lines.
    Raises :class:`BoardLinesError` for a Crazyhouse board, linked or not:
    built-in wording does not cover drops or pockets.
    """
    if not lines:
        raise BoardLinesError("No engine line to explain")
    root = board.copy(stack=False)
    variant = board_variant(root)
    if variant in _UNWORDED_VARIANTS:
        raise BoardLinesError(f"Built-in board wording does not cover {display_name(variant)}")
    citations = tuple(line.citation for line in lines if line.citation is not None)
    if citations and (
        len(citations) != len(lines)
        or any(
            c.root_fen != root.fen()
            or c.variant != variant
            or c.analysis_id != citations[0].analysis_id
            for c in citations
        )
    ):
        raise BoardLinesError("Board lines must come from one search of this position")
    evaluations = _stored_evaluations(root, lines, scores or {})
    point_score = _board_point_score(root, lines, evaluations)
    facts = BoardLinesFacts(
        schema_version=BOARD_SCHEMA_VERSION,
        position=BoardPositionFacts(
            fen=root.fen(),
            side_to_move=_colour_name(root.turn),
            material=material(root, root.turn),
            evaluation=evaluations.before,
        ),
        lines=tuple(
            _line_facts(root, rank, line, lines[0], evaluations, point_score)
            for rank, line in enumerate(lines, start=1)
        ),
    )
    facts._citations = citations
    facts._variant = variant
    return facts


def _board_point_score(
    root: chess.Board, lines: Sequence[ScoredLine], evaluations: StoredEvaluations
) -> PointScore:
    """Score at a prefix of a line, side to move's view; the root is line 1's score."""
    by_prefix: dict[tuple[str, ...], int | None] = {(): evaluation_as_cp(evaluations.before)}
    for line in lines:
        replay = root.copy(stack=False)
        for ply, move in enumerate(line.moves[:MAX_LINE_PLIES], start=1):
            replay.push(move)
            score = evaluation_as_cp(evaluations.after(replay))
            if score is not None:
                by_prefix.setdefault(line.uci[:ply], score)

    def lookup(prefix: Sequence[str]) -> int | None:
        return by_prefix.get(tuple(prefix))

    return lookup


# --- Grounding ---------------------------------------------------------------------


def _multipv_entry(line: BoardLineFacts) -> dict[str, Any]:
    evaluation = line.evaluation
    return {
        "pv": list(line.uci),
        "score_cp": evaluation.centipawns if isinstance(evaluation, CentipawnEvaluation) else None,
        "score_mate": evaluation.mate_in if isinstance(evaluation, MateEvaluation) else None,
    }


def board_lines_grounding(facts: BoardLinesFacts) -> GroundedExplanationContext:
    """One evidence item per displayed candidate."""
    search_id = facts._citations[0].analysis_id if facts._citations else ""
    sources: dict[str, tuple[LineCitation, ...]] = {
        line.line_id: (source,) for line, source in zip(facts.lines, facts._citations)
    }
    evidence = [
        Evidence(
            evidence_id=line.line_id,
            kind="engine_line",
            position_id=facts.position.fen,
            engine_analysis_id=search_id,
            claim=f"Engine line {line.rank}",
            # A line's own facts include how far it trails line 1.
            payload={
                "board_multipv": [_multipv_entry(line)],
                "best_differences_cp": [line.difference_from_best_cp]
                if line.difference_from_best_cp is not None
                else [],
            },
        )
        for line in facts.lines
    ]
    verified: dict[str, tuple[tuple[str, ...], ...]] = {
        line.line_id: (line.uci,) for line in facts.lines
    }
    return GroundedExplanationContext(
        fen=facts.position.fen,
        variant=facts.variant,
        evidence=tuple(evidence),
        verified_lines=verified,
        citations=sources,
        requested_hint_level=_FULL_DISCLOSURE_HINT_LEVEL,
    )


# --- Slots ---------------------------------------------------------------------

SIDE_TO_MOVE = "the side to move"
_BOARD_OPPONENT = "the opponent"
_BOARD_MOVERS = {"learner": "side to move", "opponent": "opponent"}


def _points(value: int) -> str:
    return f"{value} point{'s' if value != 1 else ''} of material"


def _board_line_slots(
    board: chess.Board, line: BoardLine, factor_points: Mapping[str, Prefix]
) -> list[Slot]:
    lid, k = line.line_id, line.rank
    # A fact of the whole line depends on its last ply; trimming the tail drops it.
    end = f"{lid}:{len(line.uci)}"

    def outcome_slot(kind: str, value: str) -> Slot:
        return Slot(f"{kind}:{lid}", value, "", phrase=True, cite=line.uci, fact_id=end)

    slots = [
        Slot(f"label:{lid}", f"line {k}", "", phrase=True, fact_id=lid),
        Slot(
            f"first:{lid}",
            numbered_san(board, line.uci[:1]),
            "",
            line.uci[:1],
            fact_id=lid,
        ),
    ]
    evaluation = evaluation_value(line.evaluation, side=SIDE_TO_MOVE, other=_BOARD_OPPONENT)
    if evaluation is not None:
        slots.append(Slot(f"eval:{lid}", evaluation, "", fact_prefix=line.uci[:1], fact_id=lid))
    difference = available(line.difference_from_best_cp)
    if difference is not None and difference != 0:
        relation = "less" if difference > 0 else "more"
        slots.append(
            Slot(
                f"diff:{lid}",
                f"{pawn_units(difference, signed=False)} {relation} than line 1",
                "",
                fact_prefix=line.uci[:1],
                fact_id=lid,
            )
        )
    if line.full_plies is None:
        slots += _outcome_slots(line, outcome_slot)
    slots += factor_slots(
        available(line.factors),
        fact_id=f"{lid}:factors",
        side=SIDE_TO_MOVE,
        references={"best": "in line 1"},
        suffix=lid,
        lead=f"in line {k}, ",
        fact_prefix=factor_points.get("line"),
    )
    # Every slot of the line is listed under the line and links a claim to it.
    slots = [replace(slot, group=lid, cite=slot.citation or line.uci[:1]) for slot in slots]
    slots += line_slots(lid, board, line.uci, line.moves, mover_words=_BOARD_MOVERS)
    return slots


def _outcome_slots(line: BoardLine, outcome_slot: Callable[[str, str], Slot]) -> list[Slot]:
    """What the whole line wins or ends in: only for a line that was not cut."""
    k = line.rank
    slots = []
    outcome = line.outcome
    if outcome.material_change > 0:
        change = f"over line {k} the side to move wins {_points(outcome.material_change)}"
    elif outcome.material_change < 0:
        change = f"over line {k} the side to move loses {_points(-outcome.material_change)}"
    else:
        change = f"over line {k} the material balance does not change"
    slots.append(outcome_slot("outcome", change))
    advantage = outcome.material_at_end.learner_advantage
    if advantage == 0:
        balance = f"at the end of line {k} material is equal"
    else:
        direction = "up" if advantage > 0 else "down"
        balance = (
            f"at the end of line {k} the side to move is {direction} {_points(abs(advantage))}"
        )
    slots.append(outcome_slot("balance", balance))
    if outcome.checks_by_side_to_move:
        n = outcome.checks_by_side_to_move
        times = "once" if n == 1 else f"{n} times"
        slots.append(outcome_slot("checks", f"the side to move gives check {times} in line {k}"))
    if outcome.ends_in_checkmate:
        slots.append(outcome_slot("end", f"line {k} ends in checkmate"))
    elif outcome.ends_in_stalemate:
        slots.append(outcome_slot("end", f"line {k} ends in stalemate"))
    return slots


def board_slot_catalogue(sheet: BoardFactSheet) -> SlotCatalogue:
    """The facts, scores and moves of each candidate."""
    position = sheet.position
    board = board_class(position.variant)(position.fen)
    by_evidence: dict[str, dict[str, Slot]] = {}
    terms: dict[str, tuple[str, ...]] = {}
    phrases: dict[str, tuple[str, ...]] = {}
    claims: dict[str, ClaimFacts] = {}
    moments: dict[str, dict[Prefix, ClaimFacts]] = {}
    movers: dict[str, dict[Prefix, int]] = {}
    factor_points: dict[str, dict[str, Prefix]] = {}
    for line in sheet.lines:
        evidence_id = line.line_id
        factors = available(line.factors)
        changes = factors.changes if factors else ()
        points = factor_point_prefixes(factors)
        factor_points[evidence_id] = points
        by_evidence[evidence_id] = {
            slot.name: slot for slot in _board_line_slots(board, line, points)
        }
        terms[evidence_id], phrases[evidence_id] = factor_names(changes)
        claims[evidence_id] = ClaimFacts.collect(
            position.material,
            (line.evaluation,),
            [line.moves],
            changes,
        )
        moments[evidence_id], movers[evidence_id] = ClaimFacts.collect_moments(
            position.material,
            position.evaluation,
            [line.moves],
            scores={line.uci[:1]: line.evaluation},
            factors=changes,
            factor_points=points,
            measured="line",
        )
    names = {name for slots in by_evidence.values() for name in slots}
    example = "{label:line-1} starts with {first:line-1}."
    if "diff:line-2" in names:
        example = "{label:line-2} starts with {first:line-2} and scores {diff:line-2}."
    return SlotCatalogue(
        by_evidence=by_evidence,
        terms=terms,
        phrases=phrases,
        claims=claims,
        example=example,
        moments=moments,
        movers=movers,
        learner_color=position.side_to_move,
        factor_points=factor_points,
    )


def board_slot_grounding(facts: BoardLinesFacts) -> GroundedExplanationContext:
    """Scoped context for checking individual engine slots against their evidence."""
    return replace(
        board_lines_grounding(facts), slots=board_slot_catalogue(fact_sheet_from_board(facts))
    )


def claim_line_id(claim: ExplanationClaim, facts: BoardLinesFacts) -> str:
    """The line a claim is linked to; raises when it is linked to none."""
    for line in facts.lines:
        if (
            line.line_id == claim.evidence_ref
            and claim.line
            and line.uci[: len(claim.line)] == claim.line
        ):
            return line.line_id
    raise GroundedExplanationValidationError(
        "Explanation claim is linked to no engine line", reason="missing_line"
    )


# --- Template ------------------------------------------------------------------------


def _claim(text: str, evidence_ref: str, line: Sequence[str]) -> ExplanationClaim:
    return ExplanationClaim(
        text=text, evidence_ref=evidence_ref, line=tuple(line), disclosure_level=1
    )


def _line_claim(board: chess.Board, line: BoardLine) -> ExplanationClaim:
    """Describe a consequence of the candidate. The clickable citation carries the moves."""
    first = numbered_san(board, line.uci[:1])
    move = line.moves[0]
    outcome = line.outcome
    witness = line.uci[:1]
    if move.checkmate:
        text = f"{first} gives checkmate."
    elif outcome.ends_in_checkmate:
        # Name the mating side and move: "the side to move" reads as the other
        # side once the first move is played. "White plays Qa1#" is the claim
        # grammar's checked form of a side's move.
        winner = line.moves[-1].side.capitalize()
        text = f"After {first}, {winner} plays {line.moves[-1].san}, which is checkmate."
        witness = line.uci
    elif outcome.ends_in_stalemate:
        text = f"The continuation after {first} ends in stalemate."
        witness = line.uci
    elif move.promotion:
        text = f"{first} promotes the pawn to a {move.promotion}."
    elif outcome.first_move_threats:
        target = outcome.first_move_threats[0]
        text = f"{first} attacks the undefended {target.piece} on {target.square}."
    elif move.captures:
        text = f"{first} captures the {move.captures.piece} on {move.captures.square}."
    elif move.check:
        text = f"{first} puts the opposing king in check."
    elif move.castling:
        text = f"{first} castles {move.castling}."
    else:
        played = chess.Move.from_uci(move.uci)
        after = board.copy(stack=False)
        after.push(played)
        for reason in extract_reasons(board, [move.uci]):
            if reason.kind == "defence":
                # "Defends" states that the piece guards the square now. A recapture that
                # only opens once the capturer leaves the line, as with Qg2 behind a pawn
                # on e4 guarding d5 against exd5, is not stated.
                if chess.parse_square(reason.squares[0]) not in after.attacks(played.to_square):
                    continue
                return _claim(f"{first} {reason.description.lower()}", line.line_id, witness)
            if reason.kind == "centre":
                if move.uci[2:4] in reason.squares:
                    text = f"{first} places the {move.piece} in the centre."
                else:
                    text = f"{first} lets the {move.piece} attack a new square in the centre."
                return _claim(text, line.line_id, witness)
            if reason.kind == "rescue":
                return _claim(
                    f"{first} moves the attacked {move.piece} to {move.uci[2:4]}.",
                    line.line_id,
                    witness,
                )
        text = _score_change_text(first, line) or (
            f"{first} moves the {move.piece} to {move.uci[2:4]}."
        )
    return _claim(text, line.line_id, witness)


def _score_change_text(first: str, line: BoardLine) -> str | None:
    """What a quiet move costs against line 1, when no board fact explains it (#43)."""
    if line.rank == 1:
        return f"{first} is the engine's first choice."
    difference = available(line.difference_from_best_cp)
    if difference is None:
        # Line 1 is a mate score: give this line's own score, side to move's view.
        if not isinstance(line.evaluation, CentipawnEvaluation):
            return None
        score = line.evaluation.centipawns
        if score == 0:
            return f"{first} keeps the score level."
        if score > 0:
            return f"{first} keeps an advantage of {pawn_units(score, signed=False)}."
        return f"{first} leaves the opponent ahead by {pawn_units(score, signed=False)}."
    if difference == 0:
        return f"{first} scores the same as line 1."
    relation = "less" if difference > 0 else "more"
    return f"{first} scores {pawn_units(difference, signed=False)} {relation} than line 1."


def template_board_claims(sheet: BoardFactSheet) -> GeneratedExplanation:
    board = board_class(sheet.position.variant)(sheet.position.fen)
    return GeneratedExplanation(claims=tuple(_line_claim(board, line) for line in sheet.lines))


def template_board_explanation(facts: BoardLinesFacts) -> Explanation:
    """The template, validated like provider output; a rejection is a template bug."""
    generated = template_board_claims(fact_sheet_from_board(facts))
    if not facts._citations:
        return Explanation(text=" ".join(claim.text for claim in generated.claims))
    return validate_generated_explanation(generated, board_lines_grounding(facts))


# --- Provider wording ----------------------------------------------------------------

BOARD_NARRATOR_SYSTEM_PROMPT = (
    "Choose one offered wording for each candidate. Return one claim per evidence_ref. "
    "Copy its chosen text exactly, including braces. Code fills the fact and attaches the "
    'replay. Use line [], certainty "observed" and disclosure_level 1.'
)

_BOARD_LEADS: dict[NarratorVoice, str] = {
    "coach": "Look at the position after the move.",
    "terse": "On the board:",
    "playful": "Spot the idea?",
}


def board_narrator_system_prompt(voice: NarratorVoice = DEFAULT_NARRATOR_VOICE) -> str:
    """BOARD_NARRATOR_SYSTEM_PROMPT with the voice fragment as its last line."""
    return with_voice(BOARD_NARRATOR_SYSTEM_PROMPT, voice)


def board_lines_request(
    sheet: BoardFactSheet, voice: NarratorVoice = DEFAULT_NARRATOR_VOICE
) -> ExplanationRequest:
    options = _candidate_options(
        sheet,
        [_template_sentence_claim(claim) for claim in template_board_claims(sheet).claims],
        voice,
    )
    return _candidate_request(options, voice)


ExplanationSource = Literal["template", "narrator", "mixed"]


@dataclass(frozen=True)
class BoardLinesExplanation:
    """The displayed explanation and the narrator's resolution of the request."""

    explanation: Explanation
    source: ExplanationSource
    fallback_reason: TemplateFallbackReason | None
    outcome: ExplanationOutcome
    sentence_claims: tuple[SentenceClaim, ...]


# Outer keys are the displayed candidate IDs, which are the candidates' line fact IDs
# (``fact_sheet.fact_ids``). Every selectable text owns a verified replay.
CandidateOptions = dict[str, dict[str, SentenceClaim]]


def _template_sentence_claim(claim: ExplanationClaim) -> SentenceClaim:
    # The line template emits exactly one sentence and chooses its own witness.
    return SentenceClaim(claim, (SentenceProof(claim.text, len(claim.line)),))


def _candidate_options(
    sheet: BoardFactSheet, originals: Sequence[SentenceClaim], voice: NarratorVoice
) -> CandidateOptions:
    options: CandidateOptions = {}
    by_id = {line.line_id: line for line in sheet.lines}
    catalogue = board_slot_catalogue(sheet)
    for original in originals:
        claim = original.claim
        (proof,) = original.proofs
        ref = claim.evidence_ref
        line = by_id.get(ref)
        if line is None or len(claim.line) > len(line.uci):
            # The wording states a fact the trimmed sheet no longer holds.
            continue
        fact = "{fact:" + ref + "}"
        slots = catalogue.slots_for(ref)
        wordings = {fact: original}

        def wording(*proofs: SentenceProof) -> SentenceClaim:
            text = " ".join(sentence.text for sentence in proofs)
            return SentenceClaim(claim.model_copy(update={"text": text}), proofs)

        lead = _BOARD_LEADS[voice]
        if voice == "terse":
            wordings[f"{lead} {fact}"] = wording(replace(proof, text=f"{lead} {proof.text}"))
        else:
            wordings[f"{lead} {fact}"] = wording(SentenceProof(lead, "advice"), proof)

        # An additional grounded wording can name the final mating ply explicitly.
        if line.outcome.ends_in_checkmate and line.full_plies is None:
            ply = len(line.uci)
            mate = slots[f"mate:{ref}:{ply}"]
            event = f"{{{mate.name}}}."
            direct = f"In {{line:{ref}}}, {event}"
            prompt = f"In {{line:{ref}}}, consider {{move:{ref}:{ply}}}."
            witness = len(mate.citation)
            wordings[direct] = wording(SentenceProof(render(direct, slots), witness))
            # The prompt names the mating move itself, so it replays through that ply.
            wordings[f"{prompt} {event}"] = wording(
                SentenceProof(render(prompt, slots), ply),
                SentenceProof(render(event, slots), witness),
            )
        elif (evaluation := slots.get(f"eval:{ref}")) is not None:
            value = evaluation.value
            if isinstance(line.evaluation, CentipawnEvaluation):
                sign = 1 if sheet.position.side_to_move == "white" else -1
                score = pawn_units(sign * line.evaluation.centipawns, signed=True)
                value = f"{score} for White"
            frame = f"{fact} The engine scores this candidate at {{{evaluation.name}}}."
            assert evaluation.anchor
            wordings[frame] = wording(
                proof,
                SentenceProof(
                    f"The engine scores this candidate at {value}.", len(evaluation.anchor), value
                ),
            )
        options[ref] = wordings
    return options


def _candidate_menus(
    sheet: BoardFactSheet, originals: Sequence[SentenceClaim], voice: NarratorVoice
) -> Iterator[CandidateOptions]:
    """Every candidate's wordings, then smaller menus, most to least complete.

    First the trimmed fact sheets (``trimmed_sheets``): a candidate whose wording
    states a trimmed fact is left out and keeps its built-in wording. Then the
    lowest-ranked wordings, last candidate first; each candidate keeps its
    ``{fact:ID}`` wording.
    """
    options: CandidateOptions = {}
    for trimmed in trimmed_sheets(sheet):
        options = _candidate_options(trimmed, originals, voice)
        yield options
    for ref in reversed(list(options)):
        while len(options[ref]) > 1:
            options = {**options, ref: dict(list(options[ref].items())[:-1])}
            yield options


def _candidate_request(options: CandidateOptions, voice: NarratorVoice) -> ExplanationRequest:
    prompt = []
    choices = []
    for ref, wordings in options.items():
        prompt.append(f'evidence_ref "{ref}"')
        for frame, wording in wordings.items():
            prompt.append(f"{frame} = {wording.claim.text}")
            choices.append(frame)
    return ExplanationRequest(
        claim_text_choices=tuple(choices),
        max_selected_claims=len(options),
        messages=(
            LLMMessage(role="system", content=board_narrator_system_prompt(voice)),
            LLMMessage(role="user", content="\n".join(prompt)),
        ),
    )


def _selected_candidates(
    generated: GeneratedExplanation, options: CandidateOptions
) -> dict[str, SentenceClaim]:
    """Missing or repeated IDs leave the candidate's original in place."""
    selected = {}
    for ref, wordings in options.items():
        matches = [claim for claim in generated.claims if claim.evidence_ref == ref]
        if len(matches) != 1:
            continue
        choice = matches[0]
        if choice_is_offered(choice, ref, wordings):
            selected[ref] = wordings[choice.text]
    return selected


def _board_explanation(
    sentence_claims: Sequence[SentenceClaim],
    source: ExplanationSource,
    fallback_reason: TemplateFallbackReason | None,
    outcome: ExplanationOutcome,
) -> BoardLinesExplanation:
    claims = [part.claim for part in sentence_claims]
    explanation = Explanation(text=" ".join(claim.text for claim in claims), claims=claims)
    return BoardLinesExplanation(
        explanation, source, fallback_reason, outcome, tuple(sentence_claims)
    )


async def resolve_board_lines_explanation(
    facts: BoardLinesFacts,
    *,
    local_provider: LLMExplanationProvider | None = None,
    environment: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
    voice: NarratorVoice | None = None,
) -> BoardLinesExplanation:
    """Template first; a configured provider's wording replaces it only when grounded.

    ``voice`` overrides the configured narrator voice (``run_with_explanation_provider``).
    """
    detail = template_board_explanation(facts)
    sheet = fact_sheet_from_board(facts)
    not_attempted = ExplanationOutcome("not_attempted")
    if not detail.claims:
        record_narrator_outcome(not_attempted, "board")
        return BoardLinesExplanation(detail, "template", None, not_attempted, ())
    best = facts.lines[0]
    idea = (
        await reviewed_idea_for_line(
            facts.position.fen, best.uci, best.evaluation.centipawns, environment
        )
        if facts.variant == STANDARD and isinstance(best.evaluation, CentipawnEvaluation)
        else None
    )
    originals = [_template_sentence_claim(claim) for claim in detail.claims]
    if idea is not None:
        originals[0] = reviewed_claim(idea, best.line_id)
    template = _board_explanation(originals, "template", None, not_attempted)

    async def attempt(
        provider: LLMExplanationProvider, chosen: NarratorVoice
    ) -> BoardLinesExplanation:
        record_narrator_attempt("board")
        model = provider.model_identity
        selected: dict[str, SentenceClaim] = {}
        failure: ExplanationOutcome | None = None
        if idea is not None:
            try:
                selected[best.line_id] = await generate_reviewed_claim(
                    idea, best.line_id, provider, chosen
                )
            except (GroundedExplanationValidationError, LLMProviderError) as error:
                failure = outcome_for_failure(error, model)

        # Candidates the model was asked to word.
        asked: set[str] = set() if idea is None else {best.line_id}
        remaining = originals if idea is None else originals[1:]
        # Candidates left out to fit the prompt budget keep their built-in wording.
        withheld = False
        if remaining and (failure is None or failure.kind != "not_attempted"):
            options, request = fitted(
                (
                    (menu, _candidate_request(menu, chosen))
                    for menu in _candidate_menus(sheet, remaining, chosen)
                ),
                lambda candidate: candidate[1],
                prompt_token_budget(provider),
            )
            withheld = len(options) < len(remaining)
            try:
                if options:
                    asked |= set(options)
                    generated = await provider.generate(request)
                    selected.update(_selected_candidates(generated, options))
            except LLMProviderError as error:
                detail_failure: ExplanationOutcome | None = outcome_for_failure(error, model)
                # A lead already used the model; blocked details cannot turn
                # that attempt into a non-attempt or discard checked wording.
                if idea is not None and detail_failure is not None:
                    if detail_failure.reason == "request_too_large":
                        asked -= set(options)
                        withheld, detail_failure = True, None
                    elif detail_failure.kind == "not_attempted":
                        detail_failure = ExplanationOutcome("provider_error", model)
                if detail_failure is not None and (failure is None or failure.kind != "timeout"):
                    failure = detail_failure

        if failure is not None and failure.kind == "not_attempted":
            reason = failure.fallback_reason or "provider_error"
            return replace(template, fallback_reason=reason, outcome=failure)

        source: ExplanationSource
        fallback_reason: TemplateFallbackReason | None = None
        if failure is None and asked <= selected.keys():
            # Every candidate the model was asked about passed the checks.
            outcome = ExplanationOutcome("accepted", model)
            source = "narrator" if len(selected) == len(originals) else "mixed"
            fallback_reason = "request_too_large" if withheld else None
        else:
            outcome = failure or ExplanationOutcome("rejected", model, "unsupported_claim")
            fallback_reason = outcome.reason if outcome.kind == "rejected" else "provider_error"
            source = "mixed" if selected else "template"
        claims = [selected.get(wording.claim.evidence_ref, wording) for wording in originals]
        return _board_explanation(claims, source, fallback_reason, outcome)

    resolved = await run_with_explanation_provider(
        template,
        attempt,
        local_provider=local_provider,
        environment=environment,
        client=client,
        voice=voice,
    )
    record_narrator_outcome(resolved.outcome, "board", started=resolved is not template)
    return resolved


__all__ = [
    "BOARD_SCHEMA_PATH",
    "BOARD_SCHEMA_VERSION",
    "BoardLineFacts",
    "BoardLinesError",
    "BoardLinesExplanation",
    "BoardLinesFacts",
    "ScoredLine",
    "board_lines_grounding",
    "board_slot_catalogue",
    "board_slot_grounding",
    "board_lines_request",
    "board_narrator_system_prompt",
    "build_board_lines_facts",
    "claim_line_id",
    "numbered_san",
    "resolve_board_lines_explanation",
    "scored_legal_lines",
    "template_board_claims",
    "template_board_explanation",
]


if __name__ == "__main__":
    write_schema()
    print(f"Wrote {BOARD_SCHEMA_PATH}")
