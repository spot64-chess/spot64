"""Blind review of Spot64's diagnoses by two coaches: docs/evaluation/blind-review.md.

    uv run python -m benchmarks.diagnosis.blind_review prepare OUT
    uv run python -m benchmarks.diagnosis.blind_review score OUT ANSWERS.json...

``prepare`` writes one folder of booklets for each coach, and the key. A booklet is a web page
that works offline and never contains Spot64's label. The key holds the labels and the code
they came from, and ``score`` uses it alone: later changes to Spot64 can't change the result.
Neither starts an engine: the positions come from the engine gate's recording.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import math
import random
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import chess
import chess.svg
from pydantic import BaseModel, ConfigDict, ValidationError

from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.evaluation import engine_gate
from spot64.learning.evaluation.lichess_themes import wilson
from spot64.learning.evaluation.real_games import detector_registry, shown_code

REVISION = "blind-review-v1"
ENGINE = "stockfish-18"
COACHES = ("A", "B")
POSITIONS_PER_TYPE = 62
BOOKLET_SIZE = 60
MINIMUM_POSITIONS = 30
THRESHOLD = 0.70
PAGE = Path(__file__).with_name("blind_review.html")
ROOT = Path(__file__).resolve().parents[2]
KEY = "key.json"

# What a coach may choose. The first six are Spot64's types, in words that need no key.
CAUSES: dict[str, tuple[str, str]] = {
    "board_awareness.hanging_piece": (
        "Left a piece hanging",
        "The move put or left a piece where the opponent can take it for nothing or too little.",
    ),
    "threat_processing.missed_direct_threat": (
        "Ignored a threat",
        "The opponent was already threatening something, and the move did not deal with it.",
    ),
    "threat_processing.allowed_mate": (
        "Allowed checkmate",
        "After the move the opponent can force mate in at most three moves.",
    ),
    "threat_processing.missed_capture": (
        "Missed a capture",
        "The player could have won material by taking something, and did not.",
    ),
    "threat_processing.missed_check": (
        "Missed a check",
        "A check would have won material or led to mate, and the player did not give it.",
    ),
    "tactics.fork.knight": (
        "Missed a knight fork",
        "A knight move would have attacked two pieces at once and won something.",
    ),
    "other": ("Something else", "The move is a mistake for another reason. Say which in the note."),
    "no_mistake": ("No clear mistake", "The move is fine, or the difference is too small to name."),
}
TYPES = tuple(code for code in CAUSES if code in TRUSTED_CODES)


class AnswerError(ValueError):
    """An answer file does not match the booklets it claims to answer."""


@dataclass(frozen=True)
class Item:
    """One move to judge. ``label`` is what Spot64 shows for it, or None."""

    id: str
    game: str
    fen: str
    previous: str | None
    move: str
    label: str | None


def _order(*parts: str) -> str:
    """A fixed, arbitrary order that anyone can repeat."""
    return hashlib.sha256("|".join((REVISION, *parts)).encode()).hexdigest()


async def labelled_moves() -> list[Item]:
    """Every move the engine's fast pass picked, with the mistake Spot64 names for it."""
    protocol = engine_gate.load_protocol()
    recording = engine_gate.load()[ENGINE]
    registry = detector_registry()
    items = []
    for game in recording["games"]:
        board = chess.Board()
        moves = [board.push_san(san) for san in game["moves"]]
        fens = engine_gate.positions(game["moves"])
        for candidate in await engine_gate.candidates(
            game["moves"], game["fast"], recording["fast_config"], protocol
        ):
            index = candidate.move_index
            deep = game["deep"][str(index)]
            label = await shown_code(
                registry,
                candidate,
                game["moves"],
                chess.Board(fens[index]),
                reply=EngineAnalysis(config=recording["deep_config"], raw_result=deep["after"]),
                source=EngineAnalysis(config=recording["deep_config"], raw_result=deep["before"]),
            )
            items.append(
                Item(
                    id=_order("shown", game["id"], str(index))[:8],
                    game=game["id"],
                    fen=fens[index],
                    previous=moves[index - 1].uci() if index else None,
                    move=moves[index].uci(),
                    label=label,
                )
            )
    return items


def sample(items: Iterable[Item]) -> list[Item]:
    """Up to 62 moves per shown mistake and 62 with none, grouped by label."""
    # Not by the id itself: a page shows it, and its size would hint at the label.
    ordered = sorted(items, key=lambda item: _order("sample", item.id))
    return [
        item
        for label in (*TYPES, None)
        for item in [item for item in ordered if item.label == label][:POSITIONS_PER_TYPE]
    ]


def booklets(chosen: Sequence[Item]) -> list[list[Item]]:
    """Deal the sample out so that every booklet has the same mix of labels."""
    count = math.ceil(len(chosen) / BOOKLET_SIZE)
    return [list(chosen[start::count]) for start in range(count)]


def _card(number: int, item: Item) -> str:
    board = chess.Board(item.fen)
    move = chess.Move.from_uci(item.move)
    side = "White" if board.turn else "Black"
    picture = chess.svg.board(
        board,
        orientation=board.turn,
        lastmove=chess.Move.from_uci(item.previous) if item.previous else None,
        arrows=[chess.svg.Arrow(move.from_square, move.to_square)],
        size=360,
    )
    options = "".join(
        f'<label><input type="radio" name="{item.id}" value="{code}">'
        f"<span><b>{title}</b> {definition}</span></label>"
        for code, (title, definition) in CAUSES.items()
    )
    also = "".join(
        f'<label><input type="checkbox" value="{code}"><span>{title}</span></label>'
        for code, (title, _) in CAUSES.items()
        if code != "no_mistake"
    )
    return (
        f'<article id="{item.id}"><h2>{number}. {side} played {html.escape(board.san(move))}</h2>'
        f"<div>{picture}<p><small>Before the move: <code>{item.fen}</code></small></p></div>"
        f"<div><fieldset><legend>What is the main mistake?</legend>{options}</fieldset>"
        f"<details><summary>Another one fits too (optional)</summary>{also}</details>"
        f"<p><label>Note (optional)<br><textarea rows=2></textarea></label></p></div></article>"
    )


def digest(chosen: Sequence[Item]) -> str:
    """Names the exact sample, labels included, without giving any of them away."""
    text = json.dumps([asdict(item) for item in chosen], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def page(coach: str, number: int, total: int, items: Sequence[Item], sample_digest: str) -> str:
    """One booklet. The two coaches see its moves in different orders."""
    ordered = sorted(items, key=lambda item: _order(coach, item.id))
    values = {
        "TITLE": f"Booklet {number} of {total}, coach {coach}",
        "BOOKLET": json.dumps(
            {
                "protocol": REVISION,
                "sample": sample_digest,
                "coach": coach,
                "booklet": number,
            }
        ),
        "CARDS": "\n".join(_card(place, item) for place, item in enumerate(ordered, 1)),
    }
    text = PAGE.read_text(encoding="utf-8")
    for name, value in values.items():
        text = text.replace(f"<!--{name}-->", value)
    return text


def source_commit() -> str:
    """The commit the labels come from. Labels from changed code could not be repeated."""

    def git(*arguments: str) -> str:
        return subprocess.run(
            ("git", *arguments), cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.strip()

    if git("status", "--porcelain", "--", "src", "benchmarks"):
        raise SystemExit("Commit or remove the changes in src and benchmarks first.")
    return git("rev-parse", "HEAD")


def prepare(out: Path, chosen: Sequence[Item], commit: str) -> None:
    """Write both coaches' booklets and the key into a new folder."""
    out.mkdir(parents=True)
    key = {
        "protocol": REVISION,
        "commit": commit,
        "recording": engine_gate.digest(engine_gate.DIRECTORY / engine_gate.recording_name(ENGINE)),
        "sample": digest(chosen),
        "items": [asdict(item) for item in chosen],
    }
    (out / KEY).write_text(json.dumps(key, indent=2), encoding="utf-8")
    dealt = booklets(chosen)
    for coach in COACHES:
        folder = out / f"coach-{coach}"
        folder.mkdir()
        for number, items in enumerate(dealt, 1):
            text = page(coach, number, len(dealt), items, digest(chosen))
            (folder / f"booklet-{number}.html").write_text(text, encoding="utf-8")


def read_key(out: Path) -> list[Item]:
    """The sample as it was when the booklets were made."""
    key = json.loads((out / KEY).read_text(encoding="utf-8"))
    chosen = [Item(**item) for item in key["items"]]
    if key["protocol"] != REVISION or key["sample"] != digest(chosen):
        raise AnswerError(f"{out / KEY}: another protocol, or changed after the booklets")
    return chosen


class _Saved(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Answer(_Saved):
    cause: str
    also: list[str]
    note: str


class AnswerFile(_Saved):
    protocol: str
    sample: str
    coach: Literal["A", "B"]
    booklet: int
    answers: dict[str, Answer]


Answers = dict[str, Answer]


def read_answers(paths: Iterable[Path], chosen: Sequence[Item]) -> dict[str, Answers]:
    """Each coach's answers. A file must answer its whole booklet with the causes on offer."""
    dealt = booklets(chosen)
    answers: dict[str, Answers] = {coach: {} for coach in COACHES}
    seen = set()
    for path in paths:
        try:
            saved = AnswerFile.model_validate_json(path.read_bytes())
        except ValidationError as error:
            raise AnswerError(f"{path}: not a complete answer file. {error}") from error
        coach, number = saved.coach, saved.booklet
        if (saved.protocol, saved.sample) != (REVISION, digest(chosen)):
            raise AnswerError(f"{path}: answers booklets that were made from another sample")
        if (coach, number) in seen:
            raise AnswerError(f"{path}: this booklet came twice")
        seen.add((coach, number))
        if number not in range(1, len(dealt) + 1) or set(saved.answers) != {
            item.id for item in dealt[number - 1]
        }:
            raise AnswerError(f"{path}: does not answer exactly the moves of its booklet")
        for item_id, answer in saved.answers.items():
            if answer.cause not in CAUSES or not set(answer.also) <= set(CAUSES):
                raise AnswerError(f"{path}: move {item_id} has an unknown cause")
        answers[coach] |= saved.answers
    return answers


def kappa(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Cohen's kappa: agreement beyond what the coaches' own habits would give."""
    if not pairs:
        return None
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(first[cause] * second[cause] for cause in first) / len(pairs) ** 2
    if chance == 1:
        return None
    return (sum(a == b for a, b in pairs) / len(pairs) - chance) / (1 - chance)


def by_game_interval(
    items: Sequence[Item], measure: Callable[[Sequence[Item]], float | None]
) -> tuple[float, float] | None:
    """A 95% bootstrap interval that redraws whole games: one game can give several moves."""
    games: dict[str, list[Item]] = {}
    for item in items:
        games.setdefault(item.game, []).append(item)
    draw = random.Random(REVISION)
    groups = list(games.values())
    values = sorted(
        value
        for _ in range(2000)
        if (value := measure([i for group in draw.choices(groups, k=len(groups)) for i in group]))
        is not None
    )
    return (values[len(values) // 40], values[-1 - len(values) // 40]) if values else None


def _share(count: int, total: int) -> str:
    bounds = wilson(count, total)
    return "none" if bounds is None else f"{count / total:.0%} ({bounds[0]:.0%} to {bounds[1]:.0%})"


def report(chosen: Sequence[Item], answers: dict[str, Answers]) -> list[str]:
    """The result over the booklets both coaches finished."""
    first, second = (answers[coach] for coach in COACHES)
    items = [item for item in chosen if item.id in first and item.id in second]
    lines = [
        f"{len(items)} of {len(chosen)} moves answered by both coaches.",
        "",
        "| Spot64 says | Moves | Coach A agrees | Coach B agrees | Mean | Main or also | Result |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for code in TYPES:
        group = [item for item in items if item.label == code]
        agree = [sum(a[item.id].cause == code for item in group) for a in (first, second)]
        fits = sum(
            code in (a[item.id].cause, *a[item.id].also) for item in group for a in (first, second)
        )
        looks = 2 * len(group)
        if len(group) < MINIMUM_POSITIONS:
            verdict = f"not decided: fewer than {MINIMUM_POSITIONS} moves"
        else:
            verdict = "meets 70%" if sum(agree) / looks >= THRESHOLD else "below 70%"
        cells = [_share(count, len(group)) for count in agree]
        means = [f"{count / looks:.0%}" if looks else "none" for count in (sum(agree), fits)]
        lines.append(
            f"| {CAUSES[code][0]} | {len(group)} | {' | '.join(cells)} "
            f"| {' | '.join(means)} | {verdict} |"
        )
    controls = [item for item in items if item.label is None]
    lines += ["", f"Moves where Spot64 names no mistake: {len(controls)}."]
    for coach, given in zip(COACHES, (first, second), strict=True):
        named = Counter(given[item.id].cause for item in controls)
        lines.append(
            f"- Coach {coach} chose: "
            + (", ".join(f"{CAUSES[c][0]} {n}" for c, n in named.most_common()) or "nothing")
        )

    def coaches_kappa(group: Sequence[Item]) -> float | None:
        return kappa([(first[item.id].cause, second[item.id].cause) for item in group])

    same = sum(first[item.id].cause == second[item.id].cause for item in items)
    value, bounds = coaches_kappa(items), by_game_interval(items, coaches_kappa)
    lines += ["", f"The coaches chose the same cause for {_share(same, len(items))} of the moves."]
    if value is not None and bounds is not None:
        lines.append(f"Cohen's kappa {value:.2f} ({bounds[0]:.2f} to {bounds[1]:.2f}).")
    lines += ["", "What the coaches chose instead of Spot64's label:"]
    for code in TYPES:
        instead = Counter(
            a[item.id].cause
            for item in items
            if item.label == code
            for a in (first, second)
            if a[item.id].cause != code
        )
        chosen_instead = ", ".join(f"{CAUSES[c][0]} {n}" for c, n in instead.most_common())
        lines.append(f"- {CAUSES[code][0]}: {chosen_instead or 'nothing else'}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "score"))
    parser.add_argument("out", type=Path, help="folder of the booklets; prepare creates it")
    parser.add_argument("answers", nargs="*", type=Path, help="the files the coaches saved")
    arguments = parser.parse_args()
    if arguments.command == "prepare":
        commit = source_commit()
        chosen = sample(asyncio.run(labelled_moves()))
        prepare(arguments.out, chosen, commit)
        counts = Counter(item.label or "none" for item in chosen)
        print(f"{len(chosen)} moves in {len(booklets(chosen))} booklets per coach: {dict(counts)}")
    else:
        chosen = read_key(arguments.out)
        print("\n".join(report(chosen, read_answers(arguments.answers, chosen))))


if __name__ == "__main__":
    main()
