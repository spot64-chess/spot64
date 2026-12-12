"""Summarize archived frame-model runs without revalidating their outcomes.

Usage: uv run --frozen python -m benchmarks.narrator.summarize_frame_models RUNS.jsonl

The archive's input manifest pins each raw run and the menu facts not stored
in it. Later changes to the live catalogue or validator cannot rescore a run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from benchmarks.narrator.run_benchmark import _percentile

ARCHIVE = Path(__file__).resolve().parent / "results" / "frames"


def _rejection_detail(
    choice: object,
    menu: dict[str, Any],
    cap: int,
    opener_count: int,
    *,
    collapse: bool,
) -> str:
    # Historical checks in their original order. These only explain a recorded
    # failure; whether a reply passed always comes from the run itself.
    if not isinstance(choice, dict) or choice.keys() != {"frames", "opener"}:
        return "Expected frames and opener only"
    ids, opener = choice["frames"], choice["opener"]
    if (
        not isinstance(ids, list)
        or not ids
        or any(type(id_) is not int for id_ in ids)
        or (opener is not None and type(opener) is not int)
    ):
        return "Expected non-empty frame IDs and a nullable opener ID"
    chosen = set(ids)
    if not collapse and len(ids) != len(chosen):
        return "Frame IDs must be unique"
    if any(not 1 <= id_ <= cap for id_ in chosen) or (
        opener is not None and not cap < opener <= cap + opener_count
    ):
        return "Frame ID was not offered in that role"
    if menu["lead"] is not None and menu["lead"] not in chosen:
        return "The choice must include the offered detector lead"
    if any((left in chosen) != (right in chosen) for left, right in menu["pairs"]):
        return "Choose both sentences in a factor pair, or neither"
    raise ValueError("Archived menu checks do not explain a recorded rejection")


def _model_summary(
    rows: list[dict[str, Any]],
    model_digest: str,
    inputs: dict[str, Any],
    recipe: dict[str, Any],
) -> dict[str, Any]:
    cap = recipe["frame_limit"]
    collapse = "baseline_source" in recipe
    comparison_cap = recipe.get("comparison_cap")
    valid = lead_offered = lead_chosen = lead_delivered = 0
    duplicate_replies = collapsed_replies = collapsed_ids = extra_delivered = 0
    reasons: Counter[str] = Counter()
    details: Counter[str] = Counter()
    raw_counts: list[int] = []
    delivered_counts: list[int] = []
    latencies: list[float] = []
    for row in rows:
        menu = inputs["menus"][row["position_id"]]
        lead = menu["lead"]
        choice = row["frame_choice"]
        raw_ids = choice.get("frames") if isinstance(choice, dict) else None
        ids = raw_ids if isinstance(raw_ids, list) and all(type(i) is int for i in raw_ids) else []
        if row["latency_s"] is not None:
            latencies.append(row["latency_s"])
        repeats = len(ids) - len(set(ids))
        if ids:
            raw_counts.append(len(ids))
        duplicate_replies += repeats > 0
        offered = lead is not None
        chose_lead = offered and lead in ids
        lead_offered += offered
        lead_chosen += chose_lead
        if row["outcome"] == "accepted":
            valid += 1
            lead_delivered += chose_lead
            delivered_counts.append(len(row["claims"]) - (choice["opener"] is not None))
            collapsed_replies += repeats > 0
            collapsed_ids += repeats
            extra_delivered += comparison_cap is not None and any(i > comparison_cap for i in ids)
        else:
            if reason := row["fallback_reason"]:
                reasons[reason] += 1
            if reason in {"unrecognised_claim", "unsupported_claim"}:
                details[
                    _rejection_detail(choice, menu, cap, inputs["opener_count"], collapse=collapse)
                ] += 1
    summary = {
        "n": len(rows),
        "valid": valid,
        "fallback": len(rows) - valid,
        "fallback_reasons": dict(reasons),
        "invalid_choice_details": dict(details),
        "lead_offered": lead_offered,
        "lead_chosen": lead_chosen,
        "lead_delivered": lead_delivered,
        "mean_frames": statistics.fmean(raw_counts) if raw_counts else None,
        "mean_frames_delivered": statistics.fmean(delivered_counts) if delivered_counts else None,
        "median_s": statistics.median(latencies) if latencies else None,
        "p95_s": _percentile(latencies, 0.95) if latencies else None,
        "model_digest": model_digest,
    }
    if collapse:
        summary.update(
            duplicate_replies=duplicate_replies,
            duplicate_replies_collapsed=collapsed_replies,
            duplicate_ids_collapsed=collapsed_ids,
        )
    if comparison_cap is not None:
        summary["extra_frames_delivered"] = extra_delivered
    return summary


def summarize_frame_run(source: Path) -> dict[str, Any]:
    """Rebuild one measurement using its recorded data and frozen menu facts."""
    inputs = json.loads((ARCHIVE / "frame_model_inputs.json").read_text(encoding="utf-8"))
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    recipe = inputs["runs"].get(source.name)
    if recipe is None or recipe["sha256"] != digest:
        raise ValueError(f"No matching archived inputs for {source.name} ({digest})")
    records = (json.loads(line) for line in raw.splitlines() if line)
    header = next(records)
    if header["positions_sha256"] != inputs["positions_sha256"]:
        raise ValueError("The archived menus do not match the run's positions")
    rows: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    models: dict[str, str] = {}
    for record in records:
        if record["record"] == "run":
            rows[record["model"]].append(record)
        elif record["record"] == "model_load":
            models[record["model"]] = record["ollama_digest"]
    summary = {
        "source": source.name,
        "sha256": digest,
        "positions_sha256": header["positions_sha256"],
        "frame_limit": recipe["frame_limit"],
        "models": {
            model: _model_summary(samples, models[model], inputs, recipe)
            for model, samples in rows.items()
        },
    }
    if baseline := recipe.get("baseline_source"):
        summary.update(
            baseline_source=baseline,
            baseline_sha256=inputs["runs"][baseline]["sha256"],
            narrator_sha256=header["pipeline"]["narrator_sha256"],
            normalization="first occurrence of each exact integer ID",
        )
    if cap := recipe.get("comparison_cap"):
        summary["comparison_cap"] = cap
    return summary


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def frame_summary_markdown(summary: dict[str, Any]) -> str:
    source = summary["source"]
    cap = summary["frame_limit"]
    lines = [
        f"# Frame-model benchmark: {cap} offers",
        "",
        f"Recorded replies: [{source}]({source}). SHA-256: `{summary['sha256']}`.",
        "",
        "Lead inclusion is measured on raw replies; delivery counts only accepted choices. "
        "Means exclude openers. Latency is the provider call, in seconds.",
        "",
        "| Model | Valid choices | Fallbacks | Lead included | Lead delivered | "
        "Mean raw IDs / delivered frames | Median / p95 (s) | Repeats collapsed |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for model, row in sorted(summary["models"].items()):
        reasons = ", ".join(f"`{key}`: {n}" for key, n in sorted(row["fallback_reasons"].items()))
        fallback = str(row["fallback"]) + (f" ({reasons})" if reasons else "")
        lines.append(
            f"| `{model}` | {row['valid']}/{row['n']} | {fallback} | "
            f"{row['lead_chosen']}/{row['lead_offered']} | "
            f"{row['lead_delivered']}/{row['lead_offered']} | "
            f"{_number(row['mean_frames'])} / {_number(row['mean_frames_delivered'])} | "
            f"{_number(row['median_s'])} / {_number(row['p95_s'])} | "
            f"{row.get('duplicate_replies_collapsed', '—')} |"
        )
    for model, row in sorted(summary["models"].items()):
        lines.extend(
            f"\n- `{model}`: {count} rejected replies — {detail}."
            for detail, count in sorted(row["invalid_choice_details"].items())
        )
        if "extra_frames_delivered" in row:
            lines.append(
                f"\n- `{model}` delivered a frame beyond the {summary['comparison_cap']}-offer "
                f"cap on {row['extra_frames_delivered']}/{row['n']} positions."
            )
    return "\n".join(lines) + "\n"


def write_frame_summary(source: Path) -> tuple[Path, Path]:
    summary = summarize_frame_run(source)
    name = f"summary_{source.stem.removeprefix('runs_')}"
    json_path = source.with_name(f"{name}.json")
    md_path = source.with_name(f"{name}.md")
    outputs = {
        json_path: json.dumps(summary, indent=2, sort_keys=True) + "\n",
        md_path: frame_summary_markdown(summary),
    }
    for path, content in outputs.items():
        if path.exists() and path.read_text(encoding="utf-8") != content:
            raise FileExistsError(f"Refusing to change recorded summary: {path}")
    for path, content in outputs.items():
        if not path.exists():
            path.write_text(content, encoding="utf-8")
    return json_path, md_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", type=Path, nargs="+")
    for path in parser.parse_args().runs:
        for output in write_frame_summary(path):
            print(output)
