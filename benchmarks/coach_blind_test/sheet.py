"""Prepare the judge's sheet for the blind test of the coach, and score the answers.

    uv run python -m benchmarks.coach_blind_test.sheet prepare FOLDER --archive FILE.pgn.zst \
        --engine PATH/stockfish
    uv run python -m benchmarks.coach_blind_test.sheet score FOLDER ANSWERS.json

`docs/evaluation/coach-blind-test.md` holds the rules. FOLDER gets `sheet.html` for the judge and
`key.json`, which stays with whoever runs the test. Scoring reads only the key and the answers, so
a later change to the coach can't change the sample or the result.
"""

import argparse
import asyncio
import hashlib
import json
import math
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from itertools import islice
from pathlib import Path
from typing import Any, Literal

import chess
import chess.pgn
import chess.svg
from pydantic import BaseModel, ConfigDict, ValidationError

from benchmarks.coach_faults.record import games, mistake, provenance, rule
from benchmarks.stored import refuse_stored
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import Lesson
from spot64.explanations.motifs.search import NODES, lesson_lines
from spot64.explanations.motifs.telling import Sentence, tell
from spot64.providers.engine.config import EngineConfig
from spot64.providers.stockfish.pool import EnginePool

REVISION = "coach-blind-test-4"
SAMPLE = {"positional": 60, "material": 60}
DECIDING = {"positional": 30, "material": 30}  # come first, and only they decide
MINIMUM = sum(DECIDING.values())  # the judge can stop after these; the rest are extra
PASS_POSITIONAL = 21  # of the 30: the right reason, true, and it would help
PASS_UNTRUE = 1  # of the 60, at most: false, or the judge can't tell


class AnswerError(ValueError):
    """The answers don't fit the sheet."""


class Item(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    site: str
    fen: str
    move: str
    group: Literal["positional", "material"]
    lesson: list[dict[str, Any]]  # each sentence with its lines, as the sheet shows them


class Key(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: str
    sample: str
    provenance: dict[str, Any]
    items: list[Item]


def group_of(lesson: Lesson) -> Literal["positional", "material"] | None:
    """The half of the sample that a lesson belongs to; none when the coach finds no mistake."""
    if lesson.kind == "fine":
        return None
    return "positional" if lesson.kind == "positional" else "material"


def gives_a_reason(lesson: Lesson) -> bool:
    """Whether there is a reason to judge. The coach can say that it finds none."""
    return lesson.why is not None


def _shown(root: chess.Board, sentence: Sentence) -> dict[str, Any]:
    def steps(moves: Sequence[chess.Move]) -> list[dict[str, str]]:
        board, out = root.copy(), []
        for move in moves:
            number = f"{board.fullmove_number}{'.' if board.turn else '…'}"
            name = f"{number} {board.san(move)}"
            board.push(move)
            out.append({"san": name, "uci": move.uci(), "fen": board.board_fen()})
        return out

    lines = sentence.choices or ((sentence.moves,) if sentence.moves else ())
    return {"text": sentence.text, "lines": [steps(moves) for moves in lines]}


def item(site: str, fen: str, move: str, lesson: Lesson) -> Item | None:
    group = group_of(lesson)
    if group is None:
        return None
    number = hashlib.sha256(f"{REVISION}:{site}".encode()).hexdigest()[:12]
    told = [_shown(lesson.root, sentence) for sentence in tell(lesson).sentences]
    return Item(id=number, site=site, fen=fen, move=move, group=group, lesson=told)


async def draw(
    pool: EnginePool, source: Iterator[chess.pgn.Game], jobs: int
) -> tuple[list[Item], int]:
    """The first mistakes in file order that fill each half of the sample, one from each game.

    The deciding ones come first.
    Also how many positional mistakes were left out until then because the coach gave no reason.
    """

    async def one(game: chess.pgn.Game) -> tuple[Item | None, bool]:
        found = await mistake(pool, game)
        if found is None:
            return None, False
        board, move = chess.Board(found[0]), chess.Move.from_uci(found[1])
        async with pool.acquire() as engine:
            lines = await lesson_lines(engine, board, move)
        lesson = explain_move(board, move, lines)
        return item(game.headers["Site"], *found, lesson), gives_a_reason(lesson)

    left, chosen, silent = dict(SAMPLE), list[Item](), 0
    while any(left.values()):
        batch = list(islice(source, jobs * 2))
        if not batch:
            raise SystemExit("The archive has too few games")
        for found, reason in await asyncio.gather(*map(one, batch)):
            if found is None or not left[found.group]:
                continue
            if reason:
                left[found.group] -= 1
                chosen.append(found)
            else:
                silent += 1
        print(f"still to find: {left}", flush=True)
    return in_order(chosen), silent


def in_order(drawn: Sequence[Item]) -> list[Item]:
    """The first ones drawn of each half, which decide, and then the extra ones.

    Inside each part the order says nothing about the half.
    """
    left, parts = dict(DECIDING), (list[Item](), list[Item]())
    for found in drawn:
        decides = left[found.group] > 0
        left[found.group] -= decides
        parts[not decides].append(found)
    return [found for part in parts for found in sorted(part, key=lambda found: found.id)]


def digest(items: Sequence[Item]) -> str:
    text = json.dumps([found.model_dump() for found in items], sort_keys=True)
    return hashlib.sha256(f"{REVISION}:{text}".encode()).hexdigest()


def _piece_symbols() -> str:
    """The piece drawings of python-chess, once each, as symbols that a board uses."""
    return "".join(
        f'<symbol id="{"w" if letter.isupper() else "b"}{letter.lower()}" viewBox="0 0 45 45">'
        + re.sub(r' id="[^"]+"', "", drawing, count=1)
        + "</symbol>"
        for letter, drawing in chess.svg.PIECES.items()
    )


def page(items: Sequence[Item]) -> str:
    """The judge's sheet. It names no group, player or game."""
    cards = []
    for found in items:
        board, move = chess.Board(found.fen), chess.Move.from_uci(found.move)
        after = board.copy()
        after.push(move)
        cards.append(
            {
                "id": found.id,
                "white": board.turn,
                "fen": found.fen,
                "after": after.board_fen(),
                "uci": found.move,
                "san": board.san(move),
                "lesson": found.lesson,
            }
        )
    sheet = {"protocol": REVISION, "sample": digest(items), "minimum": MINIMUM, "cards": cards}
    data = json.dumps(sheet, ensure_ascii=False).replace("</", "<\\/")
    template = Path(__file__).with_name("sheet.html").read_text(encoding="utf-8")
    return template.replace("<!--PIECES-->", _piece_symbols()).replace("/*SHEET*/", data)


def write(folder: Path, items: Sequence[Item], header: Mapping[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("key.json", "sheet.html"):
        refuse_stored(folder / name)
        if (folder / name).exists():
            raise SystemExit(f"{folder / name} exists. A sample is drawn once.")
    key = {
        "protocol": REVISION,
        "sample": digest(items),
        "provenance": header,
        "items": [found.model_dump() for found in items],
    }
    (folder / "key.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")
    (folder / "sheet.html").write_text(page(items), encoding="utf-8")


def read_key(folder: Path) -> list[Item]:
    path = folder / "key.json"
    try:
        key = Key.model_validate_json(path.read_bytes())
    except FileNotFoundError as error:
        raise AnswerError(f"{path} is missing. `prepare` writes it.") from error
    except ValidationError as error:
        raise AnswerError(f"{path}: not a complete key. {error}") from error
    items = key.items
    if (key.protocol, key.sample) != (REVISION, digest(items)):
        raise AnswerError("The key was changed after the sheet was made")
    return items


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    own: str  # the judge's own reason, written before the lesson showed
    true: Literal["yes", "no", "can't tell"]
    reason: Literal["yes", "no"]
    helps: Literal["yes", "no"]
    note: str


class Answers(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    protocol: str
    sample: str
    answers: dict[str, Answer]
    # Extra lessons that the judge opened and didn't rate. They come one after the other, so the
    # next one is the only one that can be open.
    unrated: Literal[0, 1]


def read_answers(path: Path, items: Sequence[Item]) -> Answers:
    try:
        saved = Answers.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise AnswerError(f"{path}: not a complete answer file. {error}") from error
    if (saved.protocol, saved.sample) != (REVISION, digest(items)):
        raise AnswerError(f"{path}: answers another sheet")
    order = [found.id for found in items]
    answered = len(saved.answers)
    if answered < MINIMUM or saved.answers.keys() != set(order[:answered]):
        raise AnswerError(
            f"{path}: does not answer the first {MINIMUM} lessons, and then the extra ones in order"
        )
    if answered + saved.unrated > len(items):
        raise AnswerError(f"{path}: has an unrated lesson, but every lesson is answered")
    if any(not answer.own.strip() for answer in saved.answers.values()):
        raise AnswerError(f"{path}: a lesson has no reason of the judge's own")
    return saved


def interval(count: int, total: int) -> tuple[float, float]:
    """The 95% Wilson interval for a share."""
    z, share = 1.96, count / total
    middle = share + z * z / (2 * total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    return (middle - spread) / (1 + z * z / total), (middle + spread) / (1 + z * z / total)


def _share(count: int, total: int) -> str:
    if not total:
        return "none"
    low, high = interval(count, total)
    return f"{count} of {total} ({count / total:.0%}, 95% interval {low:.0%} to {high:.0%})"


def _all_three(answer: Answer) -> bool:
    return (answer.true, answer.reason, answer.helps) == ("yes",) * 3


def _table(items: Sequence[Item], answers: Mapping[str, Answer]) -> list[str]:
    """The share of "yes" for each question, both halves apart."""
    halves = [[answers[i.id] for i in items if i.group == group] for group in SAMPLE]
    tests: dict[str, Callable[[Answer], bool]] = {
        "Everything it says is true": lambda a: a.true == "yes",
        "It gives the reason, or one of the main reasons": lambda a: a.reason == "yes",
        "It would help": lambda a: a.helps == "yes",
        "All three": _all_three,
    }
    rows = ["| | Positional | Mate or material |", "|---|---|---|"]
    for name, test in tests.items():
        cells = [_share(sum(map(test, half)), len(half)) for half in halves]
        rows.append(f"| {name} | {' | '.join(cells)} |")
    false = sum(answers[i.id].true == "no" for i in items)
    undecided = sum(answers[i.id].true == "can't tell" for i in items)
    untrue = f"False: {false} of {len(items)}. The judge can't tell: {undecided}."
    return [*rows, "", untrue]


def report(items: Sequence[Item], saved: Answers) -> list[str]:
    """The result of the deciding lessons, and then the extra ones, which don't change it."""
    answers = saved.answers
    deciding, extra = items[:MINIMUM], [i for i in items[MINIMUM:] if i.id in answers]
    good = sum(_all_three(answers[i.id]) for i in deciding if i.group == "positional")
    untrue = sum(answers[i.id].true != "yes" for i in deciding)
    passed = good >= PASS_POSITIONAL and untrue <= PASS_UNTRUE
    lines = [
        *_table(deciding, answers),
        "",
        f"**{'Passed' if passed else 'Failed'}.** Needed: all three for at least {PASS_POSITIONAL} "
        f"of the {DECIDING['positional']} positional lessons, and at most {PASS_UNTRUE} of all "
        f"{MINIMUM} false or undecided.",
    ]
    if extra or saved.unrated:
        lines += [
            "",
            f"Extra lessons: {len(extra)}. They don't change the result. "
            f"Opened and not rated: {saved.unrated}.",
        ]
    if extra:
        lines += ["", *_table(extra, answers)]
    return lines


async def prepare(folder: Path, archive: Path, engine: str, jobs: int) -> None:
    pool = EnginePool(EngineConfig(binary_path=engine), jobs)
    try:
        async with pool.acquire() as adapter:
            identity = await adapter.analysis_identity()
        chosen = rule(0, None) | {"nodes": [NODES], "deciding": DECIDING} | SAMPLE
        header = provenance(archive, identity, chosen, Path(__file__))
        items, silent = await draw(pool, games(archive), jobs)
        write(folder, items, {**header, "left_out_without_reason": silent})
    finally:
        await pool.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("prepare")
    make.add_argument("folder", type=Path)
    make.add_argument("--archive", type=Path, required=True)
    make.add_argument("--engine", required=True)
    make.add_argument("--jobs", type=int, default=8)
    score = commands.add_parser("score")
    score.add_argument("folder", type=Path)
    score.add_argument("answers", type=Path)
    options = parser.parse_args()
    if options.command == "prepare":
        asyncio.run(prepare(options.folder, options.archive, options.engine, options.jobs))
        return
    try:
        items = read_key(options.folder)
        print("\n".join(report(items, read_answers(options.answers, items))))
    except AnswerError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
