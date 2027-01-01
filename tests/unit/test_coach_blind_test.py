"""The blind test's sheet hides what it must, and the score follows the published rules."""

import json
from pathlib import Path
from typing import Any, Literal

import pytest

from benchmarks.coach_blind_test.sheet import (
    DECIDING,
    MINIMUM,
    PASS_POSITIONAL,
    PASS_UNTRUE,
    REVISION,
    SAMPLE,
    Answer,
    AnswerError,
    Answers,
    Item,
    digest,
    gives_a_reason,
    in_order,
    interval,
    item,
    page,
    read_answers,
    read_key,
    report,
    write,
)
from benchmarks.coach_faults.count import FOLDER
from benchmarks.coach_faults.stored import read
from tests.unit.coach_mistakes import MISTAKES, explain, lesson_of

BAD = {"true": "no", "reason": "no", "helps": "no"}
PROTOCOL = Path(__file__).resolve().parents[2] / "docs/evaluation/coach-blind-test.md"


@pytest.fixture(scope="module")
def items() -> list[Item]:
    """Both halves of a sample, from the two measuring sets. They hold too few lessons with a
    positional reason, so some come twice, as if from another game."""
    left, chosen = dict(SAMPLE), []
    sets = (*MISTAKES, *read(FOLDER / "check.json"))
    for copy, entry in ((copy, entry) for copy in ("", "again") for entry in sets):
        lesson = explain(entry)
        found = item(entry["site"] + copy, entry["fen"], entry["move"], lesson)
        if found is not None and gives_a_reason(lesson) and left[found.group]:
            left[found.group] -= 1
            chosen.append(found)
    assert not any(left.values())
    return in_order(chosen)


def test_the_first_lessons_drawn_of_each_half_decide(items: list[Item]) -> None:
    drawn = list(reversed(items))  # any order of drawing
    shown = in_order(drawn)
    for group, number in DECIDING.items():
        first = [found for found in drawn if found.group == group][:number]
        assert {f.id for f in first} == {f.id for f in shown[:MINIMUM] if f.group == group}
    for part in (shown[:MINIMUM], shown[MINIMUM:]):
        assert [found.id for found in part] == sorted(found.id for found in part)
    assert len(shown) == sum(SAMPLE.values())


@pytest.mark.parametrize("answered", [MINIMUM, MINIMUM + 7, sum(SAMPLE.values())])
@pytest.mark.parametrize("unrated", [0, 1])
def test_the_judge_can_stop_after_the_deciding_lessons(
    tmp_path: Path, items: list[Item], answered: int, unrated: int
) -> None:
    some = _answers(items[:answered])
    saved = {number: answer.model_dump() for number, answer in some.items()}
    path = _file(tmp_path / "some.json", items, saved, unrated)
    if answered + unrated > len(items):
        with pytest.raises(AnswerError, match="every lesson is answered"):
            read_answers(path, items)
        return
    read = read_answers(path, items)
    assert (read.answers, read.unrated) == (some, unrated)
    extra = [s for s in report(items, read) if s.startswith("Extra lessons")]
    told = (
        f"Extra lessons: {answered - MINIMUM}. They don't change the result. "
        f"Opened and not rated: {unrated}."
    )
    assert extra == ([told] if answered > MINIMUM or unrated else [])


def _answers(items: list[Item], **changes: str) -> dict[str, Answer]:
    good = {"own": "It loses a pawn", "true": "yes", "reason": "yes", "helps": "yes", "note": ""}
    return {found.id: Answer(**(good | changes)) for found in items}  # type: ignore[arg-type]


def _saved(items: list[Item], answers: dict[str, Answer], unrated: Literal[0, 1] = 0) -> Answers:
    return Answers(protocol=REVISION, sample=digest(items), answers=answers, unrated=unrated)


def _file(path: Path, items: list[Item], answers: dict[str, Any], unrated: int = 0) -> Path:
    saved = {
        "protocol": REVISION,
        "sample": digest(items),
        "answers": answers,
        "unrated": unrated,
    }
    path.write_text(json.dumps(saved), encoding="utf-8")
    return path


def test_a_lesson_without_a_reason_is_not_judged() -> None:
    assert not gives_a_reason(lesson_of("vaa06ch4"))
    assert all(gives_a_reason(lesson_of(game)) for game in ("ge2p3nb9", "jblgpsx2", "rpzrf8yk"))


def test_the_sheet_names_no_group_and_no_game(items: list[Item]) -> None:
    shown = page(items)
    assert "lichess" not in shown and '"group"' not in shown and 'material"' not in shown
    assert all(found.id in shown for found in items)


def test_a_good_move_is_no_mistake_to_judge() -> None:
    fine = [entry for entry in MISTAKES if explain(entry).kind == "fine"]
    assert fine and all(item(e["site"], e["fen"], e["move"], explain(e)) is None for e in fine)


def test_the_limits_are_the_published_ones(items: list[Item]) -> None:
    text = PROTOCOL.read_text(encoding="utf-8")
    assert f"**{PASS_POSITIONAL} of the {DECIDING['positional']}**" in text
    assert f"**{PASS_UNTRUE} of the {MINIMUM}**" in text
    assert f"{sum(SAMPLE.values())} real mistakes" in text
    low, high = interval(PASS_POSITIONAL, DECIDING["positional"])
    assert f"from {low:.0%} to {high:.0%}" in text


@pytest.mark.parametrize(
    ("helpful", "untrue", "passed"), [(21, 1, True), (20, 0, False), (30, 2, False)]
)
def test_the_result_follows_the_limits(
    items: list[Item], helpful: int, untrue: int, passed: bool
) -> None:
    answers = _answers(items)
    deciding = items[:MINIMUM]
    positional = [found.id for found in deciding if found.group == "positional"]
    material = [found.id for found in deciding if found.group == "material"]
    for number in positional[helpful:]:
        answers[number] = answers[number].model_copy(update={"helps": "no"})
    for number, word in zip(material[:untrue], ["no", "can't tell", "no"], strict=False):
        answers[number] = answers[number].model_copy(update={"true": word})
    # The result is the same without any extra lesson, with one that the judge opened and left, and
    # with every one of them wrong.
    fewer = {found.id: answers[found.id] for found in deciding}
    wrong = {found.id: answers[found.id].model_copy(update=BAD) for found in items[MINIMUM:]}
    for told in (
        _saved(items, fewer),
        _saved(items, fewer, 1),
        _saved(items, answers),
        _saved(items, answers | wrong),
    ):
        assert any(s.startswith("**Passed.**") for s in report(items, told)) is passed


def test_the_key_and_the_answers_belong_together(tmp_path: Path, items: list[Item]) -> None:
    write(tmp_path / "test", items, {"commit": "0"})
    assert read_key(tmp_path / "test") == items
    with pytest.raises(SystemExit, match="drawn once"):
        write(tmp_path / "test", items, {})
    good = {number: answer.model_dump() for number, answer in _answers(items).items()}
    assert read_answers(_file(tmp_path / "good.json", items, good), items).answers == _answers(
        items
    )

    first = items[0].id
    for name, answers, problem in (
        ("open", {k: v for k, v in good.items() if k != first}, "first 60 lessons"),
        ("few", dict(list(good.items())[: MINIMUM - 1]), "first 60 lessons"),
        ("skipped", {k: v for k, v in good.items() if k != items[MINIMUM].id}, "in order"),
        ("word", good | {first: good[first] | {"true": "maybe"}}, "complete"),
        ("own", good | {first: good[first] | {"own": " "}}, "own"),
    ):
        with pytest.raises(AnswerError, match=problem):
            read_answers(_file(tmp_path / f"{name}.json", items, answers), items)
    with pytest.raises(AnswerError, match="another sheet"):
        read_answers(_file(tmp_path / "other.json", items[1:], good), items)

    key = json.loads((tmp_path / "test/key.json").read_text(encoding="utf-8"))
    key["items"][0]["group"] = "material" if items[0].group == "positional" else "positional"
    (tmp_path / "test/key.json").write_text(json.dumps(key), encoding="utf-8")
    with pytest.raises(AnswerError, match="changed"):
        read_key(tmp_path / "test")

    (tmp_path / "test/key.json").write_text('{"protocol": 1', encoding="utf-8")
    with pytest.raises(AnswerError, match="not a complete key"):
        read_key(tmp_path / "test")
    with pytest.raises(AnswerError, match="missing"):
        read_key(tmp_path / "nothing")
