"""The engine search behind a replay. A lesson can start one move before it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

import chess
from chess_lesson_spec import ExplanationClaim, LessonSpec, VisualizationType
from sqlmodel import Session, select

from spot64.chess.analysis.models import (
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
    explanation_digest,
)
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.chess.variants import (
    STANDARD,
    VariantName,
    board_class,
    board_variant,
    variant_of,
)
from spot64.explanations.lesson_receipts import needs_teaching_receipt, read_teaching_receipt
from spot64.explanations.lesson_sentence_proofs import sentence_ranges, unavailable_sentences
from spot64.explanations.move_text import DisplayedLine
from spot64.explanations.score_text import supports_stated_score
from spot64.explanations.sentence_evidence import (
    SentenceEvidence,
    SentenceProof,
    joined_sentence_text,
)
from spot64.explanations.templates.provider import (
    ACCEPTED_MOVES_FIELD,
    HANGING_PIECE_ADVICE,
    ExplanationTemplateError,
    better_move_sentences,
    legacy_knight_fork_text,
    name_stored_moves,
    played_mate_sentence,
    render_template_text,
)
from spot64.learning.evidence.composer import (
    hanging_piece_proof,
    knight_fork_targets,
    mating_line_san,
)
from spot64.learning.evidence.models import Evidence

if TYPE_CHECKING:
    from spot64.explanations.lesson_frames import LessonFrameOffer


def joined_claim_text(claims: Iterable[ExplanationClaim]) -> str:
    """The narrator's summary preserves the text and order of its individual claims."""
    return " ".join(claim.text for claim in claims)


@dataclass(frozen=True)
class LineCitation:
    root_fen: str
    analysis_id: str
    pv: tuple[str, ...]
    variant: VariantName = STANDARD
    lead_in: tuple[str, ...] = ()
    # A lesson names each search in its own field. Board evidence names one
    # search directly in engine_analysis_id.
    analysis_field: str | None = None
    rank: int | None = (
        0  # Original zero-based rank, unknown for an excerpt of a saved MultiPV list.
    )
    score_cp: int | None = None
    score_mate: int | None = None
    # Possible origins can stop at the first unreadable move in an old result.
    incomplete: bool = False

    def could_supply(self, line: tuple[str, ...]) -> bool:
        observed = self.lead_in + self.pv
        return observed[: len(line)] == line or (
            self.incomplete and line[: len(observed)] == observed
        )

    def witnessed_excerpt(self, excerpt: LineCitation) -> LineCitation | None:
        if (
            self.analysis_id != excerpt.analysis_id
            or self.analysis_field != excerpt.analysis_field
            or (excerpt.rank is not None and self.rank != excerpt.rank)
        ):
            return None
        # Only the common prefix is witnessed. The original search supplies
        # the rank and score even if the copied list omits earlier candidates.
        plies = 0
        for copied, searched in zip(excerpt.pv, self.pv, strict=False):
            if copied != searched:
                break
            plies += 1
        return replace(self, pv=self.pv[:plies], incomplete=False) if plies else None

    def supports(self, board: chess.Board, evidence: Evidence, line: tuple[str, ...]) -> bool:
        search_id = (
            evidence.payload.get(
                self.analysis_field,
                evidence.engine_analysis_id
                if self.analysis_field == "focused_analysis_id"
                else None,
            )
            if self.analysis_field is not None
            else evidence.engine_analysis_id
        )
        if not self.analysis_id or self.analysis_id != search_id:
            return False
        if evidence.payload.get("before_fen", board.fen()) != board.fen():
            return False
        entries = evidence.payload.get("board_multipv")
        if "board_multipv" in evidence.payload and (
            evidence.position_id != self.root_fen
            or not isinstance(entries, list)
            or not any(
                entry.get("pv") == list(self.pv)
                and entry.get("score_cp") == self.score_cp
                and entry.get("score_mate") == self.score_mate
                for entry in entries
                if isinstance(entry, dict)
            )
        ):
            return False
        return self.replays(board, line)

    def replays(self, board: chess.Board, line: tuple[str, ...]) -> bool:
        if self.variant != board_variant(board) or (self.lead_in + self.pv)[: len(line)] != line:
            return False
        replay = board.copy(stack=False)
        try:
            for uci in self.lead_in:
                if not replay.push_uci(uci):
                    return False
            if replay.fen() != self.root_fen:
                return False
            for uci in self.pv:
                if not replay.push_uci(uci):
                    return False
        except ValueError:
            return False
        return True


def lesson_citations(
    evidence: Evidence, before: chess.Board, *, stored_roots: bool = False
) -> tuple[LineCitation, ...]:
    """Read each PV from its search before the narrator merges display prefixes."""
    payload = evidence.payload
    if not stored_roots and payload.get("before_fen", before.fen()) != before.fen():
        return ()
    after = before.copy(stack=False)
    played_san = payload.get("played_move")
    if not isinstance(played_san, str):
        return ()
    try:
        played = after.push_san(played_san)
    except ValueError:
        return ()
    if not played:
        return ()
    citations: list[LineCitation] = []

    def append(role: str, pv: object, cp: object, mate: object, rank: int | None = 0) -> None:
        field = f"{role}_analysis_id"
        # The evidence row itself holds the focused search's foreign identity.
        search_id = payload.get(field, evidence.engine_analysis_id if role == "focused" else None)
        if stored_roots and role == "focused":
            search_id = evidence.engine_analysis_id
        if (
            not isinstance(search_id, str)
            or not search_id.strip()
            or (role == "focused" and search_id != evidence.engine_analysis_id)
        ):
            # Keep the PV as a possible origin. A missing ID cannot authenticate
            # it, and cannot resolve an overlapping prefix in favour of another PV.
            search_id = ""
        if not isinstance(pv, list) or not pv:
            return
        later = role in {"focused", "reply"}
        root = after if later else before
        if stored_roots:
            moves, _ = _replay_prefix(root, pv)
        elif all(isinstance(m, str) for m in pv):
            moves = tuple(pv)
        else:
            return
        if not moves:
            return
        recorded = payload.get("after_fen" if later else "before_fen")
        if not stored_roots and recorded != root.fen():
            search_id = ""
        citations.append(
            LineCitation(
                root.fen(),
                search_id,
                moves,
                board_variant(root),
                (played.uci(),) if later else (),
                field,
                rank,
                cp if type(cp) is int else None,
                mate if type(mate) is int else None,
            )
        )

    for role, field in (("fast", "fast_line"), ("reply", "proving_line")):
        pv = payload.get(field)
        append(role, pv, payload.get(f"{role}_score_cp"), payload.get(f"{role}_score_mate"))
    # Each copy can be a different-length excerpt of the same search and
    # rank. Inspect them independently so removing one cannot promote another.
    if payload.get("blunder_type") == "allowed_mate":
        append(
            "reply",
            payload.get("mating_line"),
            payload.get("reply_score_cp"),
            payload.get("reply_score_mate"),
        )
    focused = payload.get("focused_multipv")
    top = (
        focused[0]
        if isinstance(focused, list) and focused and isinstance(focused[0], Mapping)
        else {}
    )
    append("focused", payload.get("focused_line"), top.get("score_cp"), top.get("score_mate"))
    for role in ("focused", "mate_source"):
        entries = payload.get(f"{role}_multipv")
        if isinstance(entries, list):
            for rank, entry in enumerate(entries):
                if isinstance(entry, Mapping):
                    append(
                        role,
                        entry.get("pv"),
                        entry.get("score_cp"),
                        entry.get("score_mate"),
                        None if stored_roots else rank,
                    )
    return tuple(dict.fromkeys(citations))


@dataclass(frozen=True)
class SavedLessonSources:
    verified: tuple[LineCitation, ...] = ()
    candidates: tuple[LineCitation, ...] = ()

    def supports(
        self,
        board: chess.Board,
        evidence: Evidence,
        line: tuple[str, ...],
        text: str = "",
        *,
        summary: str = "",
    ) -> bool:
        return supports_lesson_replay(
            self.verified,
            board,
            evidence,
            line,
            candidates=self.candidates,
            text=text,
            summary=summary,
        )


def saved_lesson_citations(
    session: Session,
    opportunity: PersistedLessonOpportunity,
    evidence: Evidence,
    before: chess.Board,
) -> SavedLessonSources:
    """Verify the evidence excerpts against the searches and positions saved for this game."""
    source = session.get(Position, opportunity.source_position_id)
    game = session.get(Game, opportunity.game_id)
    try:
        if game is None or variant_of(game.headers) != board_variant(before):
            return SavedLessonSources()
        reached = session.get(Position, UUID(evidence.position_id))
    except ValueError:
        return SavedLessonSources()
    if (
        source is None
        or reached is None
        or source.game_id != opportunity.game_id
        or reached.game_id != opportunity.game_id
        or source.fen != before.fen()
    ):
        return SavedLessonSources()
    played = evidence.payload.get("played_move")
    if not isinstance(played, str):
        return SavedLessonSources()
    after = before.copy(stack=False)
    try:
        move = after.push_san(played)
    except ValueError:
        return SavedLessonSources()
    if after.fen() != reached.fen:
        return SavedLessonSources()
    claimed = lesson_citations(evidence, before, stored_roots=True)
    # The two fast-pass IDs belong to the reviewed move occurrence. Equivalent
    # scores and PVs from another search at that position cannot identify it.
    expected = {
        "fast_analysis_id": "",
        "reply_analysis_id": "",
        "focused_analysis_id": evidence.engine_analysis_id,
    }
    diagnosis = opportunity.lesson_spec.get("diagnosis") or {}
    mate_lesson = "threat_processing.allowed_mate" in (
        diagnosis.get("primary"),
        *diagnosis.get("secondary", []),
    )
    if mate_lesson:
        expected["mate_source_analysis_id"] = ""
    # The diagnostic producer also saves a separate engine_analysis evidence
    # item for the exact focused search. It records the original fast and reply
    # IDs even when a later review backfill creates new occurrence rows.
    records = session.exec(
        select(Evidence).where(
            Evidence.kind == "engine_analysis",
            Evidence.position_id == str(reached.id),
            Evidence.engine_analysis_id == evidence.engine_analysis_id,
            Evidence.evidence_id != evidence.evidence_id,
        )
    ).all()
    if records:
        if len(records) == 1:
            record = records[0].payload
            if record.get("played_move") == played:
                for field in expected.keys() - {"focused_analysis_id"}:
                    if isinstance(search_id := record.get(field), str):
                        expected[field] = search_id
    else:
        reviews = session.exec(
            select(GameMoveReview).where(
                GameMoveReview.game_id == opportunity.game_id,
                GameMoveReview.source_position_id == source.id,
                GameMoveReview.reached_position_id == reached.id,
                GameMoveReview.move_uci == move.uci(),
            )
        ).all()
        if len(reviews) == 1:
            expected["fast_analysis_id"] = str(reviews[0].before_analysis_id)
            expected["reply_analysis_id"] = str(reviews[0].after_analysis_id)
        elif not reviews and evidence.payload.get("analysis_depth") == "interactive":
            # The interactive producer uses its one reply search for both roles.
            expected["reply_analysis_id"] = evidence.engine_analysis_id
            if not mate_lesson:
                expected["fast_analysis_id"] = str(opportunity.verification_analysis_id)
    # Only original search links define the possible origins. A copied
    # excerpt may identify one, but its removal cannot eliminate a competitor.
    candidates = []
    originals = []
    for field, analysis_id in expected.items():
        later = field in {"reply_analysis_id", "focused_analysis_id"}
        position = reached if later else source
        root = LineCitation(
            position.fen,
            analysis_id,
            (),
            board_variant(before),
            (move.uci(),) if later else (),
            field,
        )
        try:
            search = session.get(EngineAnalysis, UUID(analysis_id))
        except ValueError:
            search = None
        raw: object = (
            search.raw_result if search is not None and search.position_id == position.id else None
        )
        # Older rows may contain a single object. Its moves can rule out a
        # competing prefix, but only ranked results can authenticate an excerpt.
        ranked = isinstance(raw, list)
        entries = raw if isinstance(raw, list) and raw else [raw]
        # Fast and reply evidence cite the top PV. The other two roles expose
        # all ranks from their MultiPV searches.
        if field in {"fast_analysis_id", "reply_analysis_id"}:
            entries = entries[:1]
        for rank, entry in enumerate(entries):
            pv = entry.get("pv") if isinstance(entry, dict) else None
            if not isinstance(entry, dict) or not isinstance(pv, list) or not pv:
                # Nothing records how this search continued from its root.
                candidates.append(replace(root, rank=rank, incomplete=True))
                continue
            search_root = after if later else before
            moves, final_board = _replay_prefix(search_root, pv)
            candidate = replace(root, pv=moves, rank=rank, incomplete=len(moves) < len(pv))
            candidates.append(candidate)
            cp, mate = entry.get("score_cp"), entry.get("score_mate")
            if type(mate) is int:
                outcome = final_board.outcome()
                if outcome is not None and (
                    outcome.winner != (search_root.turn if mate > 0 else not search_root.turn)
                    or abs(mate) != (len(moves) + 1) // 2
                ):
                    continue
            if (
                ranked
                and (cp is None or type(cp) is int)
                and (mate is None or type(mate) is int)
                and (cp is None or mate is None)
            ):
                originals.append(replace(candidate, score_cp=cp, score_mate=mate))

    known: dict[LineCitation, None] = {}
    conflicts: set[tuple[str, int | None]] = set()
    for original in originals:
        score = original.score_cp, original.score_mate
        for excerpt in claimed:
            match = original.witnessed_excerpt(excerpt)
            if match is None:
                continue
            copied = excerpt.score_cp, excerpt.score_mate
            if score != (None, None) and copied != (None, None) and score != copied:
                conflicts.add((original.analysis_id, original.rank))
            else:
                known[match] = None
    # A shorter or unscored copy cannot clear a disagreement about the same
    # original candidate. Other candidates and roles retain their own replays.
    verified = tuple(line for line in known if (line.analysis_id, line.rank) not in conflicts)
    return SavedLessonSources(verified, tuple(candidates))


def supports_lesson_replay(
    sources: tuple[LineCitation, ...],
    board: chess.Board,
    evidence: Evidence,
    line: tuple[str, ...],
    *,
    candidates: tuple[LineCitation, ...] | None = None,
    text: str = "",
    summary: str = "",
) -> bool:
    """V1 claims name evidence, so identical prefixes alone cannot select between searches."""
    possible = [s for s in (sources if candidates is None else candidates) if s.could_supply(line)]
    # Persisted sources have already passed the game, position, original
    # search, rank and excerpt checks. Fresh citations still need their
    # supplied evidence checked against the caller's board.
    matches = (
        [s for s in sources if s.supports(board, evidence, line)]
        if candidates is None
        else [s for s in sources if s.replays(board, line)]
    )
    if not matches:
        return False
    # Board-result statements describe the last move shown to the player,
    # which can be an excerpt of the longer search PV.
    displayed = DisplayedLine.replay(board, line)
    for words in dict.fromkeys(filter(None, (text, summary))):
        # The template explicitly attributes its opening score to the played
        # move. Check that sentence against the original reply even when the
        # following sentence illustrates a different candidate.
        played = evidence.payload.get("played_move")
        if isinstance(played, str) and evidence.payload.get("blunder_type") == "allowed_mate":
            original_words = words
            for reply in sources:
                if reply.analysis_field == "reply_analysis_id" and reply.score_mate is not None:
                    words = words.removeprefix(played_mate_sentence(played, reply.score_mate))
            # The displayed overview also describes the played move when the
            # claim teaches a different candidate. A complete mating variation
            # on the reached board verifies that context independently of the
            # missing reply link. It never authorizes that missing replay.
            mate_in = evidence.payload.get("mate_in")
            if type(mate_in) is int and original_words.startswith(
                played_mate_sentence(played, mate_in)
            ):
                reached = board.copy(stack=False)
                try:
                    moved = reached.push_san(played)
                except ValueError:
                    moved = None
                mating_san = (
                    mating_line_san(reached, evidence.payload.get("mating_line"), mate_in)
                    if moved
                    else None
                )
                if mating_san:
                    if moved and original_words == summary and line[:1] != (moved.uci(),):
                        words = words.removeprefix(played_mate_sentence(played, mate_in))
                    if words != original_words:
                        words = words.lstrip().removeprefix(
                            f"The threat starts with {mating_san[0]}."
                        )
        # The template names the engine's first move from the position before
        # the played move. That move is grounded in the same evidence, not in
        # the displayed line, so only its exact template sentence is removed.
        for _, sentence in better_move_sentences(evidence.payload, board):
            if sentence in words:
                words = words.replace(sentence, "", 1)
                break
        matches = [
            source
            for source in matches
            if supports_stated_score(
                words,
                -source.score_cp
                if source.lead_in and source.score_cp is not None
                else source.score_cp,
                -source.score_mate
                if source.lead_in and source.score_mate is not None
                else source.score_mate,
                learner_white=board.turn,
                displayed=displayed,
            )
        ]
    # A replay of just the played move cites the game action that reaches
    # the search root. It has used no engine PV or candidate score yet.
    if any(s.lead_in == line for s in matches):
        return True
    if evidence.payload.get("blunder_type") == "allowed_mate":
        # The composer's mating_line comes from the reply pass, even if the
        # independent focused search found exactly the same mate.
        mate = evidence.payload.get("mating_line")
        if (
            isinstance(mate, list)
            and len(line) > 1
            and list(line[1:]) == mate[: len(line) - 1]
            and any(
                s.analysis_field == "reply_analysis_id" and s.lead_in == line[:1] for s in matches
            )
        ):
            return True
    roles = {(s.analysis_field, s.rank) for s in possible}
    return (
        len({(s.analysis_id, s.rank) for s in possible if s.analysis_id}) == 1
        and roles == {(s.analysis_field, s.rank) for s in matches}
        and len({(s.analysis_id, s.rank) for s in matches}) == 1
    )


def check_saved_replays(
    spec: LessonSpec,
    opportunity: PersistedLessonOpportunity,
    evidence: list[Evidence],
    session: Session,
    *,
    sentences: list[SentenceEvidence] | None = None,
) -> None:
    """Keep ordinary prose when a historical claim has no verifiable continuation.

    Then show the stored engine moves an older lesson wrote as UCI in algebraic
    notation. Only the displayed copy changes; the saved lesson stays as it is.
    """
    if sentences is not None:
        sentences.clear()
    _check_saved_lines(spec, opportunity, evidence, session, sentences=sentences)
    explanation = spec.explanation
    if explanation is None:
        return
    payloads = [item.payload for item in evidence]
    text = explanation.text
    named = name_stored_moves(text, payloads)
    if sentences is not None:
        if named != text:
            sentences[:] = [
                sentence.model_copy(update={"text": name_stored_moves(sentence.text, payloads)})
                for sentence in sentences
            ]
        if not sentences or joined_sentence_text(sentences) != named:
            sentences[:] = unavailable_sentences(named)
    if named == text:
        return
    explanation.text = named
    if explanation.deterministic_text is not None:
        explanation.deterministic_text = name_stored_moves(explanation.deterministic_text, payloads)
    for claim in explanation.claims:
        if claim.text == text:
            claim.text = named


def _check_saved_lines(
    spec: LessonSpec,
    opportunity: PersistedLessonOpportunity,
    evidence: list[Evidence],
    session: Session,
    *,
    sentences: list[SentenceEvidence] | None,
) -> None:
    explanation = spec.explanation
    claims = explanation.claims if explanation is not None else []
    drawings = [hint.visualizations for hint in spec.hints]
    if explanation is not None:
        drawings.append(explanation.visualizations)
    has_animations = any(d.command == "animate_line" for group in drawings for d in group)
    teaching = explanation is not None and needs_teaching_receipt(
        opportunity.explanation_digest, evidence
    )
    # The legacy mate template named the reply in a fixed SAN sentence, before
    # it emitted structured claims. Only that original evidence can restore it.
    legacy = [
        item
        for item in evidence
        if explanation is not None
        and not teaching
        and not claims
        and spec.diagnosis is not None
        and spec.diagnosis.primary == "threat_processing.allowed_mate"
        and item.kind == "blunder_analysis"
        and "The engine's mating line is: " in explanation.text
    ]
    stored_proofs = opportunity.explanation_sentence_proofs if sentences is not None else None
    bare_template = (
        sentences is not None
        and explanation is not None
        and not teaching
        and not claims
        and opportunity.explanation_outcome != "accepted"
        and explanation.deterministic_text in (None, explanation.text)
        and spec.diagnosis is not None
        and len(evidence) == 1
    )
    if (
        not bare_template
        and not legacy
        and not teaching
        and not has_animations
        and not stored_proofs
        and not any(c.line for c in claims)
    ):
        return
    game = session.get(Game, opportunity.game_id)
    try:
        board = board_class(variant_of(game.headers))(spec.source.fen) if game else None
    except ValueError:
        board = None
    by_id = {item.evidence_id: item for item in evidence}
    sources = {
        item.evidence_id: saved_lesson_citations(session, opportunity, item, board)
        for item in evidence
        if board is not None
        and (
            item in legacy
            or bare_template
            or teaching
            or any((c.line or stored_proofs) and c.evidence_ref == item.evidence_id for c in claims)
        )
    }
    if teaching:
        assert explanation is not None
        # Never the older reader: it would look for the sentences in today's menu.
        shown = (
            read_teaching_receipt(
                explanation,
                opportunity.explanation_digest,
                evidence,
                {ref: saved.verified for ref, saved in sources.items()},
                board,
            )
            if board is not None
            else None
        )
        if shown is None:
            claims[:] = [claim.model_copy(update={"line": ()}) for claim in claims]
        elif sentences is not None:
            sentences.extend(shown)
        if has_animations:
            _keep_verified_animations(spec, opportunity, claims, drawings, board, session)
        return
    summary = explanation.text if explanation is not None else ""
    # The narrator has already attributed every part of a joined summary.
    # A separately written overview still needs checking alongside the claim.
    separate_summary = "" if summary == joined_claim_text(claims) else summary
    # Text the server accepted when it saved the lesson keeps its verified
    # lines. Only changed or foreign text needs the strict word check.
    accepted = opportunity.explanation_digest is not None and (
        opportunity.explanation_digest == explanation_digest(explanation)
    )
    frame_menus: dict[bool, tuple[LessonFrameOffer, ...]] = {}
    # Lessons worded by choosing offered sentences keep one proof per claim.
    frame_wording = bool(
        accepted
        and opportunity.explanation_outcome == "accepted"
        and spec.diagnosis is not None
        and stored_proofs
        and len(stored_proofs) == len(claims)
    )
    local_frames = frame_wording and (opportunity.explanation_model or "").startswith("ollama/")

    def offered_frame(
        index: int, claim: ExplanationClaim, saved: SavedLessonSources
    ) -> LessonFrameOffer | None:
        """The offered sentence a saved claim was chosen from, rebuilt from its evidence."""
        assert board is not None and spec.diagnosis is not None and stored_proofs
        from spot64.explanations.lesson_frames import (
            build_lesson_frame_offers,
            lesson_frame_menus,
        )

        proof = tuple(map(tuple, stored_proofs[index]))
        if len(proof) != 1 or proof[0][0] != len(claim.text):
            # A chosen sentence has one proof spanning its claim; prose never matches.
            return None
        # Try the original factor menu only if today's exact wording
        # did not match. Neither path accepts arbitrary paraphrases.
        for legacy_factor_wording in (False, True):
            if legacy_factor_wording not in frame_menus:
                if legacy_factor_wording:
                    offered = build_lesson_frame_offers(
                        spec.diagnosis, evidence, board.fen(), legacy_factor_wording=True
                    ).frames
                    frame_menus[True] = tuple(
                        frame
                        for frame in offered
                        if frame.role in {"factor_change", "factor_contribution"}
                    )
                else:
                    # A request over its prompt budget offered a trimmed menu.
                    frame_menus[False] = tuple(
                        frame
                        for menu in lesson_frame_menus(spec.diagnosis, evidence, board.fen())
                        for frame in menu.frames
                    )
            for frame in frame_menus[legacy_factor_wording]:
                if (
                    frame.claim == claim
                    and proof == ((len(claim.text), frame.proof.through),)
                    and frame.replays(saved.verified, board)
                ):
                    return frame
        return None

    for index, claim in enumerate(claims):
        if not claim.line:
            continue
        saved = sources.get(claim.evidence_ref)
        if board is not None and saved is not None:
            if saved.supports(
                board,
                by_id[claim.evidence_ref],
                claim.line,
                "" if accepted else claim.text,
                summary="" if accepted else separate_summary,
            ):
                continue
            if local_frames:
                # A catalogue sentence can identify an exact original search even
                # when the same prefix occurs in other searches. Do not grant this
                # exception to arbitrary prose or an edited saved claim.
                if offered_frame(index, claim, saved) is None:
                    claims[index] = claim.model_copy(update={"line": ()})
                continue
        claims[index] = claim.model_copy(update={"line": ()})
    if sentences is not None and board is not None and not separate_summary:
        model_wording = opportunity.explanation_outcome == "accepted" or (
            explanation is not None and explanation.deterministic_text not in (None, summary)
        )
        template_wording = (
            explanation is not None and explanation.deterministic_text == summary
        ) or opportunity.explanation_outcome not in (None, "accepted")
        for index, claim in enumerate(claims):
            saved = sources.get(claim.evidence_ref)
            if model_wording:
                if accepted and stored_proofs and len(stored_proofs) == len(claims) and saved:
                    shown = _model_sentences(claim, board, stored_proofs[index], saved.verified)
                    frame = offered_frame(index, claim, saved) if frame_wording else None
                    premises = frame.proof.premise_evidence(board.fen()) if frame else []
                    if (
                        len(shown) == 1
                        and shown[0].kind in ("line", "fact")
                        and any(premise.moves == shown[0].moves for premise in premises)
                    ):
                        # Every premise of a chosen sentence, not only its display proof.
                        shown = [
                            SentenceEvidence.model_validate(
                                shown[0].model_dump()
                                | {"premises": [premise.model_dump() for premise in premises]}
                            )
                        ]
                    sentences.extend(shown)
                else:
                    sentences.extend(unavailable_sentences(claim.text))
            elif (
                template_wording
                and claim.line
                and saved
                and (item := by_id.get(claim.evidence_ref)) is not None
            ):
                sentences.extend(_mate_template_sentences(spec, claim, board, item, saved))
            else:
                sentences.extend(unavailable_sentences(claim.text))
    if bare_template and sentences is not None and board is not None:
        item = evidence[0]
        sentences.extend(
            _bare_template_sentences(spec, summary, board, item, sources[item.evidence_id])
        )
    if len(legacy) == 1 and board is not None and explanation is not None:
        item = legacy[0]
        saved = sources[item.evidence_id]
        for source in saved.verified:
            if source.analysis_field != "reply_analysis_id":
                continue
            mate = item.payload.get("mating_line")
            san = mating_line_san(
                board_class(source.variant)(source.root_fen), mate, source.score_mate
            )
            if (
                not isinstance(mate, list)
                or not san
                or f"The engine's mating line is: {' '.join(san)}." not in explanation.text
            ):
                continue
            line = source.lead_in + tuple(mate)
            if source.replays(board, line) and saved.supports(board, item, line, explanation.text):
                claims.append(
                    ExplanationClaim(
                        text=explanation.text,
                        evidence_ref=item.evidence_id,
                        line=line,
                        disclosure_level=3,
                    )
                )
                if bare_template and sentences is not None:
                    sentences[:] = _mate_template_sentences(spec, claims[-1], board, item, saved)
                break
    if has_animations:
        _keep_verified_animations(spec, opportunity, claims, drawings, board, session)


def _keep_verified_animations(
    spec: LessonSpec,
    opportunity: PersistedLessonOpportunity,
    claims: Sequence[ExplanationClaim],
    drawings: Sequence[list[VisualizationType]],
    board: chess.Board | None,
    session: Session,
) -> None:
    verified = [tuple(c.line) for c in claims if c.line]
    if board is not None:
        verified.extend(_objective_lines(spec, opportunity, board, session))
    for group in drawings:
        group[:] = [
            d
            for d in group
            if d.command != "animate_line"
            or (d.moves and any(line[: len(d.moves)] == tuple(d.moves) for line in verified))
        ]


def _model_sentences(
    claim: ExplanationClaim,
    board: chess.Board,
    proofs: Sequence[tuple[int, int | str | None]],
    sources: Sequence[LineCitation],
) -> list[SentenceEvidence]:
    sentences: list[SentenceEvidence] = []
    start = 0
    for end, through in proofs:
        if not start < end <= len(claim.text) or claim.text[end : end + 1] not in ("", " "):
            return unavailable_sentences(claim.text)
        if through == "advice":
            proof = SentenceProof(claim.text[start:end], "advice")
        elif type(through) is int and 0 < through <= len(claim.line):
            proof = SentenceProof(claim.text[start:end], through)
        elif through == 0 and any(not source.lead_in for source in sources):
            proof = SentenceProof(
                claim.text[start:end], 0, "From the saved position before your move."
            )
        else:
            proof = SentenceProof(claim.text[start:end], None)
        sentences.append(proof.evidence(board.fen(), claim.line))
        start = end + 1
    return sentences if start == len(claim.text) + 1 else unavailable_sentences(claim.text)


def _template_alternatives(
    spec: LessonSpec, board: chess.Board, evidence: Evidence, saved: SavedLessonSources
) -> dict[str, str]:
    accepted = {move.san for move in spec.interaction.accepted_moves}
    return {
        sentence.strip(): move
        for move, sentence in better_move_sentences(evidence.payload, board)
        if board.san(board.parse_uci(move)) in accepted
        and any(
            not source.lead_in
            and source.rank == 0
            and source.analysis_field in ("fast_analysis_id", "mate_source_analysis_id")
            and source.replays(board, (move,))
            for source in saved.verified
        )
    }


def _capture_matches(board: chess.Board, move: chess.Move, square: object, symbol: object) -> bool:
    if not board.is_capture(move):
        return False
    target = move.to_square
    if board.is_en_passant(move):
        target += -8 if board.turn == chess.WHITE else 8
    piece = board.piece_at(target)
    return chess.square_name(target) == square and piece is not None and piece.symbol() == symbol


def _bare_template_sentences(
    spec: LessonSpec,
    summary: str,
    board: chess.Board,
    evidence: Evidence,
    saved: SavedLessonSources,
) -> list[SentenceEvidence]:
    assert spec.diagnosis is not None
    code = spec.diagnosis.primary
    payload = evidence.payload
    if code == "threat_processing.allowed_mate":
        return []  # The legacy mate replay is restored separately.
    if payload.get("before_fen") != board.fen():
        return []
    played = payload.get("played_move")
    if not isinstance(played, str):
        return []
    after = board.copy(stack=False)
    try:
        actual = after.push_san(played).uci()
    except ValueError:
        return []
    if payload.get("after_fen") != after.fen():
        return []

    witnesses: dict[str, SentenceEvidence] = {}
    if code == "board_awareness.hanging_piece":
        witnesses[HANGING_PIECE_ADVICE] = SentenceEvidence.advice(HANGING_PIECE_ADVICE)
    for source in saved.verified:
        line = _bare_template_line(code, evidence, board, after, actual, source)
        if not line:
            continue
        try:
            text = render_template_text(code, {**payload, ACCEPTED_MOVES_FIELD: ()})
            if (
                code == "tactics.fork.knight"
                and summary != text
                and summary == legacy_knight_fork_text(payload)
            ):
                text = summary
        except ExplanationTemplateError:
            continue
        for index, (start, end) in enumerate(sentence_ranges(text)):
            sentence = text[start:end]
            if sentence in witnesses:
                continue
            if code == "threat_processing.missed_check" and index == 0:
                witnesses[sentence] = SentenceEvidence.line(sentence, board.fen(), (actual,))
            else:
                witnesses[sentence] = SentenceEvidence.line(sentence, board.fen(), line)
        break

    if code in {"board_awareness.hanging_piece", "threat_processing.missed_direct_threat"}:
        for sentence, move in _template_alternatives(spec, board, evidence, saved).items():
            witnesses[sentence] = SentenceEvidence.line(sentence, board.fen(), (move,))
    sentences = []
    for start, end in sentence_ranges(summary):
        text = summary[start:end]
        sentences.append(
            witnesses.get(text) or SentenceEvidence(text=text, kind="unavailable", moves=[])
        )
    return sentences


def _bare_template_line(
    code: str,
    evidence: Evidence,
    board: chess.Board,
    after: chess.Board,
    played: str,
    source: LineCitation,
) -> tuple[str, ...]:
    payload = evidence.payload
    if not source.pv or source.rank != 0:
        return ()
    first = chess.Move.from_uci(source.pv[0])
    if source.analysis_field == "reply_analysis_id" and source.lead_in == (played,):
        if code == "threat_processing.missed_direct_threat" and (
            first.uci() == payload.get("threat_move")
            and _capture_matches(
                after, first, payload.get("threatened_square"), payload.get("threatened_piece")
            )
        ):
            return (played, first.uci())
        if code == "board_awareness.hanging_piece":
            proof = hanging_piece_proof(after, board.turn, list(source.pv))
            if proof is not None and all(
                proof[field] == payload.get(field) for field in ("hanging_square", "hanging_piece")
            ):
                exchange = after.copy(stack=False)
                clip = [played]
                for uci in source.pv:
                    move = chess.Move.from_uci(uci)
                    if move.to_square != first.to_square or not exchange.is_capture(move):
                        break
                    clip.append(uci)
                    exchange.push(move)
                return tuple(clip)
        return ()
    if (
        source.analysis_field != "fast_analysis_id"
        or source.lead_in
        or first.uci() == played
        or first.uci() != payload.get("best_move")
    ):
        return ()
    if code == "threat_processing.missed_check" and board.gives_check(first):
        return (first.uci(),)
    if code == "threat_processing.missed_capture" and _capture_matches(
        board, first, payload.get("captured_square"), payload.get("captured_piece")
    ):
        return (first.uci(),)
    if code == "tactics.fork.knight":
        targets = knight_fork_targets(board, first)
        if (
            len(targets) >= 2
            and targets == payload.get("targets")
            and chess.square_name(first.to_square) == payload.get("fork_square")
        ):
            return (first.uci(),)
    return ()


def _mate_template_sentences(
    spec: LessonSpec,
    claim: ExplanationClaim,
    board: chess.Board,
    evidence: Evidence,
    saved: SavedLessonSources,
) -> list[SentenceEvidence]:
    payload = evidence.payload
    played, mate_in = payload.get("played_move"), payload.get("mate_in")
    if payload.get("blunder_type") != "allowed_mate" or not isinstance(played, str):
        return unavailable_sentences(claim.text)
    line = claim.line
    reply = next(
        (
            source
            for source in saved.verified
            if source.analysis_field == "reply_analysis_id"
            and source.lead_in == line[:1]
            and source.score_mate == mate_in
            and source.replays(board, line)
        ),
        None,
    )
    if reply is None or type(mate_in) is not int:
        return unavailable_sentences(claim.text)
    mating_san = mating_line_san(
        board_class(reply.variant)(reply.root_fen), list(line[1:]), mate_in
    )
    if not mating_san:
        return unavailable_sentences(claim.text)
    played_text = played_mate_sentence(played, mate_in)
    threat_text = f"The threat starts with {mating_san[0]}."
    alternatives = _template_alternatives(spec, board, evidence, saved)
    sentences = []
    for start, end in sentence_ranges(claim.text):
        text = claim.text[start:end]
        if text == played_text:
            proof = SentenceProof(text, len(line)).evidence(board.fen(), line)
        elif text == threat_text:
            proof = SentenceProof(text, 2).evidence(board.fen(), line)
        elif text == f"The engine's mating line is: {' '.join(mating_san)}.":
            proof = SentenceProof(text, len(line)).evidence(board.fen(), line)
        elif text in alternatives:
            proof = SentenceEvidence.line(text, board.fen(), (alternatives[text],))
        elif text == "Look for a move that keeps your king safe.":
            proof = SentenceEvidence.advice(text)
        else:
            proof = SentenceEvidence(text=text, kind="unavailable", moves=[])
        sentences.append(proof)
    return sentences


def _objective_lines(
    spec: LessonSpec, opportunity: PersistedLessonOpportunity, board: chess.Board, session: Session
) -> list[tuple[str, ...]]:
    """The verified source search supplies the board animations for accepted moves."""
    if (
        opportunity.verification_analysis_id is None
        or opportunity.verification_status != "verified"
        or spec.verification.status != "verified"
    ):
        return []
    analysis = session.get(EngineAnalysis, opportunity.verification_analysis_id)
    source = session.get(Position, opportunity.source_position_id)
    if (
        source is None
        or source.game_id != opportunity.game_id
        or source.fen != board.fen()
        or analysis is None
        or analysis.position_id != source.id
        or not isinstance(analysis.raw_result, list)
    ):
        return []
    try:
        accepted = {board.parse_san(m.san).uci() for m in spec.interaction.accepted_moves}
    except ValueError:
        return []
    lines = []
    for entry in analysis.raw_result:
        pv = entry.get("pv") if isinstance(entry, dict) else None
        if (
            not isinstance(pv, list)
            or not pv
            or not isinstance(pv[0], str)
            or pv[0] not in accepted
        ):
            continue
        moves, _ = _replay_prefix(board, pv)
        lines.append(moves)
    return lines


def _replay_prefix(board: chess.Board, pv: list[object]) -> tuple[tuple[str, ...], chess.Board]:
    replay = board.copy(stack=False)
    moves = []
    for uci in pv:
        try:
            if not isinstance(uci, str) or not replay.push_uci(uci):
                break
        except ValueError:
            break
        moves.append(uci)
    return tuple(moves), replay
