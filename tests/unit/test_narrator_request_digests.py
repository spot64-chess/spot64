"""Narrator requests built from the fact sheet (#401).

The requests must stay what they were before the fact sheet, and everything a
request lists must name the fact-sheet fact it states.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

import chess
from chess_lesson_spec import Diagnosis

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.board_lines import (
    _candidate_options,
    _template_sentence_claim,
    board_slot_catalogue,
    build_board_lines_facts,
    scored_legal_lines,
    template_board_claims,
)
from spot64.explanations.fact_sheet import (
    BoardFactSheet,
    fact_ids,
    fact_sheet_from_board,
    fact_sheet_from_lesson,
)
from spot64.explanations.facts import build_narrator_facts
from spot64.explanations.lesson_frames import build_lesson_frame_offers
from spot64.explanations.slots import lesson_slot_catalogue
from spot64.explanations.voice import NarratorVoice
from spot64.learning.evidence.models import Evidence
from tests.helpers.narrator.request_digests import FIXTURE, request_digests

ROOT = Path(__file__).parents[2]
POSITIONS = json.loads((ROOT / "benchmarks/narrator/positions.json").read_text(encoding="utf-8"))
BOARD = json.loads((ROOT / "tests/fixtures/analysis_board_lines.json").read_text(encoding="utf-8"))


def _boards() -> list[BoardFactSheet]:
    out = []
    for entry in BOARD["positions"].values():
        board = chess.Board(entry["fen"])
        analysis = EngineAnalysis.from_search(
            board, config=entry["config"], raw_result=entry["raw_result"]
        )
        lines = scored_legal_lines(board, analysis)[:4]
        out.append(fact_sheet_from_board(build_board_lines_facts(board, lines)))
    return out


def test_requests_match_the_recording() -> None:
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    built = request_digests()
    keys = recorded.keys() | built.keys()
    changed = sorted(key for key in keys if recorded.get(key) != built.get(key))
    assert not changed, (
        f"{len(changed)} narrator requests differ from the recording, for example {changed[:5]}. "
        "If the change is meant to reword requests, rerecord with "
        "`uv run python tests/helpers/narrator/request_digests.py`."
    )


def test_every_lesson_slot_and_sentence_names_a_fact_it_may_state() -> None:
    for item in POSITIONS["positions"]:
        diagnosis = Diagnosis(**item["diagnosis"])
        evidence = [Evidence(**e) for e in item["evidence"]]
        sheet = fact_sheet_from_lesson(build_narrator_facts(diagnosis, evidence, item["fen"]))
        ids = set(fact_ids(sheet))
        catalogue = lesson_slot_catalogue(sheet)
        lines = {line.line_id: line for line in sheet.lines}
        allowed: dict[str, set[str]] = {}
        for evidence_item in sheet.evidence:
            # A claim citing this item may state the shared facts, its own facts and
            # the facts of the lines it cites, nothing else.
            facts = {"position", "played", "best", "factors", evidence_item.evidence_id}
            for line_id in evidence_item.line_ids:
                facts |= {line_id, *(f"{line_id}:{m.ply}" for m in lines[line_id].moves)}
            allowed[evidence_item.evidence_id] = ids & facts
            for slot in catalogue.slots_for(evidence_item.evidence_id).values():
                assert slot.fact_id in allowed[evidence_item.evidence_id], (
                    item["position_id"],
                    slot.name,
                )

        offers = build_lesson_frame_offers(diagnosis, evidence, item["fen"])
        for offer in (*offers.frames, *offers.openers):
            if offer.role == "advice":
                assert offer.fact_ids == (), offer.text
            else:
                # The same rule holds for a sentence and the evidence item it cites.
                assert offer.fact_ids, offer.text
                cited = allowed[offer.claim.evidence_ref]
                assert set(offer.fact_ids) <= cited, (item["position_id"], offer.text)


def test_every_board_slot_and_candidate_names_its_own_line() -> None:
    voices: tuple[NarratorVoice, ...] = get_args(NarratorVoice)
    for sheet in _boards():
        ids = set(fact_ids(sheet))
        catalogue = board_slot_catalogue(sheet)
        for line in sheet.lines:
            for slot in catalogue.slots_for(line.line_id).values():
                assert slot.fact_id in ids, slot.name
                assert slot.fact_id.split(":")[0] == line.line_id, slot.name
        originals = [
            _template_sentence_claim(claim) for claim in template_board_claims(sheet).claims
        ]
        for voice in voices:
            options = _candidate_options(sheet, originals, voice)
            assert list(options) == [line.line_id for line in sheet.lines]
