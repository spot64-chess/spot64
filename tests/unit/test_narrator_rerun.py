from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from benchmarks.narrator import rerun, rerun_blind
from benchmarks.narrator.run_benchmark import (
    BUILT_IN,
    _read,
    built_in_row,
    load_config,
    write_summary,
)


@pytest.mark.asyncio
async def test_dry_run_produces_one_identical_builtin_per_position_and_voice(
    tmp_path: Path,
) -> None:
    study = rerun.load_study()
    await rerun.dry(study, tmp_path)
    expected = {p.position_id for p in study.positions}
    by_voice = {}
    for voice in rerun.VOICES:
        rows = [r for r in _read(tmp_path / f"built-in_{voice}.jsonl") if r["record"] == "run"]
        assert len(rows) == len(expected)
        assert {r["position_id"] for r in rows} == expected
        assert all(r["explanation_text"] and r["prompt_sha256"] is None for r in rows)
        by_voice[voice] = {r["position_id"]: r["explanation_text"] for r in rows}
    assert by_voice["coach"] == by_voice["terse"] == by_voice["playful"]
    report = json.loads((tmp_path / "dry.json").read_text())
    for voice in rerun.VOICES:
        metrics = report["shown_text"][voice][BUILT_IN]
        assert metrics["n"] == len(expected)
        assert 0 < metrics["coverage"] <= 1
    items = json.loads((tmp_path / "judge" / "items.json").read_text())["items"]
    assert len(items) == len(expected)
    assert {p.name for p in (tmp_path / "judge").iterdir()} == {"brief.txt", "items.json"}


@pytest.mark.asyncio
async def test_blind_panel_merges_a_fallback_with_builtin_and_scores_by_text(
    tmp_path: Path,
) -> None:
    position = rerun.load_study().positions[0]
    row = await built_in_row(position, "coach")
    novel = "Here is the fixed fixture's distinct wording."
    rerun_blind.write_panel(
        tmp_path,
        [position],
        {
            "coach": [
                row,
                row | {"model": "other", "outcome": "fallback"},
                row | {"model": "different", "outcome": "accepted", "explanation_text": novel},
                row
                | {
                    "model": "different",
                    "outcome": "accepted",
                    "run": 1,
                    "explanation_text": "Omit this repeat.",
                },
            ]
        },
    )
    items = json.loads((tmp_path / "judge" / "items.json").read_text())["items"]
    assert len(items) == 2
    assert all(set(r) == {"id", "position", "comment"} for r in items)
    assert {r["comment"] for r in items} == {row["explanation_text"], novel}
    judgements = tmp_path / "judge" / "judgements.json"
    rerun_blind.write_json(
        judgements,
        [
            {
                "id": item["id"],
                "faithful": True,
                "error": "",
                "clear": 3,
                "jargon": False,
                "lively": 3 if item["comment"] == novel else 1,
            }
            for item in items
        ],
    )
    result = rerun_blind.score_panel(
        tmp_path, judgements, {f"coach/{name}": 1 for name in (BUILT_IN, "other", "different")}, 2
    )
    assert result["scores"]["coach/other"] == result["scores"][f"coach/{BUILT_IN}"]
    assert result["comparisons"]["coach/other"]["against_built_in"]["ties"] == 1
    comparison = result["comparisons"]["coach/different"]["against_built_in"]
    assert comparison["wins"] == 1
    assert comparison["win_share_interval"][0] < 0.5


@pytest.mark.asyncio
async def test_measured_panel_keeps_the_incumbent_but_drops_other_coach_failures(
    tmp_path: Path,
) -> None:
    study = rerun.load_study()
    position = study.positions[0]
    study = replace(study, positions=[position])
    incumbent = study.incumbent
    failing_voice = next(name for name in study.voice_models if name != incumbent)
    passing = "praxis-2b"
    over_budget = "gemma4-12b"
    metrics = {
        "delivered_coverage": 0.60,
        "grounding_pass_rate": 0.70,
        "thinking_calls": 0,
        "latency_p95_s": 3,
        "vram_model_gib": 4,
    }
    rerun_blind.write_json(
        tmp_path / "summary_coach.json",
        {
            "models": {
                passing: metrics,
                failing_voice: metrics | {"delivered_coverage": 0.59},
                incumbent: metrics | {"grounding_pass_rate": 0.69},
                over_budget: metrics | {"vram_model_gib": 4.01},
            }
        },
    )
    builtin = await built_in_row(position, "coach")
    records = {
        voice: [
            builtin,
            *(
                builtin | {"model": model.name, "explanation_text": f"{voice}: {model.name}"}
                for model in study.arms(voice).models
            ),
        ]
        for voice in rerun.VOICES
    }
    arms, panel = rerun._write_measured_panel(study, tmp_path, records)
    assert arms == {
        "coach": [BUILT_IN, passing, incumbent],
        "terse": [BUILT_IN, incumbent],
        "playful": [BUILT_IN, incumbent],
    }
    sheet = json.loads((tmp_path / "judge" / "items.json").read_text())
    assert {item["comment"] for item in sheet["items"]} == {
        builtin["explanation_text"],
        f"coach: {passing}",
        f"coach: {incumbent}",
        f"terse: {incumbent}",
        f"playful: {incumbent}",
    }
    digests = rerun._digests(tmp_path, panel)
    assert digests.keys() == {"judge/items.json", "blind-key.json"}
    rerun_blind.write_json(tmp_path / "complete.json", {"sha256": digests})
    key = tmp_path / "blind-key.json"
    key.write_text(key.read_text().replace(incumbent, passing))
    with pytest.raises(ValueError, match=r"blind-key\.json: SHA-256"):
        rerun.score(study, tmp_path, tmp_path / "judgements.json")


def test_a_model_that_never_answers_does_not_stop_the_summary(tmp_path: Path) -> None:
    """The measurement runs once and can't resume, so a crash here would lose it."""
    root = Path(__file__).resolve().parents[2] / "benchmarks/narrator"
    rows = _read(root / "results/runs_20261127_220133.jsonl")
    silent = "gemma4-12b"
    for row in rows:
        if row["record"] == "run" and row["model"] == silent:
            row["latency_s"] = None
    sink = tmp_path / "runs_silent.jsonl"
    sink.write_text("".join(json.dumps(row) + "\n" for row in rows))
    summary, table = write_summary(sink, load_config(root / "narrator.toml"))
    metrics = json.loads(summary.read_text())["models"]
    assert metrics[silent]["within_production_limit_rate"] is None
    assert metrics["gemma4-e4b"]["within_production_limit_rate"] is not None
    assert f"| {silent} |" in table.read_text()


def test_setup_rejects_a_moved_library_tag_before_measurement() -> None:
    study = rerun.load_study()
    installed = {
        f"{m.served_name}:latest": study.pins.get(m.name, m.sha256 or "")
        for m in study.config.models
    }
    assert rerun._served_pins(study, installed)["qwen3.5-2b"] == study.pins["qwen3.5-2b"]
    installed["spot64-bench-qwen3.5-2b:latest"] = "f" * 64
    with pytest.raises(ValueError, match=r"qwen3\.5-2b: Ollama digest .* != preregistered"):
        rerun._served_pins(study, installed)


def test_recommendation_requires_both_blind_gain_and_the_technical_bar() -> None:
    n = 32
    baseline = {str(i): False for i in range(n)}
    games = {position: str(i // 2) for i, position in enumerate(baseline)}
    gains = rerun_blind.paired_result(dict.fromkeys(baseline, True), baseline, games, 0.05 / 11)
    assert gains["ties"] == 0
    assert gains["game_wins"] == n // 2
    assert gains["win_share_interval"][0] == pytest.approx((0.05 / 22) ** (2 / n))
    ties = rerun_blind.paired_result(baseline, baseline, games, 0.05 / 11)
    passing: dict[str, Any] = {
        "delivered_coverage": 0.60,
        "grounding_pass_rate": 0.70,
        "thinking_calls": 0,
        "latency_p95_s": 3,
        "vram_model_gib": 4,
    }
    metrics = {
        "large": passing | {"vram_model_gib": 4.01},
        "current": passing,
        "small": passing | {"vram_model_gib": 3},
    }
    comparisons = {
        "coach/current": {"against_built_in": ties},
        "coach/small": {"against_built_in": ties},
    }
    initial = rerun.recommendation(metrics, comparisons, "current")
    assert initial["default"] == BUILT_IN
    assert initial["smallest_passing_above_4_gib"] == "large"
    comparisons["coach/current"]["against_built_in"] = gains
    assert rerun.recommendation(metrics, comparisons, "current")["decision"] == "keep incumbent"
    comparisons["coach/small"]["against_built_in"] = gains
    assert rerun.recommendation(metrics, comparisons, "current")["default"] == "small"
    metrics["small"] = metrics["small"] | {"delivered_coverage": 0.599}
    assert rerun.recommendation(metrics, comparisons, "current")["default"] == "current"
