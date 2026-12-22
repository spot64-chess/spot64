"""Run the preregistered narrator studies or exercise their offline path."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import tomllib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx

from benchmarks.narrator import rerun_blind
from benchmarks.narrator.run_benchmark import (
    BUILT_IN,
    MODELFILES,
    REPO_ROOT,
    BenchConfig,
    Position,
    _append,
    _foreign_loaded,
    _git,
    _gpu_name,
    _ollama_versions,
    _read,
    _sha256,
    built_in_row,
    load_config,
    load_positions,
    pipeline_identity,
    run,
    setup_models,
    summarize,
    write_summary,
)
from benchmarks.narrator.voice.blind import Row
from spot64.explanations.voice import NarratorVoice

CONFIG = Path(__file__).with_name("narrator_rerun.toml")
VOICES: tuple[NarratorVoice, ...] = ("coach", "terse", "playful")


@dataclass(frozen=True)
class Study:
    config: BenchConfig
    positions: list[Position]
    model_config: Path
    pins: dict[str, str]
    ollama_version: str
    incumbent: str
    voice_models: tuple[str, ...]

    def arms(self, voice: NarratorVoice) -> BenchConfig:
        models = self.config.models
        if voice != "coach":
            models = tuple(model for model in models if model.name in self.voice_models)
        return replace(self.config, voice=voice, models=models)


def _pinned_file(path: Path, expected: str) -> None:
    if (actual := _sha256(path)) != expected:
        raise ValueError(f"{path}: SHA-256 {actual} != preregistered {expected}")


def load_study(path: Path = CONFIG) -> Study:
    with path.open("rb") as stream:
        raw = tomllib.load(stream)
    spec = raw["study"]
    model_config = REPO_ROOT / spec["model_config"]
    positions_file = REPO_ROOT / spec["positions"]
    _pinned_file(model_config, spec["model_config_sha256"])
    _pinned_file(positions_file, spec["positions_sha256"])
    config = replace(
        load_config(model_config),
        config_file=path,
        positions_file=positions_file,
        runs_per_position=spec["runs_per_position"],
        num_ctx=spec["num_ctx"],
        num_predict=spec["num_predict"],
    )
    positions = load_positions(positions_file)
    if (
        len(positions) != spec["position_count"]
        or len({p.position_id for p in positions}) != len(positions)
        or len({p.game_id for p in positions}) != spec["game_count"]
    ):
        raise ValueError("Positions do not match the preregistered position and game counts")
    pins: dict[str, str] = raw["ollama_pins"]
    names = {model.name for model in config.models}
    library = {model.name for model in config.models if model.ollama_tag is not None}
    voice_models = tuple(spec["voice_models"])
    if len(names) != len(config.models) or BUILT_IN in names:
        raise ValueError("Each candidate needs a unique name distinct from built-in")
    if pins.keys() != library or any(
        not re.fullmatch(r"[0-9a-f]{64}", pin) for pin in pins.values()
    ):
        raise ValueError("Every library model needs one full Ollama manifest digest")
    if any(
        not model.hf_repo
        or not model.hf_revision
        or not re.fullmatch(r"[0-9a-f]{64}", model.sha256 or "")
        for model in config.models
        if model.name not in library
    ):
        raise ValueError("Every GGUF needs a pinned revision and SHA-256")
    if not set(voice_models) <= names or spec["incumbent"] not in voice_models:
        raise ValueError("Voice candidates must be pinned models and include the incumbent")
    if {model.base_url for model in config.models} != {"http://127.0.0.1:11435"}:
        raise ValueError("This study requires the dedicated local Ollama on port 11435")
    return Study(
        config,
        positions,
        model_config,
        pins,
        spec["ollama_version"],
        spec["incumbent"],
        voice_models,
    )


def _installed(study: Study) -> dict[str, str]:
    response = httpx.get(f"{study.config.models[0].base_url}/api/tags", timeout=30)
    response.raise_for_status()
    digests = {row["name"]: row["digest"] for row in response.json()["models"]}
    required = {
        tag if ":" in tag else f"{tag}:latest"
        for model in study.config.models
        for tag in (model.served_name, model.ollama_tag)
        if tag is not None
    }
    for tag in sorted(required):
        if not re.fullmatch(r"[0-9a-f]{64}", digests.get(tag, "")):
            raise ValueError(f"Missing full digest for {tag} on the benchmark server")
    return {tag: digests[tag] for tag in sorted(required)}


def _served_pins(study: Study, installed: dict[str, str]) -> dict[str, str]:
    pins = {model.name: installed[f"{model.served_name}:latest"] for model in study.config.models}
    for model, expected in study.pins.items():
        if pins[model] != expected:
            raise ValueError(f"{model}: Ollama digest {pins[model]} != preregistered {expected}")
    return pins


def _input_receipt(study: Study) -> dict[str, Any]:
    return {
        "pipeline": pipeline_identity(study.config),
        "positions_sha256": _sha256(study.config.positions_file),
        "model_config_sha256": _sha256(study.model_config),
        "modelfile_sha256": {
            model.name: _sha256(MODELFILES / f"{model.name}.Modelfile")
            for model in study.config.models
        },
    }


def completed_rows(sink: Path, study: Study, voice: NarratorVoice) -> list[Row]:
    rows = [row for row in _read(sink) if row["record"] == "run"]
    repeats = {model.name: study.config.runs_per_position for model in study.arms(voice).models}
    repeats[BUILT_IN] = 1
    expected = Counter(
        (name, p.position_id, index)
        for name, count in repeats.items()
        for p in study.positions
        for index in range(count)
    )
    if Counter((row["model"], row["position_id"], row["run"]) for row in rows) != expected:
        raise ValueError(f"{sink}: incomplete or duplicate study rows; no blind panel")
    return rows


def _built_in_differences(records: dict[NarratorVoice, list[Row]]) -> dict[str, int]:
    text = {
        voice: {r["position_id"]: r["explanation_text"] for r in rows if r["model"] == BUILT_IN}
        for voice, rows in records.items()
    }
    return {
        voice: sum(coach != text[voice][p] for p, coach in text["coach"].items())
        for voice in VOICES
        if voice != "coach"
    }


async def dry(study: Study, out: Path) -> None:
    receipt = _input_receipt(study)
    records: dict[NarratorVoice, list[Row]] = {}
    shown_text = {}
    for voice in VOICES:
        rows = [await built_in_row(position, voice) for position in study.positions]
        records[voice] = rows
        header = {"record": "header", "dry": True, "voice": voice} | receipt
        sink = out / f"built-in_{voice}.jsonl"
        _append(sink, header)
        for row in rows:
            _append(sink, row)
        shown_text[voice] = summarize([header, *rows], study.arms(voice))["shown_text"]
    rerun_blind.write_json(
        out / "dry.json",
        receipt
        | {
            "built_in_positions_changed_vs_coach": _built_in_differences(records),
            "shown_text": shown_text,
        },
    )
    rerun_blind.write_panel(out, study.positions, records)


async def measure(study: Study, out: Path) -> None:
    if _git("status", "--porcelain"):
        raise ValueError("Measure from the clean preregistration commit")
    gpu = _gpu_name()
    if gpu is None or "RTX 5090" not in gpu or "\n" in gpu:
        raise ValueError("Measurement requires a single visible RTX 5090")
    if (version := _ollama_versions(study.config)) != study.ollama_version:
        raise ValueError(f"Ollama {version} != preregistered {study.ollama_version}")
    if foreign := _foreign_loaded(study.config):
        raise ValueError(f"Stop the competing Ollama model(s) before setup: {foreign}")
    setup_models(study.config, "ollama")
    installed = _installed(study)
    pins = _served_pins(study, installed)
    preflight = out / "preflight.json"
    rerun_blind.write_json(
        preflight,
        _input_receipt(study)
        | {"ollama_digests": installed, "gpu": gpu, "ollama_version": version},
    )
    records: dict[NarratorVoice, list[Row]] = {}
    files = [preflight]
    for voice in VOICES:
        config = study.arms(voice)
        sink = out / f"runs_{voice}.jsonl"
        await run(config, sink, config.models, limit=None, pins=pins)
        records[voice] = completed_rows(sink, study, voice)
        files.extend((sink, *write_summary(sink, config)))
    if _installed(study) != installed or _ollama_versions(study.config) != version:
        raise ValueError("Ollama version or model digests changed during the studies")
    blind_arms, panel = _write_measured_panel(study, out, records)
    rerun_blind.write_json(
        out / "complete.json",
        {
            "sha256": _digests(out, (*files, *panel)),
            "built_in_positions_changed_vs_coach": _built_in_differences(records),
            "blind_arms": blind_arms,
        },
    )


def _digests(out: Path, files: Iterable[Path]) -> dict[str, str]:
    return {path.relative_to(out).as_posix(): _sha256(path) for path in files}


def _meets_bar(metrics: Row) -> bool:
    p95 = metrics["latency_p95_s"]
    return (
        metrics["delivered_coverage"] >= 0.60
        and metrics["grounding_pass_rate"] >= 0.70
        and metrics["thinking_calls"] == 0
        and p95 is not None
        and p95 <= 3
    )


def _coach_metrics(out: Path) -> dict[str, Row]:
    metrics: dict[str, Row] = json.loads((out / "summary_coach.json").read_text(encoding="utf-8"))[
        "models"
    ]
    return metrics


def _passing_coach(metrics: dict[str, Row]) -> set[str]:
    return {
        name
        for name, row in metrics.items()
        if row["vram_model_gib"] is not None and row["vram_model_gib"] <= 4 and _meets_bar(row)
    }


def _blind_arms(study: Study, metrics: dict[str, Row]) -> dict[NarratorVoice, list[str]]:
    included = _passing_coach(metrics) | {study.incumbent}
    return {
        voice: [
            BUILT_IN,
            *(model.name for model in study.arms(voice).models if model.name in included),
        ]
        for voice in VOICES
    }


def _write_measured_panel(
    study: Study, out: Path, records: dict[NarratorVoice, list[Row]]
) -> tuple[dict[NarratorVoice, list[str]], tuple[Path, Path]]:
    arms = _blind_arms(study, _coach_metrics(out))
    visible = {}
    for voice, models in arms.items():
        included = set(models)
        visible[voice] = [row for row in records[voice] if row["model"] in included]
    return arms, rerun_blind.write_panel(out, study.positions, visible)


def recommendation(metrics: dict[str, Row], comparisons: dict[str, Row], incumbent: str) -> Row:
    passing = sorted(
        _passing_coach(metrics),
        key=lambda name: (metrics[name]["vram_model_gib"], name != incumbent, name),
    )
    winner = next(
        (
            name
            for name in passing
            if comparisons[f"coach/{name}"]["against_built_in"]["win_share_interval"][0] > 0.5
        ),
        BUILT_IN,
    )
    above_budget = (
        name
        for name, row in metrics.items()
        if row["vram_model_gib"] is not None and row["vram_model_gib"] > 4 and _meets_bar(row)
    )
    return {
        "default": winner,
        "decision": "built-in stays default"
        if winner == BUILT_IN
        else ("keep incumbent" if winner == incumbent else "change default model"),
        "passes_technical_bar_within_4_gib": passing,
        "smallest_passing_above_4_gib": min(
            above_budget, key=lambda name: (metrics[name]["vram_model_gib"], name), default=None
        ),
    }


def score(study: Study, out: Path, judgements: Path) -> None:
    complete = json.loads((out / "complete.json").read_text(encoding="utf-8"))
    for name, digest in complete["sha256"].items():
        _pinned_file(out / name, digest)
    pipeline = json.loads((out / "preflight.json").read_text(encoding="utf-8"))["pipeline"]
    if _git("status", "--porcelain") or _git("rev-parse", "HEAD") != pipeline["commit"]:
        raise ValueError("Score from the same clean preregistration commit used for measurement")
    _pinned_file(study.config.config_file, pipeline["config_sha256"])
    metrics = _coach_metrics(out)
    arms = _blind_arms(study, metrics)
    if complete["blind_arms"] != arms:
        raise ValueError("The blind arms do not match the Coach technical summary")
    expected = {
        f"{voice}/{name}": len(study.positions) for voice, models in arms.items() for name in models
    }
    result = rerun_blind.score_panel(out, judgements, expected, len(study.config.models))
    result["recommendation"] = recommendation(metrics, result["comparisons"], study.incumbent)
    result["built_in_positions_changed_vs_coach"] = complete["built_in_positions_changed_vs_coach"]
    rerun_blind.write_json(out / "blind-report.json", result)
    print(json.dumps(result["recommendation"], indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "dry", help="validate pins, render built-in texts and make an offline sheet"
    )
    commands.add_parser(
        "measure", help="set up pinned models and measure both studies on an RTX 5090"
    )
    commands.add_parser("score", help="check judgements, unblind and report the decision")
    for command, subparser in commands.choices.items():
        subparser.add_argument("out", type=Path, help="study folder outside the Git checkout")
        if command == "score":
            subparser.add_argument(
                "judgements", type=Path, help="completed blinded judgements JSON"
            )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    study = load_study()
    out = args.out.resolve()
    if out.is_relative_to(REPO_ROOT):
        parser.error("The study folder must be outside the Git checkout")
    if args.command == "score":
        score(study, out, args.judgements)
    else:
        out.mkdir()
        action = dry if args.command == "dry" else measure
        asyncio.run(action(study, out))
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
