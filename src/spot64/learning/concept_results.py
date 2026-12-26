"""Separate first-try results and saved good moves, read against the concept graph."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import chess
from pydantic import BaseModel
from sqlalchemy import select as sql_select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, select

from spot64.chess.analysis.credit import BEFORE_END, PROOF_VERSION, positive_move_proof
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import EngineAnalysis, GameMoveReview
from spot64.chess.games.assistance import SessionHintReveal
from spot64.chess.games.eligibility import session_exclusion
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.learning.concept_graph import Link, LinkType, load_concept_graph
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.profiling.models import SkillState
from spot64.learning.progress import progress_reset_at
from spot64.learning.result_rates import DECAY_DAYS, weighted_proportion, wilson_bounds
from spot64.learning.verification.verifier import LessonVerificationError, verify_lesson
from spot64.learning.verified_practice import (
    utc_time,
    verified_lesson_answers,
    verified_puzzle_finishes,
)

MINIMUM_RESULTS = 5
LATEST_CREDITS = 10

Source = Literal["lessons", "puzzles"]


class ConceptPart(BaseModel):
    type: LinkType
    note: str | None
    shared_with: tuple[str, ...]


class ConceptDiagnosis(ConceptPart):
    code: str
    eligible: bool


class ConceptPractice(ConceptPart):
    """First tries from one source. Evidence shared with other ideas only has a count."""

    source: Source
    counted: int
    solved: int | None
    share: float | None
    interval_95: tuple[float, float] | None


class ConceptCreditMove(BaseModel):
    game_id: str
    ply: int
    move_number: int
    colour: Literal["white", "black"]
    san: str
    opponent: str


class ConceptCredits(ConceptPart):
    """Checked good moves for the idea, or for one part of it. A list, not a rate."""

    count: int
    latest: list[ConceptCreditMove]


class ConceptResult(BaseModel):
    id: str
    area: str
    name: str
    definition: str
    diagnoses: list[ConceptDiagnosis]
    practice: list[ConceptPractice]
    credits: list[ConceptCredits]


class ConceptResultsReport(BaseModel):
    player_id: str
    minimum_results: int = MINIMUM_RESULTS
    decay_days: float = DECAY_DAYS
    concepts: list[ConceptResult]


@dataclass(frozen=True)
class _Part:
    concept: str
    type: LinkType
    note: str | None
    shared_with: tuple[str, ...]

    @classmethod
    def for_link(cls, link: Link, names: Mapping[str, str]) -> Iterator[_Part]:
        for idea in link.concepts:
            yield cls(
                idea,
                link.type,
                None if link.type == "exact" else link.note,
                tuple(names[other] for other in link.concepts if other != idea),
            )


def _practice_line(
    source: Source, part: _Part, samples: list[tuple[datetime, int, int]]
) -> ConceptPractice:
    share = interval = solved = None
    counted = len(samples)
    if part.type != "one_to_many":
        solved = sum(found for _, _, found in samples)
        if counted >= MINIMUM_RESULTS:
            share, effective = weighted_proportion(samples)
            interval = wilson_bounds(share, effective)
    return ConceptPractice(
        source=source,
        type=part.type,
        note=part.note,
        shared_with=part.shared_with,
        counted=counted,
        solved=solved,
        share=share,
        interval_95=interval,
    )


def _first_answers(
    player_id: str,
    session: Session,
    boundary: datetime | None,
    diagnoses: Mapping[str, tuple[_Part, ...]],
    themes: Mapping[str, tuple[_Part, ...]],
) -> dict[str, list[ConceptPractice]]:
    samples: dict[tuple[Source, _Part], list[tuple[datetime, int, int]]] = defaultdict(list)
    seen_positions: set[str] = set()
    for attempt, position, code, spec, analysis in verified_lesson_answers(
        player_id, session, boundary
    ):
        if (
            position in seen_positions
            or code not in diagnoses
            or attempt.profile_update_result in {"skipped_retired", "skipped_untrusted"}
            or attempt.hints_used < 0
            or attempt.elapsed_ms < 0
        ):
            continue
        try:
            board = chess.Board(spec.source.fen)
            move = board.parse_uci(attempt.submitted_move or "")
            verify_lesson(spec, analysis)
        except (LessonVerificationError, ValueError, TypeError):
            continue
        if not move:
            continue
        san = board.san(move)
        if attempt.success != any(answer.san == san for answer in spec.interaction.accepted_moves):
            continue
        seen_positions.add(position)
        for part in diagnoses[code]:
            samples["lessons", part].append(
                (
                    utc_time(attempt.completed_at),
                    1,
                    int(bool(attempt.success) and not attempt.hints_used),
                )
            )

    seen_puzzles: set[str] = set()
    theme_order = {tag: index for index, tag in enumerate(themes)}
    for answer, run, item in verified_puzzle_finishes(player_id, session, boundary):
        if item.id in seen_puzzles:
            continue
        seen_puzzles.add(item.id)
        tags = item.payload.get("themes")
        if not isinstance(tags, list):
            continue
        assert answer.completed_at is not None
        solved = answer.success and run.wrong_attempts == 0 and not answer.hint_assisted
        sample = (utc_time(answer.completed_at), 1, int(solved))
        # One figure per idea from a puzzle: prefer a whole-idea link, then the graph's
        # first matching part. A shared tag only counts the puzzles it comes from.
        tagged = sorted(
            {tag for tag in tags if isinstance(tag, str) and tag in theme_order},
            key=theme_order.__getitem__,
        )
        counted: dict[str, _Part] = {}
        for tag in tagged:
            for part in themes[tag]:
                if part.type == "one_to_many":
                    samples["puzzles", part].append(sample)
                elif part.type == "exact" or part.concept not in counted:
                    counted[part.concept] = part
        for part in counted.values():
            samples["puzzles", part].append(sample)

    practice: dict[str, list[ConceptPractice]] = defaultdict(list)
    for (source, part), rows in samples.items():
        practice[part.concept].append(_practice_line(source, part, rows))
    return practice


def _credit_moves(
    player_id: str, session: Session, boundary: datetime | None, codes: frozenset[str]
) -> Iterator[tuple[str, ConceptCreditMove]]:
    previous = aliased(GameMoveReview)
    predecessor = aliased(Position)
    reached = aliased(Position)
    after = aliased(EngineAnalysis)
    hinted = select(SessionHintReveal.session_id).where(
        col(SessionHintReveal.session_id) == col(PlaySession.id),
        col(SessionHintReveal.player_id) == player_id,
        col(SessionHintReveal.canonical_id) == col(PositiveMoveCredit.canonical_id),
    )
    rows = session.execute(
        sql_select(
            PositiveMoveCredit,
            Game,
            PlaySession,
            GameMoveReview,
            Position,
            EngineAnalysis,
            reached,
            previous,
            predecessor,
        )
        .join(Game, col(Game.id) == col(PositiveMoveCredit.game_id))
        .join(PlaySession, col(PlaySession.game_id) == col(Game.id))
        .join(
            GameMoveReview,
            (col(GameMoveReview.game_id) == col(Game.id))
            & (col(GameMoveReview.ply) == col(PositiveMoveCredit.ply)),
        )
        .join(Position, col(Position.id) == col(GameMoveReview.source_position_id))
        .join(EngineAnalysis, col(EngineAnalysis.id) == col(PositiveMoveCredit.source_analysis_id))
        .join(reached, col(reached.id) == col(GameMoveReview.reached_position_id))
        .join(after, col(after.id) == col(PositiveMoveCredit.reached_analysis_id))
        .outerjoin(
            previous,
            (col(previous.game_id) == col(Game.id))
            & (col(previous.ply) == col(GameMoveReview.ply) - 1),
        )
        .outerjoin(predecessor, col(predecessor.id) == col(previous.source_position_id))
        .where(
            col(PositiveMoveCredit.player_id) == player_id,
            col(PositiveMoveCredit.skill_id).in_(codes),
            col(PositiveMoveCredit.proof_version) == PROOF_VERSION,
            col(Game.owner_player_id) == player_id,
            col(PlaySession.player_id) == player_id,
            col(GameMoveReview.mover) == col(Game.owner_color),
            col(Position.game_id) == col(Game.id),
            col(Position.canonical_id) == col(PositiveMoveCredit.canonical_id),
            col(reached.game_id) == col(Game.id),
            col(after.position_id) == col(reached.id),
            col(after.id) == col(GameMoveReview.after_analysis_id),
            ~hinted.exists(),
        )
        .order_by(col(PositiveMoveCredit.credited_at).desc(), col(Game.id), col(GameMoveReview.ply))
        .execution_options(yield_per=200)
    ).tuples()
    for credit, game, play, review, source, analysis, end, prior, before in rows:
        colour = game.owner_color
        if (
            (boundary is not None and utc_time(credit.credited_at) < boundary)
            or colour is None
            or session_exclusion(game, play) is not None
            or play.credit_analysis_status == BEFORE_END
            or not 1 <= review.ply <= len(game.moves)
            or game.moves[review.ply - 1] != review.move_uci
            or (prior is not None and prior.reached_position_id != source.id)
        ):
            continue
        try:
            if review.ply <= int(play.opponent_config.get("initial_ply", "0")):
                continue
            board = chess.Board()
            for index in range(review.ply - 1):
                board.push_uci(game.moves[index])
            if board.fen() != source.fen:
                continue
            number = board.fullmove_number
            board.push_uci(review.move_uci)
            if board.fen() != end.fen:
                continue
        except ValueError:
            continue
        proof, _ = positive_move_proof(
            review,
            source,
            analysis,
            predecessor=before,
            preceding_move_uci=prior.move_uci if prior is not None else None,
        )
        if proof is None or proof != credit.proof or proof.get("skill_id") != credit.skill_id:
            continue
        yield (
            credit.skill_id,
            ConceptCreditMove(
                game_id=str(game.id),
                ply=review.ply,
                move_number=number,
                colour=colour,
                san=review.san,
                opponent=game.black if colour == "white" else game.white,
            ),
        )


def read_concept_results(player_id: str, session: Session) -> ConceptResultsReport:
    graph = load_concept_graph()
    names = {idea.id: idea.name for idea in graph.concepts}
    areas = {area.id: area.name for area in graph.areas}
    retired = session.exec(
        select(SkillState.concept_code).where(
            SkillState.player_id == player_id, col(SkillState.retired_at).is_not(None)
        )
    )
    codes = TRUSTED_CODES.difference(retired)
    diagnoses = {
        link.term: tuple(_Part.for_link(link, names)) for link in graph.links.diagnosis_codes.linked
    }
    themes = {
        link.term: tuple(_Part.for_link(link, names)) for link in graph.links.puzzle_themes.linked
    }
    links_by_idea: dict[str, list[ConceptDiagnosis]] = defaultdict(list)
    for code, parts in diagnoses.items():
        for part in parts:
            links_by_idea[part.concept].append(
                ConceptDiagnosis(
                    code=code,
                    eligible=code in codes,
                    type=part.type,
                    note=part.note,
                    shared_with=part.shared_with,
                )
            )

    boundary = progress_reset_at(player_id, session)
    practice = _first_answers(
        player_id,
        session,
        boundary,
        {code: diagnoses[code] for code in diagnoses if code in codes},
        themes,
    )
    credits: dict[_Part, list[ConceptCreditMove]] = defaultdict(list)
    for code, move in _credit_moves(player_id, session, boundary, codes):
        for part in diagnoses.get(code, ()):
            credits[part].append(move)
    credits_by_idea: dict[str, list[ConceptCredits]] = defaultdict(list)
    for part, moves in credits.items():
        credits_by_idea[part.concept].append(
            ConceptCredits(
                type=part.type,
                note=part.note,
                shared_with=part.shared_with,
                count=len(moves),
                latest=moves[:LATEST_CREDITS],
            )
        )

    return ConceptResultsReport(
        player_id=player_id,
        concepts=[
            ConceptResult(
                id=idea.id,
                area=areas[idea.area],
                name=idea.name,
                definition=idea.definition,
                diagnoses=links_by_idea[idea.id],
                practice=practice[idea.id],
                credits=credits_by_idea[idea.id],
            )
            for idea in graph.concepts
        ],
    )
