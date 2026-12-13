"""Digests of every narrator request built from the recorded positions.

Usage: ``uv run python tests/helpers/narrator/request_digests.py`` rewrites
``tests/fixtures/narrator_request_digests.json``. ``test_narrator_request_digests``
fails when a request differs from the recording, so a change that should not
reword any request (such as building requests from the fact sheet, #401) can
prove it. Record on the base commit, then compare on the change.

Requests covered, in every narrator voice:

- ``lesson-slots``: the hosted lesson request (system prompt and slot list);
- ``lesson-frames``: the local lesson sentence menu, plus each offer's claim
  and proof, which a chosen sentence is saved with;
- ``board``: the Analysis Board candidate menu for 1 to 4 lines, and the
  follow-up menu without the first candidate.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import get_args

import chess
from chess_lesson_spec import Diagnosis

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.assembly import _explanation_request, _lesson_frame_request
from spot64.explanations.board_lines import (
    _candidate_options,
    _candidate_request,
    _template_sentence_claim,
    board_lines_request,
    build_board_lines_facts,
    scored_legal_lines,
    template_board_claims,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board, fact_sheet_from_lesson
from spot64.explanations.facts import build_narrator_facts
from spot64.explanations.lesson_frames import build_lesson_frame_offers
from spot64.explanations.voice import NarratorVoice
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest
from spot64.providers.llm.contracts import FrameChoiceRequest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests/fixtures/narrator_request_digests.json"
VOICES: tuple[NarratorVoice, ...] = get_args(NarratorVoice)


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:16]


def _request_digest(request: ExplanationRequest | FrameChoiceRequest) -> str:
    return _digest(request.model_dump_json())


def request_digests() -> dict[str, str]:
    out: dict[str, str] = {}
    raw = json.loads((ROOT / "benchmarks/narrator/positions.json").read_text(encoding="utf-8"))
    for item in raw["positions"]:
        diagnosis = Diagnosis(**item["diagnosis"])
        evidence = [Evidence(**e) for e in item["evidence"]]
        sheet = fact_sheet_from_lesson(build_narrator_facts(diagnosis, evidence, item["fen"]))
        offers = build_lesson_frame_offers(diagnosis, evidence, item["fen"])
        proofs = [
            f"{frame.id} {frame.code} {frame.role} {frame.claim.model_dump_json()} {frame.proof!r}"
            for frame in (*offers.frames, *offers.openers)
        ]
        for voice in VOICES:
            key = f"{item['position_id']}/{voice}"
            out[f"lesson-slots/{key}"] = _request_digest(_explanation_request(sheet, voice))
            menu = _request_digest(_lesson_frame_request(offers, voice))
            out[f"lesson-frames/{key}"] = _digest(menu, *proofs)
    board_raw = json.loads(
        (ROOT / "tests/fixtures/analysis_board_lines.json").read_text(encoding="utf-8")
    )
    for name, entry in board_raw["positions"].items():
        board = chess.Board(entry["fen"])
        analysis = EngineAnalysis.from_search(
            board, config=entry["config"], raw_result=entry["raw_result"]
        )
        lines = scored_legal_lines(board, analysis)
        for count in range(1, min(4, len(lines)) + 1):
            board_sheet = fact_sheet_from_board(build_board_lines_facts(board, lines[:count]))
            originals = [
                _template_sentence_claim(claim)
                for claim in template_board_claims(board_sheet).claims
            ]
            for voice in VOICES:
                key = f"board/{name}/{count}/{voice}"
                out[key] = _request_digest(board_lines_request(board_sheet, voice))
                if len(originals) > 1:
                    rest = _candidate_options(board_sheet, originals[1:], voice)
                    out[f"{key}/rest"] = _request_digest(_candidate_request(rest, voice))
    return out


if __name__ == "__main__":
    FIXTURE.write_text(
        json.dumps(request_digests(), indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {FIXTURE}")
