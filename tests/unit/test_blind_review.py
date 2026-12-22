from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import chess
import pytest

from benchmarks.diagnosis import blind_review
from benchmarks.diagnosis.blind_review import Answer, Item
from spot64.learning.diagnosis.trust import TRUSTED_CODES

HANGING = "board_awareness.hanging_piece"
MATE = "threat_processing.allowed_mate"


def _items(label: str | None, count: int, first: int = 0) -> list[Item]:
    return [
        Item(f"{n:08x}", f"game-{n // 2}", chess.STARTING_FEN, None, "e2e4", label)
        for n in range(first, first + count)
    ]


def _answer(cause: str, *also: str) -> Answer:
    return Answer(cause=cause, also=list(also), note="")


def _saved(chosen: list[Item], answers: dict[str, Answer]) -> dict[str, Any]:
    """What a page saves for coach A's first booklet."""
    return {
        "protocol": blind_review.REVISION,
        "sample": blind_review.digest(chosen),
        "coach": "A",
        "booklet": 1,
        "answers": {item_id: answer.model_dump() for item_id, answer in answers.items()},
    }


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
    named = blind_review.page("A", 1, 1, _items(HANGING, 4), "digest")
    assert named == blind_review.page("A", 1, 1, _items(None, 4), "digest")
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


def test_the_ids_on_a_page_do_not_follow_the_selection() -> None:
    """The lowest ids of a label once made up its sample, so an id hinted at the label."""
    pool = [
        Item(blind_review._order("shown", str(n))[:8], "game", chess.STARTING_FEN, None, "e2e4", c)
        for c in (HANGING, None)
        for n in range(600 if c else 1200)
    ]
    chosen = {item.id for item in blind_review.sample(pool) if item.label == HANGING}
    lowest = sorted(item.id for item in pool if item.label == HANGING)[: len(chosen)]
    assert chosen != set(lowest)
    assert max(chosen) > "a" > "2" > min(chosen)


def test_the_key_keeps_the_labels_the_booklets_were_made_with(tmp_path: Path) -> None:
    chosen = [*_items(HANGING, 2), *_items(None, 1, 10)]
    out = tmp_path / "review"
    blind_review.prepare(out, chosen, "a" * 40)
    assert blind_review.read_key(out) == chosen
    key = json.loads((out / blind_review.KEY).read_text())
    assert key["commit"] == "a" * 40
    # Nothing a coach receives holds the key.
    for coach in blind_review.COACHES:
        [booklet] = (out / f"coach-{coach}").iterdir()
        assert HANGING not in booklet.read_text().replace(f'value="{HANGING}"', "")
        assert key["sample"] in booklet.read_text()
    key["items"][0]["label"] = MATE
    (out / blind_review.KEY).write_text(json.dumps(key))
    with pytest.raises(blind_review.AnswerError, match="changed after the booklets"):
        blind_review.read_key(out)


def test_complete_answer_files_are_read(tmp_path: Path) -> None:
    chosen = _items(HANGING, 2)
    answers = {item.id: _answer(HANGING, MATE) for item in chosen}
    path = tmp_path / "a"
    path.write_text(json.dumps(_saved(chosen, answers)))
    assert blind_review.read_answers([path], chosen) == {"A": answers, "B": {}}


@pytest.mark.parametrize(
    "change,message",
    [
        ({"answers": {}}, "exactly the moves"),
        ({"booklet": 0}, "exactly the moves"),
        ({"coach": "C"}, "not a complete answer file"),
        ({"sample": "other"}, "another sample"),
        ({"protocol": "other"}, "another sample"),
        ({"cause": "tactics.pin"}, "unknown cause"),
        ({"cause": None}, "not a complete answer file"),
        ({"also": "none"}, "not a complete answer file"),
        ({"also": ["tactics.pin"]}, "unknown cause"),
    ],
)
def test_an_answer_file_that_does_not_fit_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    chosen = _items(HANGING, 2)
    saved = _saved(chosen, {item.id: _answer(HANGING) for item in chosen})
    target = saved if set(change) <= set(saved) else saved["answers"][chosen[0].id]
    target.update(change)
    path = tmp_path / "a"
    path.write_text(json.dumps(saved))
    with pytest.raises(blind_review.AnswerError, match=message):
        blind_review.read_answers([path], chosen)


def test_a_booklet_cannot_be_counted_twice(tmp_path: Path) -> None:
    chosen = _items(HANGING, 2)
    path = tmp_path / "a"
    path.write_text(json.dumps(_saved(chosen, {item.id: _answer(HANGING) for item in chosen})))
    with pytest.raises(blind_review.AnswerError, match="came twice"):
        blind_review.read_answers([path, path], chosen)
