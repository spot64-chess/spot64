from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import chess
import pytest

from benchmarks.diagnosis import blind_review
from benchmarks.diagnosis.blind_review import Item
from spot64.learning.diagnosis.trust import TRUSTED_CODES

HANGING = "board_awareness.hanging_piece"
MATE = "threat_processing.allowed_mate"


def _items(label: str | None, count: int, first: int = 0) -> list[Item]:
    return [
        Item(f"{n:08x}", f"game-{n // 2}", chess.STARTING_FEN, None, "e2e4", label)
        for n in range(first, first + count)
    ]


def _answer(cause: str, *also: str) -> dict[str, Any]:
    return {"cause": cause, "also": list(also), "note": ""}


def _file(path: Path, coach: str, booklet: int, answers: dict[str, dict[str, Any]]) -> Path:
    saved = {
        "protocol": blind_review.REVISION,
        "coach": coach,
        "booklet": booklet,
        "answers": answers,
    }
    path.write_text(json.dumps(saved))
    return path


def test_the_coaches_can_choose_every_mistake_spot64_names() -> None:
    assert set(blind_review.TYPES) == TRUSTED_CODES


@pytest.mark.asyncio
async def test_the_sample_is_the_published_one() -> None:
    """The protocol page names these counts; a detector change must not move them unnoticed."""
    chosen = blind_review.sample(await blind_review.labelled_moves())
    assert Counter(item.label for item in chosen) == {
        None: 62,
        **dict.fromkeys(blind_review.TYPES, 62),
        "tactics.fork.knight": 13,
    }
    assert len({item.id for item in chosen}) == len(chosen)


def test_every_booklet_has_the_same_mix_and_no_move_twice() -> None:
    chosen = [*_items(HANGING, 62), *_items(MATE, 62, 100), *_items(None, 62, 200)]
    dealt = blind_review.booklets(chosen)
    assert sorted(item.id for items in dealt for item in items) == sorted(i.id for i in chosen)
    for label in (HANGING, MATE, None):
        counts = [sum(item.label == label for item in items) for items in dealt]
        assert max(counts) - min(counts) <= 1


def test_a_booklet_does_not_give_the_label_away() -> None:
    """Pages for the same moves must be the same whatever Spot64 calls them."""
    named = blind_review.page("A", 1, 1, _items(HANGING, 4))
    assert named == blind_review.page("A", 1, 1, _items(None, 4))
    assert "game-0" not in named


def test_the_report_counts_each_coach_and_withholds_small_samples() -> None:
    chosen = [*_items(HANGING, 40), *_items(MATE, 29, 100), *_items(None, 1, 200)]
    first = {item.id: _answer(item.label or "no_mistake") for item in chosen}
    second = dict(first)
    for item in chosen[:24]:
        second[item.id] = _answer(MATE, HANGING)
    lines = blind_review.report(chosen, {"A": first, "B": second})
    [hanging] = [line for line in lines if line.startswith("| Left a piece hanging")]
    # 40 and 16 of 40 agree: a mean of exactly 70% meets the bar.
    assert "100% (91% to 100%)" in hanging and "40% (26% to 55%)" in hanging
    assert hanging.endswith("| 70% | 100% | meets 70% |")
    [mate] = [line for line in lines if line.startswith("| Allowed checkmate")]
    assert mate.endswith("| not decided: fewer than 30 moves |")

    second[chosen[24].id] = _answer("other")
    lines = blind_review.report(chosen, {"A": first, "B": second})
    assert any("| Left a piece hanging" in line and "below 70%" in line for line in lines)


def test_only_moves_both_coaches_answered_count() -> None:
    chosen = _items(HANGING, 40)
    first = {item.id: _answer(HANGING) for item in chosen}
    second = {item.id: _answer("other") for item in chosen[:30]}
    lines = blind_review.report(chosen, {"A": first, "B": second})
    assert lines[0] == "30 of 40 moves answered by both coaches."
    assert any("| Left a piece hanging | 30 |" in line and "| 50% |" in line for line in lines)


def test_a_report_without_answers_has_no_result() -> None:
    lines = blind_review.report(_items(HANGING, 40), {"A": {}, "B": {}})
    assert lines[0].startswith("0 of 40") and not any("meets" in line for line in lines)


@pytest.mark.parametrize(
    "pairs,expected",
    [
        # Agreement in half the cases with even habits is what chance gives.
        ([("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")], 0),
        ([("a", "a"), ("b", "b")], 1),
        ([("a", "b"), ("b", "a")], -1),
        # Both always say the same thing: agreement beyond chance can't be measured.
        ([("a", "a"), ("a", "a")], None),
        ([], None),
    ],
)
def test_kappa(pairs: list[tuple[str, str]], expected: float | None) -> None:
    assert blind_review.kappa(pairs) == expected


def test_complete_answer_files_are_read(tmp_path: Path) -> None:
    dealt = [_items(HANGING, 2), _items(MATE, 1, 10)]
    answers = {item.id: _answer(HANGING, MATE) for item in dealt[0]}
    read = blind_review.read_answers([_file(tmp_path / "a", "A", 1, answers)], dealt)
    assert read == {"A": answers, "B": {}}


@pytest.mark.parametrize(
    "problem",
    ["missing move", "unknown cause", "no cause", "other booklet", "twice", "other coach"],
)
def test_an_answer_file_that_does_not_fit_is_refused(tmp_path: Path, problem: str) -> None:
    dealt = [_items(HANGING, 2)]
    answers: dict[str, dict[str, Any]] = {item.id: _answer(HANGING) for item in dealt[0]}
    if problem == "missing move":
        answers.popitem()
    elif problem == "unknown cause":
        answers[dealt[0][0].id] = _answer("tactics.pin")
    elif problem == "no cause":
        answers[dealt[0][0].id]["cause"] = None
    path = _file(
        tmp_path / "a",
        "C" if problem == "other coach" else "A",
        0 if problem == "other booklet" else 1,
        answers,
    )
    with pytest.raises(blind_review.AnswerError):
        blind_review.read_answers([path] * (2 if problem == "twice" else 1), dealt)
