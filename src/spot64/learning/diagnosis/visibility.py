"""Read-time policy for detector-derived game lessons, without deleting history."""

from __future__ import annotations

from uuid import UUID

import chess
from chess_lesson_spec import LessonSpec
from sqlmodel import Session

from spot64.chess.analysis.models import EngineAnalysis, PersistedLessonOpportunity
from spot64.chess.analysis.stored_lesson import read_stored_lesson
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.explanations.citations import check_saved_replays
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.learning.diagnosis.trust import TRUSTED_CODES, is_provisional
from spot64.learning.evidence.composer import hanging_piece_proof, is_compensated_recapture
from spot64.learning.evidence.models import Evidence
from spot64.learning.evidence.support import supports_saved_diagnosis
from spot64.learning.exercises.hints import reword_old_hints
from spot64.learning.verification.verifier import (
    ExactProofUnavailable,
    LessonVerificationError,
    verify_exact_lesson,
)


def verify_game_lesson_result(
    opportunity: PersistedLessonOpportunity, spec: LessonSpec, board: chess.Board, session: Session
) -> list[chess.Move] | None:
    """Verify the answers and that the owned game move was an exact mistake."""
    moves = verify_exact_lesson(spec, board)
    if moves is None:
        return None
    game = session.get(Game, opportunity.game_id)
    if (
        game is None
        or game.owner_player_id != opportunity.player_id
        or game.owner_color != ("white" if board.turn else "black")
    ):
        return moves
    try:
        replay = board_from(game.headers.get("FEN"))
        index = board.ply() - replay.ply()
        if not 0 <= index < len(game.moves):
            return moves
        for ply in range(index):
            replay.push_uci(game.moves[ply])
        if replay.fen() != spec.source.fen:
            return moves
        played = replay.parse_uci(game.moves[index])
    except ValueError:
        # A legacy game whose occurrence cannot be replayed proves no result for its move.
        return moves
    if played in moves:
        raise LessonVerificationError("The game move keeps the best exact endgame result")
    return moves


def is_provisional_lesson(spec: LessonSpec, session: Session) -> bool:
    """Whether an engine without a passing result for the diagnosis found it.

    The evidence behind the diagnosis names the searches. A search whose engine is not
    recorded, as in the oldest analyses, has no result to rest on.
    """
    if spec.diagnosis is None:
        return False
    engines = []
    for reference in spec.diagnosis.evidence_refs:
        evidence = session.get(Evidence, reference)
        try:
            search = evidence and session.get(EngineAnalysis, UUID(evidence.engine_analysis_id))
        except ValueError:
            search = None
        engines.append(search.config.get("engine_name") if search else None)
    return any(is_provisional(spec.diagnosis.primary, engine) for engine in engines)


def visible_game_lesson(
    opportunity: PersistedLessonOpportunity,
    session: Session,
    *,
    mark_invalid: bool = True,
    sentences: list[SentenceEvidence] | None = None,
    counting_mistakes: bool = False,
) -> LessonSpec | None:
    """The lesson as the player may see and practise it, or None when withdrawn.

    ``counting_mistakes`` is for readers that count the player's mistakes
    (patterns, opening error rate). It also applies the current
    compensated-recapture rule to hanging-piece lessons saved before it.
    """
    if not isinstance(opportunity.lesson_spec, dict):
        return read_stored_lesson(opportunity, session, mark_invalid=mark_invalid)
    diagnosis = opportunity.lesson_spec.get("diagnosis")
    if not isinstance(diagnosis, dict):
        return None
    primary = diagnosis.get("primary")
    if not isinstance(primary, str) or primary not in TRUSTED_CODES:
        return None
    refs = diagnosis.get("evidence_refs")
    if not isinstance(refs, list):
        return None
    proof_evidence: list[Evidence] = []
    for evidence_id in refs:
        if not isinstance(evidence_id, str):
            continue
        evidence = session.get(Evidence, evidence_id)
        if evidence is not None and supports_saved_diagnosis(primary, evidence.payload):
            proof_evidence.append(evidence)
    if not proof_evidence:
        return None
    spec = read_stored_lesson(opportunity, session, mark_invalid=mark_invalid)
    if spec is None or spec.diagnosis is None:
        return None
    if primary == "threat_processing.missed_capture":
        for evidence in proof_evidence:
            played = evidence.payload.get("played_move")
            best = evidence.payload.get("best_move")
            if isinstance(played, str) and isinstance(best, str):
                try:
                    if chess.Board(spec.source.fen).parse_san(played).uci() == best:
                        return None
                except ValueError:
                    return None
    if primary == "board_awareness.hanging_piece":
        for evidence in proof_evidence:
            payload = evidence.payload
            line = payload.get("proving_line")
            played = payload.get("played_move")
            if not isinstance(line, list) or not all(isinstance(move, str) for move in line):
                continue
            if not isinstance(played, str):
                continue
            try:
                after = chess.Board(spec.source.fen)
                mover = after.turn
                after.push_san(played)
            except ValueError:
                continue
            proof = hanging_piece_proof(after, mover, line)
            if proof is not None and all(
                payload.get(key) == proof[key] for key in ("hanging_square", "hanging_piece")
            ):
                if counting_mistakes:
                    # Keep historical lessons replayable, but don't count an
                    # even or winning trade as a hanging-piece mistake.
                    move = after.pop()
                    if is_compensated_recapture(after, move, proof["hanging_square"]):
                        continue
                break
        else:
            return None
    if not counting_mistakes and spec.source.kind == "player_game":
        try:
            verify_game_lesson_result(opportunity, spec, chess.Board(spec.source.fen), session)
        except ExactProofUnavailable as error:
            # Paused, not withdrawn: a later read with the tables checks it again.
            if mark_invalid:
                opportunity.verification_status = "unavailable"
                opportunity.verification_error = str(error)
                session.add(opportunity)
            return None
        except (LessonVerificationError, ValueError) as error:
            if mark_invalid:
                opportunity.verification_status = "invalid"
                opportunity.verification_error = str(error)
                session.add(opportunity)
            return None

    # Parse made a detached copy: old rows and evidence remain unchanged.
    spec.diagnosis.secondary = []
    reword_old_hints(spec)
    check_saved_replays(spec, opportunity, proof_evidence, session, sentences=sentences)
    return spec
