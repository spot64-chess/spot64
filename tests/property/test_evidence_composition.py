"""Producer properties for engine-shaped evidence and saved motif proofs."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict

import chess
import pytest
from hypothesis import given, note
from hypothesis import strategies as st
from hypothesis.strategies import DataObject

from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.diagnosis.models import LearningOpportunity, PlayerContext
from spot64.learning.evidence.composer import compose_candidate_evidence
from spot64.learning.evidence.models import Evidence
from spot64.learning.evidence.motifs import CAPABILITIES
from spot64.learning.evidence.support import validated_motif_line
from spot64.learning.plugins.interfaces import PatternDetector
from spot64.learning.plugins.registry import PluginKind, PluginRegistry
from tests.property.profiles import property_settings
from tests.property.strategies import (
    LessonSearch,
    SearchLine,
    allowed_mate_search,
    lesson_search,
    motif_search,
)

_REGISTRY = PluginRegistry()
register_seeded_detectors(_REGISTRY)
DETECTOR_CODES = _REGISTRY.names(kind=PluginKind.PATTERN_DETECTOR)
PLAYER = PlayerContext(player_id="property-player")


def detector_for(code: str) -> PatternDetector:
    detector = _REGISTRY.get(kind=PluginKind.PATTERN_DETECTOR, name=code)
    assert isinstance(detector, PatternDetector)
    return detector


def opportunity_for(search: LessonSearch, before: float, after: float) -> LearningOpportunity:
    board = chess.Board(search.fen)
    return LearningOpportunity(
        opportunity_id="property-opportunity",
        position_id="property-position",
        player_id=PLAYER.player_id,
        played_move=board.san(chess.Move.from_uci(search.played)),
        engine_eval_before=before,
        engine_eval_after=after,
    )


def compose(search: LessonSearch) -> list[Evidence]:
    before = chess.Board(search.fen)
    after = before.copy(stack=False)
    played = chess.Move.from_uci(search.played)
    san = before.san(played)
    after.push(played)

    def analysis(board: chess.Board, lines: list[SearchLine], nodes: int) -> EngineAnalysis:
        return EngineAnalysis.from_search(
            board,
            raw_result=[dict(line) for line in lines],
            config={"nodes": nodes, "multipv": max(1, len(lines))},
        )

    return compose_candidate_evidence(
        before_board=before,
        after_board=after,
        history_san=[san],
        initial_fen=search.fen,
        position_id="property-position",
        fast_analysis=analysis(before, search.fast, 10_000),
        reply_analysis=analysis(after, search.reply, 10_000),
        focused_analysis=analysis(after, search.focused, 1_000_000),
        mate_source_analysis=(
            analysis(before, search.mate_source, 1_000_000)
            if search.mate_source is not None
            else None
        ),
        played_move=san,
        swing_cp=search.swing_cp,
        stockfish_swing_cp=search.swing_cp,
        analysis_depth=search.depth,
    )


def note_case(family: str, search: LessonSearch, *, expected: str, **fields: object) -> None:
    note(
        json.dumps(
            {
                "property": family,
                "name": "shrunk-example",
                **asdict(search),
                "expected": expected,
                **fields,
            }
        )
    )


def _replays(fen: str, line: list[str]) -> None:
    replay = chess.Board(fen)
    for uci in line:
        move = chess.Move.from_uci(uci)
        assert move in replay.legal_moves, (fen, line, uci)
        replay.push(move)


def check_composer(search: LessonSearch) -> None:
    evidence = compose(search)
    assert any(item.kind == "engine_analysis" for item in evidence)
    after = chess.Board(search.fen)
    after.push_uci(search.played)
    for item in evidence:
        payload = item.payload
        assert payload["before_fen"] == search.fen
        assert payload["after_fen"] == after.fen()
        for field, line in payload.items():
            if not field.endswith("_line"):
                continue
            # An allowed mate proves the opponent's reply; a back-rank motif
            # proves an alternative for the learner at the decision position.
            before = field == "fast_line" or (
                field == "mating_line" and item.kind == "missed_tactic"
            )
            assert before or field in ("proving_line", "mating_line", "focused_line"), field
            _replays(payload["before_fen" if before else "after_fen"], line)
        for field, root in (
            ("mate_source_multipv", "before_fen"),
            ("focused_multipv", "after_fen"),
        ):
            for entry in payload.get(field, ()):
                _replays(payload[root], entry["pv"])
        for code in CAPABILITIES:
            validated = validated_motif_line(code, payload, payload["played_move"])
            assert validated is None or validated == payload["fast_line"]


async def check_motif_round_trip(search: LessonSearch, code: str) -> None:
    evidence = compose(search)
    motif_ids = {
        item.evidence_id
        for item in evidence
        if item.kind == "missed_tactic" and f"tactics.{item.payload.get('tactic_type')}" == code
    }
    assert motif_ids, f"The known {code} proof was lost by composition"
    # Keep independently converting the two integer-cp values, just as the producer does.
    before_cp = search.fast[0].get("score_cp", 0)
    opportunity = opportunity_for(search, before_cp / 100, (before_cp - search.swing_cp) / 100)
    candidates = await detector_for(code).detect(opportunity, evidence, PLAYER)
    assert motif_ids <= {ref for candidate in candidates for ref in candidate.evidence_ids}


# max_examples: 100 in ci, 1,000 in explore. Include both kinds of saved mating line.
@property_settings()
@given(search=st.one_of(lesson_search(), allowed_mate_search(), motif_search("tactics.back_rank")))
def test_composer_replays_saved_lines(search: LessonSearch) -> None:
    note_case("composer_lines", search, expected="legal_payload_lines")
    check_composer(search)


# max_examples per motif: 100 in ci, 1,000 in explore.
@pytest.mark.parametrize("code", tuple(CAPABILITIES))
@property_settings()
@given(data=st.data())
def test_composed_motif_is_detected(code: str, data: DataObject) -> None:
    search = data.draw(motif_search(code))
    note_case("motif_round_trip", search, expected="detected", code=code)
    asyncio.run(check_motif_round_trip(search, code))
