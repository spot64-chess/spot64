"""Blind scoring for the preregistered lesson sentence-choice studies."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from math import comb
from pathlib import Path
from random import SystemRandom
from typing import Any

from benchmarks.narrator.run_benchmark import BUILT_IN, Position, _sha256
from benchmarks.narrator.voice.blind import Row, join
from benchmarks.narrator.voice.render import render
from spot64.explanations.fact_sheet import fact_sheet_from_lesson
from spot64.explanations.facts import build_narrator_facts
from spot64.explanations.voice import NarratorVoice

BRIEF = """Judge each comment on its own, using only its two board views and the supplied facts.
Do not look for the source of the comment or open anything outside this folder.
The facts describe the learner's move and alternatives; a move in an alternative did not occur.

faithful: true only if every chess statement is supported; if in doubt, false.
Count an invented claim, wrong move, wrong role, wrong side or nonsense as false.
Allow a turn of phrase that restates supported facts. An empty comment is not faithful.
error: if not faithful, quote the false words and explain why in up to 15 words; otherwise "".
lively: 1 = flat restatement, 2 = some colour or a clear story, 3 = vivid.
clear: 1 = hard to follow, 2 = understandable with effort, 3 = clear at once to a club player.
jargon: true for chess jargon or abstract terms a club player would not use, or evaluation numbers.

Return judgements.json as a JSON list, one object per item, with exactly these fields:
id, faithful, error, lively, clear, jargon. Use the id from the item, not from its position.
Complete the whole sheet without seeing the key. Give every item its own reading.
"""


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def make_panel(
    positions: Sequence[Position], records: Mapping[NarratorVoice, Sequence[Row]]
) -> tuple[dict[str, Any], dict[str, Row]]:
    """One card per exact text at a position; only the key records its arms."""
    ids = {p.position_id: f"P{i:02}" for i, p in enumerate(positions, 1)}
    games = {ids[p.position_id]: p.game_id for p in positions}
    evidence = {}
    for position in positions:
        facts = build_narrator_facts(position.diagnosis, position.evidence, position.fen)
        payload = position.evidence[0].payload
        evidence[ids[position.position_id]] = {
            "before_move": render(payload["before_fen"]),
            "after_move": render(payload["after_fen"]),
            "facts": fact_sheet_from_lesson(facts).model_dump(
                mode="json", exclude={"position": {"fen"}}
            ),
        }
    arms_by_text: dict[tuple[str, str], list[str]] = {}
    for voice, rows in records.items():
        for row in rows:
            if row["run"] == 0:
                cell = (ids[row["position_id"]], row["explanation_text"] or "")
                arms_by_text.setdefault(cell, []).append(f"{voice}/{row['model']}")
    cells = list(arms_by_text)
    # No public seed or arm-size blocks: position and wording are the only cues.
    SystemRandom().shuffle(cells)
    items = []
    key = {}
    for i, (position_id, comment) in enumerate(cells, 1):
        item = f"J{i:04}"
        items.append({"id": item, "position": position_id, "comment": comment})
        key[item] = {
            "position": position_id,
            "game": games[position_id],
            "arms": arms_by_text[position_id, comment],
        }
    return {"positions": evidence, "items": items}, key


def write_panel(
    out: Path, positions: Sequence[Position], records: Mapping[NarratorVoice, Sequence[Row]]
) -> tuple[Path, Path]:
    """Write the judge's folder and the key, and return the sheet and the key."""
    sheet, key = make_panel(positions, records)
    folder = out / "judge"
    folder.mkdir()
    items = folder / "items.json"
    write_json(items, sheet)
    (folder / "brief.txt").write_text(BRIEF, encoding="utf-8")
    key_path = out / "blind-key.json"
    write_json(key_path, {"items_sha256": _sha256(items), "items": key})
    return items, key_path


def _lower_binomial(k: int, n: int, tail: float) -> float:
    """Exact one-tail binomial lower limit by inversion (at most 32 pairs)."""
    if k == 0:
        return 0.0
    low, high = 0.0, 1.0
    for _ in range(48):
        p = (low + high) / 2
        probability = sum(comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1))
        if probability < tail:
            low = p
        else:
            high = p
    return low


def paired_result(
    outcomes: dict[str, bool], baseline: dict[str, bool], games: dict[str, str], alpha: float
) -> Row:
    if outcomes.keys() != baseline.keys():
        raise ValueError("Blind comparison must cover the same positions in both arms")
    wins = losses = 0
    n = len(baseline)
    net: Counter[str] = Counter()
    for p, success in outcomes.items():
        delta = int(success) - int(baseline[p])
        wins += delta > 0
        losses += delta < 0
        net[games[p]] += delta
    game_wins = sum(v > 0 for v in net.values())
    game_losses = sum(v < 0 for v in net.values())
    discordant = game_wins + game_losses
    low = _lower_binomial(game_wins, discordant, alpha / 2)
    high = 1 - _lower_binomial(game_losses, discordant, alpha / 2)
    return {
        "n": n,
        "wins": wins,
        "losses": losses,
        "ties": n - wins - losses,
        "rate_difference": (wins - losses) / n,
        "game_wins": game_wins,
        "game_losses": game_losses,
        "game_ties": len(net) - discordant,
        "win_share": game_wins / discordant if discordant else None,
        "win_share_interval": [low, high],
    }


def score_panel(
    out: Path, judgements_path: Path, expect: Mapping[str, int], model_count: int
) -> dict[str, Any]:
    key = json.loads((out / "blind-key.json").read_text(encoding="utf-8"))
    items_path = out / "judge" / "items.json"
    if key["items_sha256"] != _sha256(items_path):
        raise ValueError("The blind sheet changed after the key was written")
    items = json.loads(items_path.read_text(encoding="utf-8"))["items"]
    missing_text = {item["id"] for item in items if not item["comment"]}
    judgements = json.loads(judgements_path.read_text(encoding="utf-8"))
    fields = {"id", "faithful", "error", "lively", "clear", "jargon"}
    if not isinstance(judgements, list) or any(
        not isinstance(row, dict) or set(row) != fields or not isinstance(row["error"], str)
        for row in judgements
    ):
        raise ValueError("Each judgement must have exactly the six rubric fields")
    by_arm: dict[str, dict[str, Row]] = {}
    games: dict[str, str] = {}
    for judged in join(key["items"], judgements):
        games[judged["position"]] = judged["game"]
        if judged["id"] in missing_text and judged["faithful"]:
            raise ValueError(f"{judged['id']}: an empty comment cannot be faithful")
        for arm in judged["arms"]:
            scores = by_arm.setdefault(arm, {})
            if judged["position"] in scores:
                raise ValueError(f"Duplicate blind score for {arm} at one position")
            scores[judged["position"]] = judged
    if {arm: len(rows) for arm, rows in by_arm.items()} != expect:
        raise ValueError("The blind sheet does not cover every preregistered comparison arm")
    success = {
        arm: {p: row["faithful"] and row["lively"] >= 2 for p, row in scores.items()}
        for arm, scores in by_arm.items()
    }
    comparisons = {}
    for arm, outcomes in sorted(success.items()):
        voice, model = arm.split("/", 1)
        if model == BUILT_IN:
            continue
        comparisons[arm] = {
            "against_built_in": paired_result(
                outcomes,
                success[f"{voice}/{BUILT_IN}"],
                games,
                0.05 / model_count if voice == "coach" else 0.05,
            )
        }
        if voice != "coach":
            comparisons[arm]["against_coach"] = paired_result(
                outcomes, success[f"coach/{model}"], games, 0.05
            )
    return {
        "judgements_sha256": _sha256(judgements_path),
        "scores": {
            arm: {
                "n": len(scores),
                "faithful": sum(row["faithful"] for row in scores.values()),
                "faithful_and_lively": sum(success[arm].values()),
                "mean_clear": sum(row["clear"] for row in scores.values()) / len(scores),
                "jargon": sum(row["jargon"] for row in scores.values()),
            }
            for arm, scores in sorted(by_arm.items())
        },
        "comparisons": comparisons,
    }
