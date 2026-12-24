"""The blind transfer test's positions keep every rule, and each rule can fail."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import replace
from hashlib import sha256
from typing import Any

import chess
import pytest
from pydantic import ValidationError

from benchmarks.transfer_probes.recheck import read_recheck
from benchmarks.transfer_probes.rules import (
    AVOID_IDEAS,
    CAPTURE,
    CHECK,
    ENGINES,
    FIND_IDEAS,
    FORK,
    HANGING,
    MANIFEST,
    RECORDED,
    ScoredMove,
    Search,
    collection_problems,
    position_problems,
    read_searches,
)
from spot64.content.transfer_catalog import WITHDRAWN_TRANSFER_POSITIONS
from spot64.content.transfer_probes import PROBES_PATH, ProbePosition, probe_positions
from spot64.learning.diagnosis.trust import TRUSTED_CODES

Searches = dict[str, Search]
Change = Callable[[ProbePosition, ScoredMove], ScoredMove]

LOSING = -2000


@pytest.fixture(scope="module")
def recorded() -> dict[str, Searches]:
    return read_searches()


def test_every_position_keeps_every_rule(recorded: dict[str, Searches]) -> None:
    positions = probe_positions()
    assert {position.id for position in positions} == recorded.keys()
    problems = {
        position.id: found
        for position in positions
        if (found := position_problems(position, recorded[position.id]))
    }
    assert problems == {}


def test_the_positions_work_together() -> None:
    assert collection_problems(probe_positions()) == []


def test_the_files_are_the_ones_the_recorded_run_wrote() -> None:
    """A position changed by hand would no longer be one the published rule chose."""
    recorded = json.loads(MANIFEST.read_text(encoding="utf-8"))["sha256"]
    files = [PROBES_PATH, *(RECORDED / f"{engine}.jsonl" for engine in ENGINES)]
    assert recorded == {path.name: sha256(path.read_bytes()).hexdigest() for path in files}


def test_ten_times_the_effort_confirms_every_verdict(recorded: dict[str, Searches]) -> None:
    run, recheck = read_recheck()
    assert run["positions_sha256"] == sha256(PROBES_PATH.read_bytes()).hexdigest()
    for position in probe_positions():
        search = recheck[position.id]
        if position.idea is not None:
            assert search.sound == set(position.accepted_moves), position.id
        else:
            # No player may fail with a move that a longer search calls harmless.
            failed = recorded[position.id][ENGINES[0]].failing
            assert min(search.loss[uci] for uci in failed) > 0.15, position.id


def test_the_ideas_are_the_mistakes_that_become_lessons() -> None:
    assert {*FIND_IDEAS, *AVOID_IDEAS} == TRUSTED_CODES


def test_no_withdrawn_position_returns() -> None:
    withdrawn = {chess.Board(position.fen).board_fen() for position in WITHDRAWN_TRANSFER_POSITIONS}
    assert withdrawn.isdisjoint(chess.Board(p.fen).board_fen() for p in probe_positions())


@pytest.mark.parametrize(
    "change",
    [{"rating": None}, {"safe_kind": "fork"}, {"idea": None}, {"idea": None, "rating": None}],
)
def test_a_position_measures_a_rated_idea_or_is_safe(change: dict[str, Any]) -> None:
    position = _first(idea=HANGING).model_dump()
    with pytest.raises(ValidationError, match="an idea and a rating"):
        ProbePosition(**{**position, **change})


def _first(**fields: Any) -> ProbePosition:
    return next(
        position
        for position in probe_positions()
        if all(getattr(position, name) == value for name, value in fields.items())
    )


def _changed(searches: Searches, position: ProbePosition, change: Change) -> Searches:
    return {
        engine: Search(change(position, move) for move in search.moves.values())
        for engine, search in searches.items()
    }


def _second_answer(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    first_wrong = min(
        found.uci()
        for found in chess.Board(position.fen).legal_moves
        if found.uci() not in position.accepted_moves
    )
    return _scored(move, 600) if move.uci in (*position.accepted_moves, first_wrong) else move


def _borderline(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    # 50% for the answer and 40% for every other move.
    return _scored(move, 0 if move.uci in position.accepted_moves else -110)


def _lost(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    return _scored(move, -300 if move.uci in position.accepted_moves else LOSING)


def _without_reply(_position: ProbePosition, move: ScoredMove) -> ScoredMove:
    return replace(move, score_cp=move.score_cp or 0, score_mate=None, reply=())


def _small_check(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    return _scored(move, 299 if move.uci in position.accepted_moves else LOSING)


def _winning(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    return _scored(move, 900 if move.uci in position.accepted_moves else LOSING)


def _one_good_move(position: ProbePosition, move: ScoredMove) -> ScoredMove:
    if move.uci not in position.accepted_moves:
        return _scored(move, LOSING)
    # 50% for one move, 40% for the others.
    return _scored(move, 0 if move.uci == position.accepted_moves[0] else -110)


def _scored(move: ScoredMove, score_cp: int) -> ScoredMove:
    return replace(move, score_cp=score_cp, score_mate=None)


@pytest.mark.parametrize(
    ("fields", "change", "problem"),
    [
        ({"idea": HANGING}, _second_answer, "the accepted move is not the only good one"),
        ({"idea": FORK}, _second_answer, "the accepted move is not the only good one"),
        ({"idea": HANGING}, _borderline, "a move is neither good nor clearly wrong"),
        ({"idea": HANGING}, _lost, "lost for the side to move"),
        ({"idea": None}, _lost, "lost for the side to move"),
        (
            {"idea": HANGING},
            _without_reply,
            "too few wrong moves make the measured mistake",
        ),
        ({"idea": CHECK}, _small_check, "missing the accepted move would be another lesson"),
        ({"idea": None}, _winning, "already winning"),
        ({"idea": None}, _one_good_move, "too few good moves"),
    ],
)
@pytest.mark.parametrize("engine", ENGINES)
def test_a_position_is_refused_when_either_engine_objects(
    recorded: dict[str, Searches],
    fields: dict[str, Any],
    change: Change,
    problem: str,
    engine: str,
) -> None:
    position = _first(**fields)
    searches = recorded[position.id]
    objecting = {**searches, engine: _changed(searches, position, change)[engine]}
    assert f"{engine}: {problem}" in position_problems(position, objecting)


@pytest.mark.parametrize(("idea", "other"), [(FORK, CAPTURE), (CAPTURE, FORK), (FORK, CHECK)])
def test_the_answer_must_carry_out_the_measured_idea(
    recorded: dict[str, Searches], idea: str, other: str
) -> None:
    position = _first(idea=idea)
    mislabelled = position.model_copy(update={"idea": other})
    assert position_problems(mislabelled, recorded[position.id]) == [
        f"{engine}: missing the accepted move would be another lesson" for engine in ENGINES
    ]


def test_every_legal_move_needs_a_score_from_both_engines(recorded: dict[str, Searches]) -> None:
    position = _first(idea=HANGING)
    searches = recorded[position.id]
    refused = ["not every legal move is scored by both engines"]
    one_engine = {ENGINES[0]: searches[ENGINES[0]]}
    assert position_problems(position, one_engine) == refused
    incomplete = Search(list(searches[ENGINES[1]].moves.values())[:-1])
    assert position_problems(position, {**searches, ENGINES[1]: incomplete}) == refused


def _searches(fen: str, best: Iterable[str]) -> Searches:
    good = set(best)
    moves = [
        ScoredMove(move.uci(), 0 if move.uci() in good else LOSING, None, ())
        for move in chess.Board(fen).legal_moves
    ]
    return dict.fromkeys(ENGINES, Search(moves))


@pytest.mark.parametrize(
    ("fen", "answer", "problem"),
    [
        ("4k3/8/8/8/8/8/4P3/4K2R w K - 0 1", "e2e4", "too few pieces"),
        (
            "rnbqk1nr/pppp1ppp/8/4p3/1b1P4/8/PPP1PPPP/RNBQKBNR w KQkq - 1 3",
            "c2c3",
            "the side to move is in check",
        ),
        ("k7/8/8/p1p1p1p1/P1P1P1P1/8/8/K7 w - - 0 1", "a1b1", "too few legal moves"),
        (
            "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
            "e4d5",
            "the safe move is a capture, a check or a promotion",
        ),
    ],
)
def test_an_unsuitable_board_is_refused(fen: str, answer: str, problem: str) -> None:
    position = _first(idea=HANGING).model_copy(update={"fen": fen, "accepted_moves": (answer,)})
    assert problem in position_problems(position, _searches(fen, [answer]))


def test_an_impossible_position_is_refused() -> None:
    fen = "8/8/8/8/8/8/PPPPPPPP/RNBQKBNR w - - 0 1"
    position = _first(idea=HANGING).model_copy(update={"fen": fen})
    refused = ["not a legal position in its standard form"]
    assert position_problems(position, {}) == refused


def test_a_safe_position_accepts_exactly_the_moves_that_do_not_fail(
    recorded: dict[str, Searches],
) -> None:
    position = _first(idea=None)
    fewer = position.model_copy(update={"accepted_moves": position.accepted_moves[1:]})
    for engine in ENGINES:
        expected = f"{engine}: the accepted moves are not exactly those that don't clearly fail"
        assert expected in position_problems(fewer, recorded[position.id])


@pytest.mark.parametrize(
    ("accepted", "problem"), [(None, "too few moves fail"), (3, "too many moves fail")]
)
def test_a_safe_position_is_neither_harmless_nor_demanding(
    accepted: int | None, problem: str
) -> None:
    position = _first(idea=None)
    moves = tuple(move.uci() for move in chess.Board(position.fen).legal_moves)[:accepted]
    changed = position.model_copy(update={"accepted_moves": moves})
    problems = position_problems(changed, _searches(position.fen, moves))
    assert f"{ENGINES[0]}: {problem}" in problems


@pytest.mark.parametrize("kind", ["fork", "capture", "check"])
def test_a_tempting_move_must_look_good_and_fail(recorded: dict[str, Searches], kind: str) -> None:
    position = _first(idea=None, safe_kind=kind)
    accepted = position.model_copy(
        update={"accepted_moves": (*position.accepted_moves, position.tempting_move)}
    )
    assert "the tempting move is accepted" in position_problems(accepted, recorded[position.id])
    missing = position.model_copy(update={"tempting_move": None})
    assert position_problems(missing, recorded[position.id]) == [
        "the tempting move does not look like the idea"
    ]


def test_an_attacked_piece_must_be_safe_to_leave() -> None:
    fen = chess.STARTING_FEN
    moves = tuple(move.uci() for move in chess.Board(fen).legal_moves)
    quiet = _first(idea=None, safe_kind="attacked").model_copy(
        update={"fen": fen, "accepted_moves": moves[:12]}
    )
    problems = position_problems(quiet, _searches(fen, quiet.accepted_moves))
    assert problems == ["no piece only looks attacked"]


def _collection_after(change: Callable[[list[ProbePosition]], None]) -> str:
    positions = list(probe_positions())
    change(positions)
    return "\n".join(collection_problems(positions))


def test_a_repeated_or_nearly_equal_position_is_refused() -> None:
    def copy_first(positions: list[ProbePosition]) -> None:
        positions[1] = positions[1].model_copy(
            update={"fen": positions[0].fen, "id": positions[0].id}
        )

    problems = _collection_after(copy_first)
    assert "repeats" in problems
    assert "nearly the same position" in problems


def test_a_missing_position_is_refused() -> None:
    assert "wrong number of positions" in _collection_after(lambda positions: positions.pop())


def test_sets_of_unequal_difficulty_are_refused() -> None:
    def harder(positions: list[ProbePosition]) -> None:
        for index, position in enumerate(positions):
            if position.idea == FORK and position.test_set == 2 and position.rating is not None:
                positions[index] = position.model_copy(update={"rating": position.rating + 60})

    assert "the sets differ in difficulty" in _collection_after(harder)


def test_a_set_with_one_kind_of_safe_position_is_refused() -> None:
    def all_attacked(positions: list[ProbePosition]) -> None:
        for index, position in enumerate(positions):
            if position.idea is None and position.test_set == 1:
                positions[index] = position.model_copy(update={"safe_kind": "attacked"})

    assert "are not balanced" in _collection_after(all_attacked)


def test_safe_positions_that_look_different_are_refused() -> None:
    def emptier(positions: list[ProbePosition]) -> None:
        for index, position in enumerate(positions):
            if position.idea is None:
                board = chess.Board(position.fen)
                for square in list(board.pieces(chess.PAWN, chess.WHITE)):
                    board.remove_piece_at(square)
                positions[index] = position.model_copy(update={"fen": board.fen()})

    assert "stand out by their pieces" in _collection_after(emptier)
