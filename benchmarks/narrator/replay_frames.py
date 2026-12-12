"""Pin the offered sentences, proofs and explicit slot facts on the archived runs.

No engine or model runs. This counts facts that the old validator accepted and
that the bounded menu can express. It does not count unmarked prose as a fact,
judge paraphrases, or assume a model would choose the matching sentences.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from chess_lesson_spec import ExplanationClaim

from benchmarks.narrator.replay_grounding import (
    RESULTS,
    ROOT,
    _records,
    checked_positions_file,
    positions_by_id,
    stored_claim,
)
from benchmarks.narrator.run_benchmark import ContextBuilder, _resolve
from spot64.explanations.lesson_frames import (
    LessonFrameOffer,
    LessonFrameOffers,
    build_lesson_frame_offers,
    render_lesson_frame_choice,
)
from spot64.explanations.slots import Slot, SlotCatalogue, slot_names
from spot64.explanations.validator import (
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.providers.llm.contracts import GeneratedExplanation

_EVENTS = {"capture", "check", "mate", "threat", "promotion", "castle"}
_PAWNS = re.compile(r"([+-]\d+\.\d{2}) pawns")
_COMPARISON = re.compile(r"your score for (.+) is (\d+\.\d{2}) pawns (higher|lower) than .+")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _digest(data: object) -> str:
    return _sha(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _normalize(text: str) -> str:
    return (
        text.casefold()
        .replace("’", "'")
        .replace("for the learner", "for you")
        .replace("for the opponent", "for your opponent")
        .strip(" .")
    )


def _factor_supported(
    slot: Slot, points: Mapping[str, tuple[str, ...]], menu: LessonFrameOffers
) -> bool:
    _, _, text = _normalize(slot.value).partition(", ")
    if slot.name.endswith(":played"):
        played = points.get("played")
        return any(
            frame.code == "F1"
            and frame.claim.line == played
            and frame.proof.premises[0].source == slot.source
            and _normalize(frame.text).partition(", ")[2] == text
            for frame in menu.frames
        )
    comparison = _COMPARISON.fullmatch(text)
    if comparison is None:
        return False
    name, amount, direction = comparison.groups()
    delta = Decimal(amount) * (1 if direction == "higher" else -1)
    by_id = {frame.id: frame for frame in menu.frames}
    for ids in menu.factor_pairs:
        played_frame, best_frame = (by_id[id_] for id_ in ids)
        values: list[Decimal] = []
        for point, frame in (("played", played_frame), ("best", best_frame)):
            prefix = points.get(point)
            premise = frame.proof.premises[0]
            _, _, contribution = _normalize(frame.text).partition(f"your score for {name} is ")
            value = _PAWNS.search(contribution)
            if value is None or premise.moves != prefix or premise.source != slot.source:
                break
            values.append(Decimal(value[1]))
        # Each displayed absolute value and the old delta were rounded separately.
        if len(values) == 2 and abs(values[0] - values[1] - delta) <= Decimal("0.01"):
            return True
    return False


def _score_gap(slot: Slot, frames: Sequence[LessonFrameOffer]) -> bool:
    delta = Decimal(slot.value.split()[0])
    for frame in frames:
        if frame.code == "E1" and frame.claim.line == slot.anchor:
            numbers = list(map(Decimal, _PAWNS.findall(frame.text)))
            if len(numbers) == 2 and numbers[0] - numbers[1] == delta:
                return True
    return False


def _frame_covers(slot: Slot, evidence_id: str, frame: LessonFrameOffer) -> bool:
    kind = slot.name.partition(":")[0]
    text, value = _normalize(frame.text), _normalize(slot.value)
    prefix, line = slot.citation, frame.claim.line
    match kind:
        case "played" | "best":
            if kind == "played":
                moments = {"played", "after", "played_quiet"}
            else:
                moments = {"best", "best_quiet"}
            return bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text)) and any(
                p.moment in moments and p.moves[:1] == prefix for p in frame.proof.premises
            )
        case "line":
            return (
                bool(prefix) and line[: len(prefix)] == prefix and frame.code in {"R2", "D6", "G1"}
            )
        case "move":
            return (
                line == prefix
                and frame.code in {"R1", "R2", "D4", "D6"}
                and bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text))
            )
        case "eval_before":
            return frame.code in {"E1", "E2a", "E4"} and value in text
        case "eval_after":
            return frame.code in {"E1", "E2b"} and line == slot.anchor and value in text
        case "mistake":
            return frame.code == "L1" and value.replace("allowed checkmate", "allowed mate") in text
        case "tactic":
            return frame.code in {"D5", "L2"} and frame.claim.evidence_ref == evidence_id
        case "mate_in":
            return frame.code == "D6" and value in text and frame.claim.evidence_ref == evidence_id
        case "material_gain":
            amount = value.removeprefix("a material swing of ")
            return (
                frame.code == "G1"
                and f"the material swing is {amount} in" in text
                and frame.claim.evidence_ref == evidence_id
            )
    if kind not in _EVENTS or not prefix:
        return False
    if line == prefix and value in text:
        return True
    # These detector leads name the same captured piece on the opponent's reply,
    # but use "wins ... in the exchange" or a participial phrase.
    _, _, captured = value.partition(" captures ")
    return (
        kind == "capture"
        and frame.code in {"D1", "D4"}
        and len(prefix) == 2
        and line[:2] == prefix
        and bool(captured)
        and captured in text
    )


def _preserved(
    claims: Sequence[ExplanationClaim],
    checked: Sequence[ExplanationClaim],
    catalogue: SlotCatalogue,
    menu: LessonFrameOffers,
) -> bool:
    for original, final in zip(claims, checked, strict=True):
        names = slot_names(original.text)
        if not names:
            return False
        slots = catalogue.slots_for(final.evidence_ref)
        for name in names:
            slot = slots[name]
            if name.startswith("factor:"):
                present = _factor_supported(
                    slot, catalogue.factor_points.get(final.evidence_ref, {}), menu
                )
            elif name == "eval_diff":
                present = _score_gap(slot, menu.frames)
            else:
                present = any(_frame_covers(slot, final.evidence_ref, f) for f in menu.frames)
            if not present:
                return False
    return True


def _reject_probes(menu: LessonFrameOffers) -> dict[str, str]:
    if not menu.frames:
        return {}
    lead = menu.detector_lead_id
    first = lead if lead is not None else menu.frames[0].id
    unknown = max(f.id for f in (*menu.frames, *menu.openers)) + 1
    probes: dict[str, object] = {
        "unknown_id": {"frames": [first, unknown, unknown], "opener": None},
        "prose": {"claims": [{"text": "{capture:best} lures and wins the queen."}]},
    }
    if menu.factor_pairs:
        left, _ = menu.factor_pairs[0]
        probes["half_pair"] = {"frames": [first, left, left], "opener": None}
    paired = {id_ for pair in menu.factor_pairs for id_ in pair}
    other = next((f.id for f in menu.frames if f.id != lead and f.id not in paired), None)
    if lead is not None and other is not None:
        probes["missing_lead"] = {"frames": [other, other], "opener": None}
    outcomes: dict[str, str] = {}
    for name, reply in probes.items():
        try:
            render_lesson_frame_choice(reply, menu)
        except GroundedExplanationValidationError as error:
            outcomes[name] = f"{error.reason}: {error}"
        else:
            outcomes[name] = "accepted"
    return outcomes


def _menu_pin(menu: LessonFrameOffers) -> dict[str, Any]:
    offers = (*menu.frames, *menu.openers)
    proofs = []
    if menu.frames:
        ids = [f.id for f in menu.frames]
        opener = menu.openers[0].id if menu.openers else None
        # The proof pin must be unchanged when the reply repeats the first ID.
        rendered = render_lesson_frame_choice({"frames": [*ids, ids[0]], "opener": opener}, menu)
        proofs = [proof.model_dump(mode="json", exclude={"text"}) for proof in rendered.evidence()]
        proofs.extend(
            frame.proof.evidence(menu.origin_fen, frame.claim.line).model_dump(
                mode="json", exclude={"text"}
            )
            for frame in menu.openers[1:]
        )
    return {
        "count": len(offers),
        "offers_sha256": _digest([(f.id, f.code, f.role, _sha(f.text)) for f in offers]),
        "proofs_sha256": _digest(
            {"choices": proofs, "claim_lines": [f.claim.line for f in offers]}
        ),
        "lead": menu.detector_lead_id,
        "pairs": [list(pair) for pair in menu.factor_pairs],
    }


def replay_frames(results: Path = RESULTS, root: Path = ROOT) -> dict[str, Any]:
    archives: dict[str, str] = {}
    position_sets = {}
    menus: dict[tuple[str, str], LessonFrameOffers] = {}
    accepted: list[tuple[str, int]] = []
    preserved: list[tuple[str, int]] = []
    by_code: dict[str, Counter[str]] = {}
    for path in sorted(results.glob("runs_*.jsonl")):
        records = _records(path)
        header = next(records)
        positions_file = checked_positions_file(header, root)
        if positions_file is None:
            continue
        key = header["positions_file"]
        if key not in position_sets:
            position_sets[key] = positions_by_id(positions_file)
        positions = position_sets[key]
        build_context = cast(ContextBuilder, _resolve(header["pipeline"]["grounding_context"]))
        contexts = {}
        for row, record in enumerate(records):
            if record.get("record") != "run" or "slots_used" not in record:
                continue
            archives[path.name] = key
            position_id = record["position_id"]
            position = positions[position_id]
            menu_key = key, position_id
            if menu_key not in menus:
                menus[menu_key] = build_lesson_frame_offers(
                    position.diagnosis, position.evidence, position.fen
                )
            claims = tuple(stored_claim(stored) for stored in record["claims"])
            if not claims:
                continue
            if position_id not in contexts:
                contexts[position_id] = build_context(
                    position.diagnosis, position.evidence, position.fen
                )
            context = contexts[position_id]
            try:
                checked = validate_generated_explanation(
                    GeneratedExplanation(claims=claims), context
                )
            except GroundedExplanationValidationError:
                continue
            accepted.append((path.name, row))
            counts = by_code.setdefault(position.code, Counter())
            counts["accepted"] += 1
            if context.slots is not None and _preserved(
                claims, checked.claims, context.slots, menus[menu_key]
            ):
                preserved.append((path.name, row))
                counts["preserved"] += 1
    probes: dict[str, Counter[str]] = {}
    menu_pins: dict[str, dict[str, Any]] = {}
    for (positions_key, position_id), menu in sorted(menus.items()):
        menu_pins.setdefault(positions_key, {})[position_id] = _menu_pin(menu)
        for name, reason in _reject_probes(menu).items():
            probes.setdefault(name, Counter())[reason] += 1
    return {
        "archives": archives,
        "menus": menu_pins,
        "preservation": {
            "accepted": len(accepted),
            "accepted_sha256": _digest(accepted),
            "preserved": len(preserved),
            "preserved_sha256": _digest(preserved),
            "by_code": by_code,
        },
        "rejections": probes,
    }


if __name__ == "__main__":
    print(json.dumps(replay_frames(), ensure_ascii=False, indent=2, sort_keys=True))
