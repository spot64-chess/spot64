"""The blind wording comparison: a fair sample, a page that gives nothing away, a fixed gate.

The versions hold only fact tokens, not lesson text.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import pytest

from benchmarks.narrator import lesson_comparison
from benchmarks.narrator.lesson_comparison import (
    KINDS,
    PER_KIND,
    Answer,
    Case,
    ComparisonError,
    Row,
    Verdict,
    coverage,
    gate,
    page,
    prepare,
    read_answers,
    read_catalogue,
    read_key,
    report,
    sample,
)
from spot64.explanations.lesson_frames import TEACHING_GUARDS, TeachingGuard
from spot64.explanations.lesson_teaching import TeachingVersion
from spot64.learning.evaluation.engine_gate import digest, write_recording

_ROOT = Path(__file__).resolve().parents[2]
_FORK = "tactics.fork.knight"
_BLANKS = {
    TeachingGuard.HANGING_EXCHANGE: "{reply}",
    TeachingGuard.DIRECT_THREAT: "{reply}",
    TeachingGuard.MATING_LINE: "{reply}",
}


def _versions() -> list[dict[str, Any]]:
    return [
        {
            "id": f"probe{number}-{letter}",
            "revision": 7,
            "diagnosis": code,
            "tier": "short" if letter == "c" else "full",
            "sentences": [
                {
                    "guard": TEACHING_GUARDS[code],
                    "template": f"{_BLANKS.get(TEACHING_GUARDS[code], '{alternative}')} ({letter})",
                }
            ],
        }
        for number, code in enumerate(KINDS)
        for letter in "abc"
    ]


def _catalogue(path: Path, versions: list[dict[str, Any]]) -> tuple[TeachingVersion, ...]:
    path.write_text(json.dumps(versions), encoding="utf-8")
    return read_catalogue(path)


@pytest.fixture(scope="module")
def versions(tmp_path_factory: pytest.TempPathFactory) -> tuple[TeachingVersion, ...]:
    return _catalogue(tmp_path_factory.mktemp("catalogue") / "versions.json", _versions())


@pytest.fixture(scope="module")
def pool(versions: tuple[TeachingVersion, ...]) -> list[Case]:
    return asyncio.run(lesson_comparison.cases(versions))


@pytest.fixture(scope="module")
def rows(pool: list[Case], versions: tuple[TeachingVersion, ...]) -> list[Row]:
    return sample(pool, versions)


def test_the_sample_shows_every_version_once_beside_as_many_of_todays_texts(
    rows: list[Row], versions: tuple[TeachingVersion, ...]
) -> None:
    assert Counter((row.group, row.case.code) for row in rows) == {
        (group, code): PER_KIND for group in ("today", "new") for code in KINDS
    }
    assert sorted(row.version for row in rows if row.version) == sorted(v.id for v in versions)
    assert len({row.case.game for row in rows}) == len(rows)
    # Both groups come from places where a lesson would use new wording.
    assert all(row.case.shown for row in rows)
    for row in rows:
        assert row.text == (row.case.texts[row.version] if row.version else row.case.today)


def test_the_games_were_not_used_to_develop_the_lessons(pool: list[Case]) -> None:
    used = [
        *(_ROOT / "benchmarks/narrator").glob("positions*.json"),
        *(_ROOT / "tests/fixtures/real_games").glob("*recorded.json"),
    ]
    assert len(used) >= 8
    known = {
        game for path in used for game in re.findall(r"lichess\.org/(\w{8})", path.read_text())
    }
    games = {case.game.rsplit("/", 1)[1] for case in pool}
    assert len(games) > 100 and not games & known


def test_the_sample_is_fixed_by_the_positions(
    pool: list[Case], rows: list[Row], versions: tuple[TeachingVersion, ...]
) -> None:
    assert sample(reversed(pool), versions[::-1]) == rows
    reworded = [
        replace(case, today="x", texts={version: "y" for version in case.texts}) for case in pool
    ]
    assert [(r.id, r.version, r.case.position_id) for r in sample(reworded, versions)] == [
        (r.id, r.version, r.case.position_id) for r in rows
    ]


def test_a_second_round_has_enough_other_games(
    pool: list[Case], rows: list[Row], versions: tuple[TeachingVersion, ...]
) -> None:
    first = {row.case.game for row in rows}
    again = sample(pool, versions, first)
    assert Counter((row.group, row.case.code) for row in again) == Counter(
        (row.group, row.case.code) for row in rows
    )
    assert not first & {row.case.game for row in again}


def test_a_round_without_enough_games_says_what_is_missing(
    pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> None:
    forks = {case.game for case in pool if case.code == _FORK}
    with pytest.raises(ComparisonError, match="Knight fork: no unused game"):
        sample(pool, versions, forks)


def test_the_added_games_were_chosen_by_the_rule(pool: list[Case]) -> None:
    recorded = lesson_comparison.recordings()
    gate, more = recorded.values()
    assert digest(list(recorded)[1]) == (
        "df0ad4b64d9e37774ca717f630a007c15c2ad363aa560e74baadf05664b2189a"
    )
    ordinals = more["ordinals"]
    assert ordinals == sorted(set(ordinals)) and ordinals[0] > 640
    games = [game["id"] for game in more["games"]]
    assert len(games) == len(ordinals) == 12
    assert not set(games) & {game["id"] for game in gate["games"]}
    # The rule asks for a knight-fork lesson. The games' other mistakes count too.
    assert set(games) <= {case.game for case in pool if case.code == _FORK}
    with (lesson_comparison.MORE_GAMES / "games.pgn").open(encoding="utf-8") as stream:
        for game in more["games"]:
            read = chess.pgn.read_game(stream)
            assert read is not None and read.headers["Site"] == game["id"]
            board = read.board()
            assert [board.san_and_push(move) for move in read.mainline_moves()] == game["moves"]


def test_games_from_another_engine_are_refused(tmp_path: Path) -> None:
    name = lesson_comparison.RECORDING.name
    more = lesson_comparison.recordings()[lesson_comparison.MORE_GAMES / name]
    more["deep_config"]["nodes"] = 10
    write_recording(tmp_path / name, more)
    with pytest.raises(ComparisonError, match="another engine or other settings"):
        lesson_comparison.recordings(tmp_path)


def test_the_page_does_not_say_which_wording_a_text_is(rows: list[Row]) -> None:
    shown = page(rows, "0" * 64)
    hidden = {row.version for row in rows if row.version} | set(KINDS) | set(KINDS.values())
    hidden |= {row.case.game for row in rows} | {row.case.position_id for row in rows}
    assert not [word for word in hidden if word in shown]
    # Apart from the text and the position, both groups get the same card.
    shapes: dict[str, set[str]] = {"today": set(), "new": set()}
    for row in rows:
        same = replace(row, id="00", text="text", case=replace(rows[0].case, today="", texts={}))
        shapes[row.group].add(page([same], ""))
    assert shapes["today"] == shapes["new"] and len(shapes["new"]) == 1


def test_scores_are_the_players_and_lines_start_at_the_move(pool: list[Case]) -> None:
    for case in pool:
        board = chess.Board(case.fen)
        move = chess.Move.from_uci(case.move)
        assert move in board.legal_moves
        number = f"{board.fullmove_number}{'.' if board.turn else '...'}"
        assert case.best_line.startswith(number)
    mates = [case for case in pool if case.code == "threat_processing.allowed_mate"]
    assert mates and all(case.played_score.startswith("gets mated in ") for case in mates)


def test_a_text_cannot_add_markup(rows: list[Row]) -> None:
    text = '<script>alert("x")</script>'
    assert text not in page([replace(rows[0], text=text)], "")


def test_coverage_counts_every_position(
    pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> None:
    table = [line.strip("| ").split(" | ") for line in coverage(pool, versions)[2:8]]
    assert [cells[0] for cells in table] == list(KINDS.values())
    counts = [[int(cell) for cell in cells[1:]] for cells in table]
    assert all(total == full + short + none for total, full, short, none in counts)
    assert sum(total for total, *_ in counts) == len(pool)
    # A long reply line must not cost a hanging-piece lesson its new wording.
    assert counts[0][0] > 200 and counts[0][3] == 0


def _without_short(versions: list[dict[str, Any]]) -> None:
    versions[2]["tier"] = "full"


def _too_few(versions: list[dict[str, Any]]) -> None:
    versions.pop()


def _same_id(versions: list[dict[str, Any]]) -> None:
    versions[1]["id"] = versions[0]["id"]


def _unknown_blank(versions: list[dict[str, Any]]) -> None:
    versions[0]["sentences"][0]["template"] = "{score}"


@pytest.mark.parametrize("edit", [_without_short, _too_few, _same_id, _unknown_blank])
def test_the_catalogue_has_to_be_complete(
    tmp_path: Path, edit: Callable[[list[dict[str, Any]]], None]
) -> None:
    versions = _versions()
    edit(versions)
    with pytest.raises(ComparisonError):
        _catalogue(tmp_path / "versions.json", versions)


def _answers(
    rows: list[Row], *, today_helpful: int = 5, new_helpful: int = 6
) -> dict[str, dict[str, str]]:
    left = {"today": today_helpful, "new": new_helpful}
    answers = {}
    for row in rows:
        helpful = left[row.group] > 0
        left[row.group] -= 1
        answers[row.id] = {
            "true": "yes",
            "helpful": "yes" if helpful else "no",
            "reason": "" if helpful else "Too general.",
        }
    return answers


def _prepared(
    tmp_path: Path, rows: list[Row], pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> dict[str, Any]:
    prepare(tmp_path / "out", rows, versions, coverage(pool, versions), "commit")
    return read_key(tmp_path / "out/key.json")


def _save(tmp_path: Path, key: dict[str, Any], answers: dict[str, dict[str, str]]) -> Path:
    path = tmp_path / "answers.json"
    path.write_text(
        json.dumps(
            {"protocol": lesson_comparison.REVISION, "sample": key["sample"], "answers": answers}
        ),
        encoding="utf-8",
    )
    return path


def test_the_report_gives_both_groups_and_names_what_to_fix(
    tmp_path: Path, rows: list[Row], pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> None:
    key = _prepared(tmp_path, rows, pool, versions)
    assert [path.name for path in (tmp_path / "out/send").iterdir()] == ["comparison.html"]
    answers = _answers(rows)
    wrong = next(row for row in rows if row.group == "new")
    answers[wrong.id] |= {"true": "no", "reason": "The knight\nis defended."}
    text = "\n".join(report(key, read_answers(_save(tmp_path, key, answers), key)))
    assert "| Today's wording | 18 | 18 | 0 | 0 | 5 | 13 | 0 |" in text
    assert "| New wording | 18 | 17 | 1 | 0 | 6 | 12 | 0 |" in text
    assert "No false or unsure new text: not met." in text
    assert "More helpful new texts than today's: met." in text
    assert "Release gate: not met." in text
    assert f"{wrong.version} r7: true no, helpful yes. The knight is defended." in text
    # The report can be published before the texts are.
    assert not [row.id for row in rows if row.text in text]


@pytest.mark.parametrize(
    ("true", "today_helpful", "new_helpful", "expected"),
    [
        ("yes", 5, 6, (True, True)),
        ("yes", 6, 6, (True, False)),
        ("no", 5, 6, (False, True)),
        ("unsure", 5, 6, (False, True)),
    ],
)
def test_the_release_gate(
    rows: list[Row],
    true: Verdict,
    today_helpful: int,
    new_helpful: int,
    expected: tuple[bool, bool],
) -> None:
    raw = _answers(rows, today_helpful=today_helpful, new_helpful=new_helpful)
    answers = {row_id: Answer.model_validate(answer) for row_id, answer in raw.items()}
    for group, verdict in (("new", true), ("today", "no")):
        row = next(row for row in rows if row.group == group)
        # A false text of today's never blocks the new ones.
        answers[row.id] = answers[row.id].model_copy(update={"true": verdict})
    assert gate(rows, answers) == expected


def _missing(answers: dict[str, dict[str, str]]) -> None:
    answers.popitem()


def _no_reason(answers: dict[str, dict[str, str]]) -> None:
    answers["01"] = {"true": "unsure", "helpful": "yes", "reason": " "}


def _unknown_answer(answers: dict[str, dict[str, str]]) -> None:
    answers["01"]["helpful"] = "maybe"


@pytest.mark.parametrize("edit", [_missing, _no_reason, _unknown_answer])
def test_incomplete_answers_are_refused(
    tmp_path: Path,
    rows: list[Row],
    pool: list[Case],
    versions: tuple[TeachingVersion, ...],
    edit: Callable[[dict[str, dict[str, str]]], None],
) -> None:
    key = _prepared(tmp_path, rows, pool, versions)
    answers = _answers(rows)
    edit(answers)
    with pytest.raises(ComparisonError):
        read_answers(_save(tmp_path, key, answers), key)


def test_a_changed_key_or_another_page_is_refused(
    tmp_path: Path, rows: list[Row], pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> None:
    key = _prepared(tmp_path, rows, pool, versions)
    other = _save(tmp_path, key | {"sample": "0" * 64}, _answers(rows))
    with pytest.raises(ComparisonError, match="another sample"):
        read_answers(other, key)
    key["rows"][0]["group"] = "today" if key["rows"][0]["group"] == "new" else "new"
    path = tmp_path / "out/key.json"
    path.write_text(json.dumps(key), encoding="utf-8")
    with pytest.raises(ComparisonError, match="changed after"):
        read_key(path)


def test_an_earlier_round_keeps_its_key(
    tmp_path: Path, rows: list[Row], pool: list[Case], versions: tuple[TeachingVersion, ...]
) -> None:
    key = _prepared(tmp_path, rows, pool, versions)
    out = tmp_path / "out"
    # The page was moved out to send it, so only the key is left.
    (out / "send").rename(tmp_path / "sent")
    with pytest.raises(FileExistsError):
        prepare(out, rows[::-1], versions, [], "another commit")
    assert read_key(out / "key.json") == key


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["prepare", "{tmp}/none.json", "{tmp}/new"], "none.json"),
        (["prepare", "{tmp}/none.json", "{tmp}"], "already exists"),
        (["score", "{tmp}/none", "{tmp}/answers.json"], "key.json"),
    ],
)
def test_a_wrong_path_gets_a_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arguments: list[str], message: str
) -> None:
    monkeypatch.setattr(lesson_comparison, "source_commit", lambda: "commit")
    monkeypatch.setattr("sys.argv", ["", *(part.format(tmp=tmp_path) for part in arguments)])
    with pytest.raises(SystemExit, match=re.escape(message)):
        lesson_comparison.main()


def test_lesson_texts_stay_out_of_the_repository(tmp_path: Path) -> None:
    assert lesson_comparison._tracked(_ROOT / "docs/comparison")
    assert not lesson_comparison._tracked(_ROOT / ".docs/comparison")
    assert not lesson_comparison._tracked(tmp_path)
