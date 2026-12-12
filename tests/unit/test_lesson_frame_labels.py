"""Map independent prose labels to local lesson intents without relabelling them."""

from __future__ import annotations

import hashlib
import json
from collections import Counter

import chess
import pytest

from spot64.explanations.lesson_frames import build_lesson_frame_offers, render_lesson_frame_choice
from spot64.explanations.validator import GroundedExplanationValidationError
from tests.unit.test_grounded_wording_labels import _CORPUS, LabelledCase, _lesson_inputs


def _has_root_event(case: LabelledCase, event: str, role: str) -> bool:
    board = chess.Board(case["fen"])
    engine = case["evidence"]
    uci = engine["played_move"] if role == "played" else engine["fast_line"][0]
    move = chess.Move.from_uci(uci)
    if event == "check":
        return board.gives_check(move)
    if event == "capture":
        return board.is_capture(move)
    assert event == "mate"
    board.push(move)
    return board.is_checkmate()


@pytest.mark.asyncio
async def test_frame_mapping_keeps_original_labels_and_their_verified_intents() -> None:
    source = _CORPUS.read_bytes()
    pins = json.loads(_CORPUS.with_name("frame_mapping.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(source).hexdigest() == pins["source_sha256"]
    cases: list[LabelledCase] = [json.loads(line) for line in source.splitlines()]
    covered, uncovered, invalid_ids = (pins[key] for key in ("covered", "uncovered", "invalid_id"))
    assert set(covered).isdisjoint(uncovered)
    manual = set(covered) | set(uncovered) | set(invalid_ids)
    audited = set()
    counts: dict[str, Counter[str]] = {"accept": Counter(), "reject": Counter()}
    menus = {}
    for case in cases:
        case_id = case["id"]
        group = case_id.rsplit("-", 1)[0]
        key = case["fen"], json.dumps(case["evidence"], sort_keys=True)
        if key not in menus:
            diagnosis, evidence = await _lesson_inputs(case)
            menus[key] = build_lesson_frame_offers(diagnosis, evidence, case["fen"])
        menu = menus[key]
        ids = [offer.id for offer in menu.frames]
        choice = {"frames": ids, "opener": None}
        if group in pins["no_trusted_lesson"]:
            assert case_id not in manual and not ids, case_id
            status = "uncovered_fact" if case["label"] == "accept" else "not_offerable"
            reason = "The evidence did not yield a trusted lesson diagnosis."
        elif case["label"] == "accept":
            audited.add(case_id)
            if case_id in covered:
                code, text, prefix = covered[case_id]
                [offer] = [f for f in menu.frames if f.code == code and f.text == text]
                rendered = render_lesson_frame_choice(choice, menu)
                proof = rendered.evidence()[ids.index(offer.id)]
                assert proof.text == text and proof.moves == prefix.split(), case_id
                status, reason = "frame_intent", f"{code}: {text}"
            else:
                status, reason = "uncovered_fact", uncovered[case_id]
        elif case_id in invalid_ids:
            audited.add(case_id)
            event, role = invalid_ids[case_id]
            assert ids and not _has_root_event(case, event, role), case_id
            guessed_id = max(f.id for f in (*menu.frames, *menu.openers)) + 1
            with pytest.raises(
                GroundedExplanationValidationError, match="not offered in that role"
            ):
                render_lesson_frame_choice({**choice, "frames": [*ids, guessed_id]}, menu)
            status, reason = "invalid_id", f"No offered ID for {event} on the {role} move."
        else:
            # The asserted role, moment, score perspective or guarantee is not
            # a choice field. Sending it alongside real IDs rejects the reply.
            with pytest.raises(
                GroundedExplanationValidationError, match="Expected frames and opener only"
            ):
                render_lesson_frame_choice({**choice, "text": case["text"]}, menu)
            status, reason = "not_offerable", case["reason"]
        counts[case["label"]][status] += 1
        print(f"{case_id}: {status}: {reason}")
    assert audited == manual
    assert counts == pins["counts"]
