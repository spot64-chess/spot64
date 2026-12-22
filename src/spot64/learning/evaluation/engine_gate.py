"""The diagnosis gate on the engines Spot64 ships, from recorded searches only.

Run: uv run python -m spot64.learning.evaluation.engine_gate
The protocol is ``benchmarks/diagnosis/engine_gate/protocol.json`` and is explained in
``docs/evaluation/engine-gate.md``. ``scripts/record_engine_gate.py`` makes the recording.

Each engine is measured as an install uses it: its own 10,000-node pass picks the moves,
and its own million-node searches supply the evidence. The reference labels come from one
engine for both, so that the two engines answer to the same judge.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chess

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.orchestration import (
    CandidatePosition,
    FastPassConfig,
    FastPassOrchestrator,
)
from spot64.learning.evaluation.deep_reference import missed_check_corrected_reference_labels
from spot64.learning.evaluation.lichess_themes import wilson
from spot64.learning.evaluation.real_games import Score, detector_registry, diagnosed_codes

DIRECTORY = Path(__file__).resolve().parents[4] / "benchmarks/diagnosis/engine_gate"
PROTOCOL = DIRECTORY / "protocol.json"
MANIFEST = "manifest.json"
GAMES = "games.pgn"

# Tactics with a detector and a reference rule that failed the gate and are never shown.
# The report repeats their scores on the shipped engines; they decide nothing here.
HIDDEN = ("tactics.pin", "tactics.overloaded_defender")

Lines = list[dict[str, Any]]


class RecordingError(ValueError):
    """The recording is incomplete, altered or made under another protocol."""


def load_protocol(path: Path = PROTOCOL) -> dict[str, Any]:
    protocol: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return protocol


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recording_name(engine: str) -> str:
    return f"{engine}.json.gz"


def write_recording(path: Path, recording: dict[str, Any]) -> None:
    """Write the same bytes for the same recording: no time and no file name in the header."""
    text = json.dumps(recording, separators=(",", ":"), sort_keys=True).encode("utf-8")
    with path.open("xb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as stream:
        stream.write(text)


def positions(moves: list[str]) -> list[str]:
    """The FEN before every move, and the final position."""
    board = chess.Board()
    fens = [board.fen()]
    for san in moves:
        board.push_san(san)
        fens.append(board.fen())
    return fens


class _RecordedFastPass:
    def __init__(self, fens: list[str], fast: list[Lines], config: dict[str, Any]) -> None:
        self._lines = dict(zip(fens, fast, strict=True))
        self._config = config

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        return EngineAnalysis(config=self._config, raw_result=self._lines[fen])


async def candidates(
    moves: list[str], fast: list[Lines], config: dict[str, Any], protocol: dict[str, Any]
) -> list[CandidatePosition]:
    """The moves this engine's fast pass picks, by the production rule."""
    search = protocol["search"]
    fast_pass = FastPassOrchestrator(
        _RecordedFastPass(positions(moves), fast, config),
        FastPassConfig(nodes=search["fast_nodes"], swing_threshold_cp=search["swing_threshold_cp"]),
    )
    return (await fast_pass.run_fast_pass(moves)).candidates


@dataclass
class EngineResult:
    """One engine's scores against one reference, and the diagnoses behind them."""

    scores: dict[str, Score]
    hidden: dict[str, Score]
    # (game, ply, code) of every diagnosis of a scored type.
    diagnoses: set[tuple[str, int, str]] = field(default_factory=set)


def load(directory: Path = DIRECTORY) -> dict[str, dict[str, Any]]:
    """The recordings by engine, refused unless every file is the one the manifest names."""
    protocol = load_protocol(directory / PROTOCOL.name)
    manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    names = {PROTOCOL.name, GAMES, *(recording_name(engine) for engine in protocol["engines"])}
    if set(manifest["sha256"]) != names:
        raise RecordingError("the manifest does not name exactly the protocol's files")
    for name, expected in manifest["sha256"].items():
        if digest(directory / name) != expected:
            raise RecordingError(f"{name} differs from the recorded file")
    recordings: dict[str, dict[str, Any]] = {}
    for engine, expected in protocol["engines"].items():
        with gzip.open(directory / recording_name(engine), "rt", encoding="utf-8") as stream:
            recording = json.load(stream)
        identity = recording["identity"]
        if (
            recording["protocol_commit"] != manifest["protocol_commit"]
            or identity["engine_name"] != expected["engine_name"]
            or identity["engine_version"] != f"sha256:{expected['binary_sha256']}"
        ):
            raise RecordingError(f"{engine} was recorded under another protocol or engine")
        recordings[engine] = recording
    games = [
        [(game["id"], game["moves"]) for game in recording["games"]]
        for recording in recordings.values()
    ]
    selection = protocol["selection"]
    if any(group != games[0] for group in games[1:]) or len(games[0]) != (
        selection["last_ordinal"] - selection["first_ordinal"] + 1
    ):
        raise RecordingError("the engines were not recorded on the same complete set of games")
    return recordings


def _deep(recording: dict[str, Any], game: int, index: int) -> tuple[Lines, Lines]:
    """The deep searches of the positions before and after a move."""
    deep = recording["games"][game]["deep"].get(str(index))
    if deep is None:
        raise RecordingError(f"game {game + 1} has no deep search at move index {index}")
    return deep["before"], deep["after"]


async def measure(
    recordings: dict[str, dict[str, Any]], engine: str, reference: str, protocol: dict[str, Any]
) -> EngineResult:
    """Score ``engine``'s diagnoses against labels from ``reference``'s deep searches."""
    recording, judge = recordings[engine], recordings[reference]
    registry = detector_registry()
    result = EngineResult(
        {code: Score() for code in protocol["codes"]}, {code: Score() for code in HIDDEN}
    )
    scores = result.scores | result.hidden
    for number, game in enumerate(recording["games"]):
        fens = positions(game["moves"])
        for candidate in await candidates(
            game["moves"], game["fast"], recording["fast_config"], protocol
        ):
            index = candidate.move_index
            before = chess.Board(fens[index])
            source, reply = _deep(recording, number, index)
            judge_source, judge_reply = _deep(judge, number, index)
            diagnosed = await diagnosed_codes(
                registry,
                scores,
                candidate,
                game["moves"],
                before,
                reply=EngineAnalysis(config=recording["deep_config"], raw_result=reply),
                source=EngineAnalysis(config=recording["deep_config"], raw_result=source),
            )
            labels = missed_check_corrected_reference_labels(
                before,
                chess.Board(candidate.fen),
                judge_source,
                judge_reply,
                played_move=game["moves"][index],
                trust_holdout=True,
            )
            for code, score in scores.items():
                if code in diagnosed:
                    if code in result.scores:
                        result.diagnoses.add((game["id"], index + 1, code))
                    if code in labels:
                        score.tp += 1
                    else:
                        score.fp += 1
                elif code in labels:
                    score.fn += 1
    return result


def score_rows(scores: Mapping[str, Score]) -> Iterator[str]:
    yield "| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |"
    yield "|---|---:|---:|---:|---:|---:|---|---|"
    for code, score in scores.items():
        bounds = wilson(score.tp, score.support)
        precision = "unavailable" if score.precision is None else f"{score.precision:.3f}"
        interval = "unavailable" if bounds is None else f"{bounds[0]:.3f} to {bounds[1]:.3f}"
        yield (
            f"| `{code}` | {score.tp} | {score.fp} | {score.fn} | {score.support} "
            f"| {precision} | {interval} | {score.gate_verdict} |"
        )


async def report(directory: Path = DIRECTORY) -> list[str]:
    protocol = load_protocol(directory / PROTOCOL.name)
    recordings = load(directory)
    lines: list[str] = []
    diagnoses: dict[str, set[tuple[str, int, str]]] = {}
    for reference in (protocol["reference"], protocol["comparison_reference"]):
        for engine in protocol["engines"]:
            result = await measure(recordings, engine, reference, protocol)
            diagnoses[engine] = result.diagnoses
            lines += [f"### {engine}, judged by {reference}", "", *score_rows(result.scores), ""]
            if reference == protocol["reference"]:
                lines += [f"Never shown, on {engine}:", "", *score_rows(result.hidden), ""]
    first, second = (diagnoses[engine] for engine in protocol["engines"])
    shared = len(first & second)
    for engine, found in diagnoses.items():
        lines.append(f"{engine}: {len(found)} diagnoses, {shared} of them made by both engines.")
    return lines


def main() -> None:
    if not (DIRECTORY / MANIFEST).is_file():
        raise SystemExit("The engine gate has not been recorded yet.")
    print("\n".join(asyncio.run(report())))


if __name__ == "__main__":
    main()
