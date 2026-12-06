import json
from collections import Counter
from pathlib import Path

import chess
import pytest

from benchmarks.factor_calibration.evaluate_weak_squares import (
    ASSIGNMENTS,
    INPUT_SHA256,
    evaluate,
    select_positions,
)
from benchmarks.factor_calibration.record_positions import config_sha256
from spot64.explanations.weak_squares import find_weak_square

CASES = Path(__file__).resolve().parents[2] / "benchmarks/factor_calibration/weak-square-cases.json"
ROOK_ENTRY = "8/8/7k/8/8/8/8/K3R3 w - - 0 1"


def test_replay_every_sampled_family_without_the_external_registry():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    assert len(cases) == len({c["family"] for c in cases}) == 40
    hits = {}
    for case in cases:
        pv = case["pv_uci"].split()
        board = chess.Board(case["fen"])
        assert case["side_to_move"] == ("White" if board.turn else "Black")
        assert case["pv_san"] == board.variation_san(map(chess.Move.from_uci, pv))
        evidence = find_weak_square(case["fen"], pv, 25, case["cp_white"])
        if evidence is None:
            assert case["entry_ply"] is case["explanation"] is None
            continue
        assert evidence.line == tuple(pv[: case["entry_ply"]])
        assert case["explanation"] == evidence.explanation()
        hits[case["id"]] = (case["entry_ply"], evidence.square)
    assert hits == {
        22327: (9, "e3"),
        24307: (10, "d3"),
        25260: (7, "c7"),
        31208: (2, "e6"),
        31226: (2, "f7"),
        31764: (6, "d6"),
        34136: (7, "h6"),
        35092: (1, "h7"),
        43181: (1, "e4"),
    }


def test_pawn_guard_can_change_before_entry():
    fen = "8/5p2/7k/8/8/8/8/K3R3 b - - 0 1"
    assert chess.F7 in chess.Board(fen).attackers(chess.BLACK, chess.E6)
    evidence = find_weak_square(fen, ["f7f5", "e1e6"], 25, 50)
    assert evidence is not None
    assert evidence.move == "2. Re6+"
    assert evidence.line == ("f7f5", "e1e6")
    assert "checks the king on h6. After that move, no black pawn guards e6" in (
        evidence.explanation()
    )


@pytest.mark.parametrize(
    ("group", "score"), [(None, 100), (24, 100), (25, None), (25, 49), (25, -49), (25, -100)]
)
def test_requires_assessment_and_entry_by_the_favoured_side(group, score):
    assert find_weak_square(ROOK_ENTRY, ["e1e6"], group, score) is None


@pytest.mark.parametrize(
    ("fen", "uci"),
    [
        ("8/5p2/7k/8/8/8/8/K3R3 w - - 0 1", "e1e6"),  # Pawn on f7 guards e6.
        ("8/3p4/8/7k/8/8/8/K3R3 w - - 0 1", "e1e5"),  # d7-d6 could guard e5.
        ("8/8/5k2/8/8/8/8/K3R3 w - - 0 1", "e1e6"),  # King can take the rook.
        ("4k3/8/8/8/4B3/8/8/K3R3 w - - 0 1", "e4h7"),  # Only the rook gives check.
        (ROOK_ENTRY, "e1e5"),  # Safe entry without a check or new attack.
    ],
)
def test_no_claim_without_all_the_board_evidence(fen, uci):
    assert find_weak_square(fen, [uci], 25, 100) is None


def test_entry_after_the_twelfth_ply_is_outside_the_window():
    wait = ["a1b1", "h6h5", "b1a1", "h5h6"] * 3
    assert find_weak_square(ROOK_ENTRY, wait + ["e1e6"], 25, 100) is None


@pytest.mark.parametrize("bad_tail", ["0000", "h6h1"])
def test_rejects_invalid_line_even_after_a_match(bad_tail):
    with pytest.raises(ValueError):
        find_weak_square(ROOK_ENTRY, ["e1e6", bad_tail], 25, 100)


def test_selection_uses_lowest_id_and_every_family_touching_review():
    # Position 2 was reviewed in another group, in books from two families.
    games = {2: {20, 21}, 3: {30}, 4: {21}, 5: {20}, 6: {60, 61}, 7: {31}}
    families = {g: (g, "test") for g in (20, 21, 30, 60, 61)}
    families[31] = families[30]
    assignments = {
        str(i): {"position_id": i, "component": "25" if i != 2 else "1", "partition": "test"}
        for i in reversed(games)
    }
    selected, counts = select_positions(assignments, games, families, {2})
    assert [(r["position_id"], family, game) for r, family, game in selected] == [(3, 30, 30)]
    assert counts["reviewed_family"] == 2
    assert counts["later_in_family"] == counts["ambiguous_or_missing_family"] == 1


def test_evaluator_rejects_a_changed_group_even_if_the_board_is_identical(tmp_path, monkeypatch):
    from benchmarks.engines.compat import file_sha256

    path = tmp_path / ASSIGNMENTS
    path.parent.mkdir(parents=True)
    assignment = f"position_id,fen,component,partition\n43181,{ROOK_ENTRY},25,test\n"
    path.write_text(assignment, encoding="utf-8")
    monkeypatch.setitem(INPUT_SHA256, ASSIGNMENTS, file_sha256(path))
    path.write_text(assignment.replace(",25,", ",24,"), encoding="utf-8")
    with pytest.raises(ValueError, match="assignments.csv differs"):
        evaluate(tmp_path)


def test_published_run_identifies_its_inputs_and_compares_every_note():
    run = json.loads(CASES.read_text(encoding="utf-8"))
    identity = run["provenance"].copy()
    assert len(identity.pop("commit")) == 40
    assert identity.pop("dirty") is False
    digest = identity.pop("config_sha256")
    assert digest == config_sha256({**identity, "engine": run["engine"]})
    assert identity["inputs_sha256"] == {path.as_posix(): sha for path, sha in INPUT_SHA256.items()}

    report = CASES.with_name("weak-squares.md").read_text(encoding="utf-8")
    sections = {s.split(" · ", 1)[0]: s for s in report.split("\n### ")[1:]}
    cases = run["cases"]
    assert run["selection"]["matched"] == sum(c["entry_ply"] is not None for c in cases)
    assert Counter(c["book_judgment"] for c in cases) == {
        "Different idea": 18,
        "Same continuation": 1,
        "Too little to judge": 21,
    }
    for case in cases:
        section = sections[str(case["id"])]
        assert case["fen"] in section and case["pv_san"] in section
        assert "<br>".join(case["note"].splitlines()) in section
        assert case["book_reason"]
        assert f"{case['book_judgment']}. {case['book_reason']}" in section
