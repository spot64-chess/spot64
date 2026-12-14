"""The engine evidence rules (docs/engine-evidence.md) catch each kind of bad output.

The rule checks run on stored lines written by hand, then on a scripted UCI
engine searched through Spot64's adapter, once well behaved and once per
fault. No real engine is needed.
"""

from __future__ import annotations

import dataclasses
import logging
import threading
from pathlib import Path
from typing import Any

import chess
import chess.variant
import pytest

from spot64.chess.analysis.conformance import (
    check_analysis,
    check_lines,
    unreadable_pvs,
    unreported,
)
from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import board_lines
from spot64.providers.engine.config import EngineConfig
from spot64.providers.engine.uci import lines_from_result
from spot64.providers.stockfish.adapter import StockfishAdapter, search
from tests.conformance import engine_probes
from tests.conformance.engine_probes import (
    COLOURS,
    PROBES,
    ProbeResult,
    grounding_findings,
    probe_board,
    run_probe,
)
from tests.support.engines import fake_faulty_uci_launcher

START = chess.Board()
MATE_IN_1 = chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
CHECKMATED = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
STALEMATE = chess.Board("8/8/8/8/8/6k1/5q2/7K w - - 0 1")
CONFIG = {"engine_name": "fixture", "engine_version": "sha256:" + "0" * 64, "multipv": 2}
GOOD: list[dict[str, Any]] = [
    {"pv": ["e2e4", "e7e5"], "score_cp": 30, "wdl": [60, 900, 40], "depth": 10, "multipv": 1},
    {"pv": ["d2d4"], "score_cp": 25, "seldepth": 12, "nodes": 1000, "multipv": 2},
]


def _rules(board: chess.Board, lines: list[dict[str, Any]], multipv: int = 2) -> set[str]:
    return {finding.rule for finding in check_lines(board, lines, multipv=multipv)}


def test_probe_positions_are_what_their_names_say() -> None:
    for colour in COLOURS:
        boards = {probe.name: probe_board(probe, colour) for probe in PROBES}
        assert boards["checkmated"].is_checkmate()
        assert boards["stalemate"].is_stalemate()
        assert boards["one-legal-move"].legal_moves.count() == 1
        assert boards["en-passant-and-promotion"].has_legal_en_passant()
        assert all(board.turn == colour for board in boards.values())
        assert all(board.is_valid() for board in boards.values())
        assert not any(
            after.is_checkmate() for after in _after_each_move(boards["queen-and-rook-up"])
        )
        mate = boards["mate-in-1"]
        assert any(after.is_checkmate() for after in _after_each_move(mate))
        mated = boards["mated-in-1"]
        assert all(
            any(reply.is_checkmate() for reply in _after_each_move(after))
            for after in _after_each_move(mated)
        )


def _after_each_move(board: chess.Board) -> list[chess.Board]:
    boards = []
    for move in board.legal_moves:
        after = board.copy(stack=False)
        after.push(move)
        boards.append(after)
    return boards


def test_conforming_lines_have_no_finding() -> None:
    assert check_lines(START, GOOD, multipv=2) == []
    assert check_lines(MATE_IN_1, [{"pv": ["a1a8"], "score_mate": 1}], multipv=1) == []
    assert check_lines(CHECKMATED, [{}], multipv=1) == []
    assert check_lines(CHECKMATED, [{"score_mate": 0}], multipv=1) == []
    assert check_lines(STALEMATE, [{"score_cp": 0}], multipv=1) == []


@pytest.mark.parametrize(
    ("board", "lines", "rule"),
    [
        (START, [], "E2"),
        (START, [{"score_cp": 30}], "E2"),
        (START, [{"pv": [], "score_cp": 30}], "E2"),
        (START, [{"pv": ["e2e5"], "score_cp": 30}], "E2"),
        (START, [{"pv": ["e2e4", "0000"], "score_cp": 30}], "E2"),
        (START, [{"pv": ["e2e4", 7], "score_cp": 30}], "E2"),
        (CHECKMATED, [{"pv": ["e1f2"], "score_mate": 0}], "E2"),
        (START, [{"pv": ["e2e4"], "score_cp": 30, "score_mate": 3}], "E3"),
        (START, [{"pv": ["e2e4"], "score_cp": 30.5}], "E3"),
        (START, [{"pv": ["e2e4"], "score_cp": True}], "E3"),
        (START, [{"pv": ["e2e4"], "score_mate": 0}], "E5"),
        (MATE_IN_1, [{"pv": ["a1a8"], "score_mate": -1}], "E5"),
        (MATE_IN_1, [{"pv": ["a1a8"], "score_mate": 2}], "E5"),
        (CHECKMATED, [{"score_cp": 0}], "E5"),
        (CHECKMATED, [{"score_mate": 1}], "E5"),
        (STALEMATE, [{"score_cp": -40}], "E5"),
        (STALEMATE, [{"score_mate": -1}], "E5"),
        (START, [*GOOD, {"pv": ["g1f3"], "score_cp": 20}], "E6"),
        (START, [GOOD[0], {**GOOD[1], "multipv": 3}], "E6"),
        (START, [GOOD[0], {**GOOD[1], "pv": ["e2e4", "c7c5"]}], "E6"),
        (START, [GOOD[0], {**GOOD[1], "wdl": [500, 600, -100]}], "E7"),
        (START, [GOOD[0], {**GOOD[1], "wdl": [500, 500]}], "E7"),
        (START, [GOOD[0], {**GOOD[1], "depth": -1}], "E8"),
        (START, [GOOD[0], {**GOOD[1], "nodes": "1000"}], "E8"),
        (START, [GOOD[0], {**GOOD[1], "wdl": None}], "E9"),
    ],
)
def test_each_broken_rule_is_named(
    board: chess.Board, lines: list[dict[str, Any]], rule: str
) -> None:
    assert _rules(board, lines) == {rule}


# Finished by a variant's own rule; White to move in each.
KING_ON_THE_HILL = chess.variant.KingOfTheHillBoard("8/8/8/3k4/8/8/8/K7 w - - 0 1")
KING_ON_THE_EIGHTH = chess.variant.RacingKingsBoard("3k4/8/8/8/8/8/8/K7 w - - 0 1")
NO_PIECES_LEFT = chess.variant.AntichessBoard("8/8/8/8/8/8/8/1r6 w - - 0 1")


@pytest.mark.parametrize(
    ("board", "right", "wrong"),
    [
        (KING_ON_THE_HILL, [{"score_mate": 0}, {"score_cp": -5000}], [{"score_cp": 0}]),
        (KING_ON_THE_EIGHTH, [{"score_mate": -1}, {"score_cp": -5000}], [{"score_mate": 1}]),
        (
            NO_PIECES_LEFT,
            # Fairy-Stockfish sends mate 0 for this won position.
            [{"score_mate": 0}, {"score_mate": 1}, {"score_cp": 5000}],
            [{"score_cp": 0}, {"score_mate": -1}],
        ),
    ],
    ids=["king-of-the-hill-lost", "racing-kings-lost", "antichess-won"],
)
def test_a_variant_end_is_scored_by_its_result(
    board: chess.Board, right: list[dict[str, Any]], wrong: list[dict[str, Any]]
) -> None:
    for line in right:
        assert check_lines(board, [line], multipv=1) == [], line
    for line in wrong:
        assert _rules(board, [line], multipv=1) == {"E5"}, line


def test_a_chess960_search_is_an_e1_finding_not_a_crash() -> None:
    fresh = EngineAnalysis.from_search(START, config=CONFIG, raw_result=GOOD)
    chess960 = chess.Board(chess.STARTING_FEN, chess960=True)
    [finding] = check_analysis(fresh, searched=chess960)
    assert finding.rule == "E1"
    assert "cannot be checked" in finding.detail


def test_more_lines_with_moves_than_legal_moves_breaks_e6() -> None:
    board = chess.Board("k7/8/8/8/8/8/r3q3/7K w - - 0 1")
    lines = [{"pv": ["h1g1"], "score_mate": -1}, {"pv": ["h1g1"], "score_mate": -1}]
    assert [str(finding) for finding in check_lines(board, lines, multipv=4)] == [
        "E6 (line 2): starts with h1g1, as line 1",
        "E6 (result): 2 lines have moves, but the position has 1 legal",
    ]


def test_analysis_must_be_tied_to_its_search() -> None:
    fresh = EngineAnalysis.from_search(START, config=CONFIG, raw_result=GOOD)
    assert check_analysis(fresh) == []
    stored = EngineAnalysis(position_id=None, config=CONFIG, raw_result=GOOD)
    assert [finding.rule for finding in check_analysis(stored)] == ["E1"]
    anonymous = EngineAnalysis.from_search(START, config={"multipv": 2}, raw_result=GOOD)
    assert [str(finding) for finding in check_analysis(anonymous)] == [
        "E1 (result): the config records no engine_name",
        "E1 (result): engine_version is not an executable digest: None",
    ]
    undigested = EngineAnalysis.from_search(
        START, config={**CONFIG, "engine_version": "not-a-digest"}, raw_result=GOOD
    )
    assert [finding.rule for finding in check_analysis(undigested)] == ["E1"]


def test_a_result_tied_to_another_position_breaks_e1() -> None:
    after = START.copy()
    after.push_uci("h2h3")
    after.push_uci("h7h6")
    moved = EngineAnalysis.from_search(after, config=CONFIG, raw_result=GOOD)
    assert check_analysis(moved) == []
    [finding] = check_analysis(moved, searched=START)
    assert finding.rule == "E1"
    assert "was searched, but the result is tied to" in finding.detail


def _scored(board: chess.Board, lines: list[dict[str, Any]]) -> EngineAnalysis:
    return EngineAnalysis.from_search(board, config=CONFIG, raw_result=lines)


def test_grounding_holds_for_lines_shown_as_the_engine_sent_them() -> None:
    assert grounding_findings(START, _scored(START, GOOD)) == []


def test_a_board_line_shown_twice_breaks_e10(monkeypatch: pytest.MonkeyPatch) -> None:
    def twice(board: chess.Board, analysis: EngineAnalysis) -> list[board_lines.ScoredLine]:
        first, _ = board_lines.scored_legal_lines(board, analysis)
        return [first, first]

    monkeypatch.setattr(engine_probes, "scored_legal_lines", twice)
    findings = grounding_findings(START, _scored(START, GOOD))
    assert [(finding.rule, finding.line) for finding in findings] == [("E10", 1), ("E10", 1)]


def test_a_citation_for_another_line_breaks_e10(monkeypatch: pytest.MonkeyPatch) -> None:
    def swapped(board: chess.Board, analysis: EngineAnalysis) -> list[board_lines.ScoredLine]:
        first, second = board_lines.scored_legal_lines(board, analysis)
        return [dataclasses.replace(first, citation=second.citation), second]

    monkeypatch.setattr(engine_probes, "scored_legal_lines", swapped)
    findings = grounding_findings(START, _scored(START, GOOD))
    assert [str(finding) for finding in findings] == [
        "E10 (line 1): the line's citation does not name and replay this line"
    ]


def test_unreported_fields_are_disclosed_not_violations() -> None:
    assert unreported(GOOD) == ("wdl", "depth", "seldepth", "nodes")
    assert unreported([{"pv": ["e2e4"]}]) == ("score", "wdl", "depth", "seldepth", "nodes")
    assert unreported([]) == ("score", "wdl", "depth", "seldepth", "nodes")
    assert check_lines(START, [{"pv": ["e2e4"]}], multipv=1) == []


async def _probe_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> list[ProbeResult]:
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, fault)
    config = EngineConfig(binary_path=str(launcher))
    # One at a time: python-chess's PV reports carry no search identity.
    return [await run_probe(config, probe, colour) for probe in PROBES for colour in COLOURS]


@pytest.mark.asyncio
async def test_overlapping_pv_report_captures_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, "none")
    config = EngineConfig(binary_path=str(launcher))
    with unreadable_pvs(), pytest.raises(RuntimeError, match="do not overlap"):
        await run_probe(config, PROBES[0], chess.WHITE)
    # The refused capture left nothing behind: a probe runs normally again.
    assert (await run_probe(config, PROBES[0], chess.WHITE)).state == "pass"


def test_a_capture_racing_from_another_thread_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The first capture stops after its overlap check, before its handler is
    # in place; a second capture from this thread then must be refused.
    checked, release = threading.Event(), threading.Event()
    real = logging.getLogger

    def paused(name: str | None = None) -> logging.Logger:
        if threading.current_thread().name == "first":
            checked.set()
            release.wait(5)
        return real(name)

    monkeypatch.setattr(logging, "getLogger", paused)

    def first() -> None:
        with unreadable_pvs():
            pass

    thread = threading.Thread(target=first, name="first")
    thread.start()
    assert checked.wait(5)
    try:
        with pytest.raises(RuntimeError, match="do not overlap"), unreadable_pvs():
            pass
    finally:
        release.set()
        thread.join(5)
    with unreadable_pvs():
        pass


@pytest.mark.asyncio
async def test_a_well_behaved_engine_passes_every_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = await _probe_all(tmp_path, monkeypatch, "none")
    assert [str(result) for result in results if result.state != "pass"] == []
    assert len(results) == 2 * len(PROBES)


@pytest.mark.asyncio
async def test_an_engine_that_sends_no_score_is_not_reported_not_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = await _probe_all(tmp_path, monkeypatch, "no_score")
    states = {(result.probe, result.state) for result in results}
    decided = {probe.name for probe in PROBES if probe.outlook is not None}
    assert states == {
        (probe.name, "not reported" if probe.name in decided else "pass") for probe in PROBES
    }
    moved = [result for result in results if result.probe == "start"]
    assert all("score" in result.unreported for result in moved)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fault", "rules"),
    [
        ("illegal_move", {"E2"}),
        ("null_move", {"E2"}),
        ("inverted", {"E4", "E5"}),
        ("mate_sign", {"E5"}),
        ("mate_zero", {"E5"}),
        ("extra_line", {"E6"}),
        ("bad_wdl", {"E7"}),
        ("negative_depth", {"E8"}),
        ("illegal_update", {"E2"}),
    ],
)
async def test_each_engine_fault_is_a_violation_of_its_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str, rules: set[str]
) -> None:
    results = await _probe_all(tmp_path, monkeypatch, fault)
    found = {finding.rule for result in results for finding in result.findings}
    assert found == rules, [str(result) for result in results]
    assert all(result.state in ("pass", "violation") for result in results)


async def _start_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> list[dict[str, Any]]:
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, fault)
    analysis = await StockfishAdapter(EngineConfig(binary_path=str(launcher))).analyze_position(
        START.fen(), nodes=1000, multipv=4
    )
    return analysis.raw_result


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["partial_iteration", "duplicate_first_move"])
async def test_a_repeated_first_move_is_never_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    results = await _probe_all(tmp_path, monkeypatch, fault)
    assert [str(result) for result in results if result.state != "pass"] == []


@pytest.mark.asyncio
async def test_lines_cut_off_mid_iteration_come_from_one_point_in_the_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Like Caissa at its node limit: lines 1 and 2 are sent again one ply
    # deeper, and the deeper line 2 starts with line 3's move (#420).
    full = await _start_lines(tmp_path, monkeypatch, "none")
    cut = await _start_lines(tmp_path, monkeypatch, "partial_iteration")
    assert [line["pv"] for line in cut] == [line["pv"] for line in full]
    assert [line["depth"] for line in cut] == [full[0]["depth"] + 1] + [
        line["depth"] for line in full[1:]
    ]
    assert check_lines(START, cut, multipv=4) == []


@pytest.mark.asyncio
async def test_with_no_point_free_of_repeats_the_repeat_is_dropped_and_lines_reranked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = await _start_lines(tmp_path, monkeypatch, "none")
    kept = await _start_lines(tmp_path, monkeypatch, "duplicate_first_move")
    assert [line["pv"] for line in kept] == [full[0]["pv"], full[2]["pv"], full[3]["pv"]]
    assert [line["multipv"] for line in kept] == [1, 2, 3]
    assert check_lines(START, kept, multipv=4) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "board", [START, CHECKMATED, STALEMATE], ids=["start", "mated", "stalemate"]
)
@pytest.mark.parametrize("fault", ["none", "illegal_update", "no_score"])
async def test_lines_without_a_repeat_are_stored_as_python_chess_keeps_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str, board: chess.Board
) -> None:
    # In a finished position the scripted engine sends no info at all.
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, fault)
    _, engine = await chess.engine.popen_uci(str(launcher))
    try:
        limit = chess.engine.Limit(nodes=1000)
        kept = await engine.analyse(board, limit, multipv=4)
        stored = await search(engine, board, limit, 4, deadline_s=30, score_scale=1)
    finally:
        await engine.quit()
    assert stored == lines_from_result(kept, board.turn, score_scale=1)


@pytest.mark.asyncio
async def test_a_missing_capability_is_unsupported_not_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.support.engines import fake_uci_launcher

    launcher, _ = fake_uci_launcher(tmp_path, monkeypatch)
    config = EngineConfig(binary_path=str(launcher))
    [start] = [probe for probe in PROBES if probe.name == "start"]
    result = await run_probe(config, start, chess.WHITE)
    assert result.state == "unsupported"
    assert "MultiPV" in result.reason
