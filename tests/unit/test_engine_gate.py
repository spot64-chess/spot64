from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from spot64.learning.diagnosis.trust import PASSED_ON, TRUSTED_CODES
from spot64.learning.evaluation import engine_gate, real_games

ENGINES = ("stockfish-18", "caissa-2.0")


def _protocol(games: int) -> dict[str, Any]:
    protocol = engine_gate.load_protocol()
    first = protocol["selection"]["first_ordinal"]
    protocol["selection"]["last_ordinal"] = first + games - 1
    return protocol


def _recording(
    protocol: dict[str, Any], engine: str, games: list[dict[str, Any]]
) -> dict[str, Any]:
    expected = protocol["engines"][engine]
    return {
        "protocol_commit": "a" * 40,
        "identity": {
            "engine_name": expected["engine_name"],
            "engine_version": f"sha256:{expected['binary_sha256']}",
        },
        "fast_config": {"nodes": 10_000, "multipv": 1},
        "deep_config": {"nodes": 1_000_000, "multipv": 4},
        "games": games,
    }


def _published(
    directory: Path, protocol: dict[str, Any], recordings: dict[str, dict[str, Any]]
) -> None:
    (directory / engine_gate.PROTOCOL.name).write_text(json.dumps(protocol))
    (directory / engine_gate.GAMES).write_text("")
    for engine, recording in recordings.items():
        engine_gate.write_recording(directory / engine_gate.recording_name(engine), recording)
    names = [path.name for path in directory.iterdir()]
    manifest = {
        "protocol_commit": "a" * 40,
        "sha256": {name: engine_gate.digest(directory / name) for name in names},
    }
    (directory / engine_gate.MANIFEST).write_text(json.dumps(manifest))


def test_the_protocol_measures_every_trusted_mistake_type() -> None:
    assert set(engine_gate.load_protocol()["codes"]) == TRUSTED_CODES


def test_the_protocol_uses_the_gate_that_grants_trust() -> None:
    gate = engine_gate.load_protocol()["gate"]
    support = gate["minimum_support"]
    at_the_bar = round(gate["minimum_precision"] * support)
    assert real_games.Score(tp=at_the_bar, fp=support - at_the_bar).trusted
    assert not real_games.Score(tp=at_the_bar - 1, fp=support - at_the_bar + 1).trusted
    assert not real_games.Score(tp=support - 1).trusted


@pytest.mark.asyncio
async def test_scoring_agrees_with_the_established_holdout_measurement() -> None:
    corpus = json.loads(real_games.TRUST_HOLDOUT_CORPUS.read_text(encoding="utf-8"))
    games = [
        {
            "id": game["id"],
            "moves": game["moves"],
            "fast": game["fast"],
            "deep": {
                index: {"before": before, "after": game["focused"][index]}
                for index, before in game["deep_before"].items()
            },
        }
        for game in corpus["games"]
    ]
    protocol = _protocol(len(games))
    recordings = {engine: _recording(protocol, engine, games) for engine in ENGINES}
    result = await engine_gate.measure(recordings, *ENGINES, protocol)
    established = await real_games.measure(real_games.TRUST_HOLDOUT_CORPUS)
    assert result.scores == {code: established[code] for code in protocol["codes"]}
    assert len(result.diagnoses) == sum(score.support for score in result.scores.values())


@pytest.mark.asyncio
async def test_each_engine_is_judged_by_the_reference_and_not_by_itself() -> None:
    """1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 allows mate; only the judge's search decides the label."""
    moves = ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]
    quiet = [{"multipv": 1, "score_cp": 0, "pv": ["a2a3"]}]
    even = [{"multipv": 1, "score_cp": 0, "pv": ["g7g6"]}]
    mate = [{"multipv": 1, "score_mate": 1, "pv": ["h5f7"]}]
    missed = [{"multipv": 1, "score_cp": 0, "pv": ["h5e5", "c6e5"]}]

    def game(after: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": "one",
            "moves": moves,
            "fast": [quiet] * 5 + [even, mate],
            "deep": {"5": {"before": even, "after": after}},
        }

    protocol = _protocol(1)
    recordings = {
        "stockfish-18": _recording(protocol, "stockfish-18", [game(missed)]),
        "caissa-2.0": _recording(protocol, "caissa-2.0", [game(mate)]),
    }
    code = "threat_processing.allowed_mate"
    own = await engine_gate.measure(recordings, "caissa-2.0", "caissa-2.0", protocol)
    judged = await engine_gate.measure(recordings, "caissa-2.0", "stockfish-18", protocol)
    assert (own.scores[code].tp, own.scores[code].fp) == (1, 0)
    assert (judged.scores[code].tp, judged.scores[code].fp) == (0, 1)


def test_a_complete_recording_loads_and_is_written_the_same_way_twice(tmp_path: Path) -> None:
    protocol = _protocol(1)
    games = [{"id": "one", "moves": ["e4"], "fast": [[], []], "deep": {}}]
    recordings = {engine: _recording(protocol, engine, games) for engine in ENGINES}
    _published(tmp_path, protocol, recordings)
    assert engine_gate.load(tmp_path) == recordings
    copy = tmp_path / "copy"
    engine_gate.write_recording(copy, recordings[ENGINES[0]])
    assert copy.read_bytes() == (tmp_path / engine_gate.recording_name(ENGINES[0])).read_bytes()


@pytest.mark.parametrize(
    "change,message",
    [
        ("altered file", "differs from the recorded file"),
        ("missing file", "does not name exactly"),
        ("other commit", "another protocol or engine"),
        ("other engine", "another protocol or engine"),
        ("other games", "same complete set of games"),
        ("too few games", "same complete set of games"),
    ],
)
def test_a_recording_that_does_not_match_the_protocol_is_refused(
    tmp_path: Path, change: str, message: str
) -> None:
    protocol = _protocol(2 if change == "too few games" else 1)
    games = [{"id": "one", "moves": ["e4"], "fast": [[], []], "deep": {}}]
    recordings = {engine: _recording(protocol, engine, games) for engine in ENGINES}
    caissa = recordings["caissa-2.0"]
    if change == "other commit":
        caissa["protocol_commit"] = "b" * 40
    elif change == "other engine":
        caissa["identity"]["engine_version"] = "sha256:other"
    elif change == "other games":
        caissa["games"] = [{**games[0], "moves": ["d4"]}]
    _published(tmp_path, protocol, recordings)
    if change == "altered file":
        (tmp_path / engine_gate.GAMES).write_text("another game")
    elif change == "missing file":
        manifest = json.loads((tmp_path / engine_gate.MANIFEST).read_text())
        del manifest["sha256"][engine_gate.GAMES]
        (tmp_path / engine_gate.MANIFEST).write_text(json.dumps(manifest))
    with pytest.raises(engine_gate.RecordingError, match=message):
        engine_gate.load(tmp_path)


@pytest.mark.asyncio
async def test_a_picked_move_without_a_deep_search_is_an_error_not_a_miss() -> None:
    quiet = [{"multipv": 1, "score_cp": 0, "pv": ["a2a3"]}]
    lost = [{"multipv": 1, "score_cp": 900, "pv": ["d8d5"]}]
    protocol = _protocol(1)
    games = [{"id": "one", "moves": ["e4"], "fast": [quiet, lost], "deep": {}}]
    recordings = {engine: _recording(protocol, engine, games) for engine in ENGINES}
    with pytest.raises(engine_gate.RecordingError, match="no deep search"):
        await engine_gate.measure(recordings, *ENGINES, protocol)


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_key", ["reference", "comparison_reference"])
async def test_the_published_results_and_trusted_types_are_the_recordings(
    reference_key: str,
) -> None:
    root = engine_gate.DIRECTORY.parents[2]
    page = (root / "docs/evaluation/engine-gate.md").read_text(encoding="utf-8")
    published = page[page.index("## Results") :]
    protocol = engine_gate.load_protocol()
    recordings = engine_gate.load()
    reference = protocol[reference_key]
    results = {}
    for engine in protocol["engines"]:
        result = await engine_gate.measure(recordings, engine, reference, protocol)
        assert "\n".join(engine_gate.score_rows(result.scores)) in published
        results[engine] = result
        if reference == protocol["reference"]:
            assert "\n".join(engine_gate.score_rows(result.hidden)) in published
            assert not any(score.trusted for score in result.hidden.values())
            name = protocol["engines"][engine]["engine_name"]
            [passed] = [
                codes for row, codes in PASSED_ON.items() if f"{name} ".startswith(f"{row} ")
            ]
            assert passed == {code for code, score in result.scores.items() if score.trusted}
    if reference_key == "reference":
        stockfish, caissa = (results[engine].diagnoses for engine in ENGINES)
        assert (
            f"Stockfish 18 made {len(stockfish):,} diagnoses and Caissa 2.0 made {len(caissa):,}, "
            f"and {len(stockfish & caissa)} are the same type on the same move."
        ) in published
    if reference != "stockfish-18":
        return
    stockfish_result = results[reference]
    figures = stockfish_result.scores | stockfish_result.hidden
    # The README quotes three of the figures for the engine new installs use.
    readme = (root / "README.md").read_text(encoding="utf-8")
    for code, sentence in {
        "board_awareness.hanging_piece": "a hanging piece {} of the time ({} findings)",
        "threat_processing.missed_check": "a missed check {} of the time ({})",
        "tactics.pin": "pins {} of the time ({})",
    }.items():
        precision, support = figures[code].precision, figures[code].support
        assert precision is not None and sentence.format(f"{precision:.0%}", support) in readme
