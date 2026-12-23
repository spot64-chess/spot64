"""Blind comparison of today's lesson wording with new wording: docs/evaluation/grounded-wording.md.

    uv run python -m benchmarks.narrator.lesson_comparison prepare CATALOGUE.json OUT
    uv run python -m benchmarks.narrator.lesson_comparison score OUT ANSWERS.json

``CATALOGUE.json`` is a list of ``TeachingVersion`` objects. It and ``OUT`` hold lesson
texts, so they stay out of the repository. ``prepare`` writes one offline page for the
judge, which never says which wording a text is, and the key, which does. ``score`` uses
the key and the answers alone. Neither starts an engine: the positions and scores come from
the engine gate's recording.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import html
import json
import subprocess
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import chess
import chess.svg
from chess_lesson_spec import Diagnosis
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from benchmarks.diagnosis.blind_review import source_commit
from benchmarks.narrator.build_positions import REPO_ROOT, _detectors, diagnose_candidate
from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.lesson_teaching import (
    LessonTeachingOptions,
    TeachingVersion,
    lesson_teaching_options,
)
from spot64.explanations.templates.provider import TemplateExplanationProvider
from spot64.learning.evaluation import engine_gate
from spot64.learning.evidence.models import Evidence
from spot64.learning.exercises.sound_moves import sound_moves

REVISION = "lesson-comparison-v1"
ENGINE = "stockfish-18"
RECORDING = engine_gate.DIRECTORY / engine_gate.recording_name(ENGINE)
# Recorded by scripts/record_lesson_games.py with the gate's engine and settings.
MORE_GAMES = Path(__file__).with_name("lesson_games")
PER_KIND = 3
SHOWN_PLIES = 6
PAGE = Path(__file__).with_name("lesson_comparison.html")
KEY = "key.json"
KINDS = {
    "board_awareness.hanging_piece": "Hanging piece",
    "threat_processing.missed_check": "Missed check",
    "threat_processing.missed_capture": "Missed capture",
    "threat_processing.missed_direct_threat": "Missed threat",
    "tactics.fork.knight": "Knight fork",
    "threat_processing.allowed_mate": "Allowed mate",
}
Group = Literal["today", "new"]
GROUPS: dict[Group, str] = {"today": "Today's wording", "new": "New wording"}


class ComparisonError(ValueError):
    """The catalogue, the sample or the answers break the comparison's rules."""


def _order(*parts: str) -> str:
    """A fixed, arbitrary order that anyone can repeat. It never depends on a text."""
    return hashlib.sha256("|".join((REVISION, *parts)).encode()).hexdigest()


def read_catalogue(path: Path) -> tuple[TeachingVersion, ...]:
    try:
        versions = TypeAdapter(tuple[TeachingVersion, ...]).validate_json(path.read_bytes())
    except ValidationError as error:
        raise ComparisonError(f"{path}: not a catalogue. {error}") from error
    if len({version.id for version in versions}) != len(versions):
        raise ComparisonError("Two versions have the same ID")
    for code, kind in KINDS.items():
        tiers = [version.tier for version in versions if version.diagnosis == code]
        if len(tiers) != PER_KIND or "short" not in tiers:
            raise ComparisonError(f"{kind}: needs {PER_KIND} versions, at least one of them short")
    return versions


@dataclass(frozen=True)
class Case:
    """One mistake from a held-out game, with both wordings and the same engine evidence."""

    position_id: str
    game: str
    code: str
    fen: str
    previous: str | None
    move: str
    today: str
    # Every version whose facts are all there, by ID, and the one a lesson would show.
    texts: dict[str, str]
    shown: str | None
    played_score: str
    played_line: str
    best_score: str
    best_line: str


def _score(line: dict[str, Any], sign: int) -> str:
    """A recorded score from the player's side; ``sign`` is -1 when the opponent is to move."""
    if (mate := line.get("score_mate")) is not None:
        return f"mate in {mate * sign}" if mate * sign > 0 else f"gets mated in {-mate * sign}"
    return f"{line['score_cp'] * sign / 100:+.2f}"


def recordings(directory: Path = MORE_GAMES) -> dict[Path, dict[str, Any]]:
    """The gate's games and the ones added for their knight forks, by file."""
    gate = engine_gate.load()[ENGINE]
    path = directory / RECORDING.name
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        more: dict[str, Any] = json.load(stream)
    if any(more[part] != gate[part] for part in ("identity", "fast_config", "deep_config")):
        raise ComparisonError(f"{path}: recorded with another engine or other settings")
    return {RECORDING: gate, path: more}


async def cases(
    versions: Sequence[TeachingVersion], recorded: Mapping[Path, dict[str, Any]] | None = None
) -> list[Case]:
    """Every lesson-worthy mistake in the held-out games, whether or not a version fits it."""
    found = []
    for path, recording in (recordings() if recorded is None else recorded).items():
        found += await _cases(versions, path, recording)
    return found


async def _cases(
    versions: Sequence[TeachingVersion], path: Path, recording: dict[str, Any]
) -> list[Case]:
    protocol = engine_gate.load_protocol()
    detectors, provider = _detectors(), TemplateExplanationProvider()
    found = []
    for game in recording["games"]:
        fens = engine_gate.positions(game["moves"])
        for candidate in await engine_gate.candidates(
            game["moves"], game["fast"], recording["fast_config"], protocol
        ):
            index = candidate.move_index
            before, after = (
                EngineAnalysis(config=recording["deep_config"], raw_result=lines)
                for lines in (game["deep"][str(index)][side] for side in ("before", "after"))
            )
            record = await diagnose_candidate(
                corpus_path=path,
                game=game,
                fens=fens,
                candidate=candidate,
                focused_analysis=after,
                mate_source_analysis=before,
                detectors=detectors,
            )
            if record is None:
                continue
            board = chess.Board()
            for san in game["moves"][:index]:
                board.push_san(san)
            move = board.parse_san(game["moves"][index])
            code = record["diagnosis"]["primary"]
            accepted = sound_moves(
                board, before, avoid_mate=code == "threat_processing.allowed_mate"
            )
            if move in accepted:
                # The deeper search does not call it a mistake, so there would be no lesson.
                continue
            diagnosis = Diagnosis(**(record["diagnosis"] | {"secondary": []}))
            evidence = [Evidence(**item) for item in record["evidence"]]
            today = await provider.explain(diagnosis, evidence, accepted_moves=accepted)
            texts, shown = _new_texts(
                [version for version in versions if version.diagnosis == code],
                diagnosis,
                evidence,
                board,
                record["position_id"],
            )
            reached = board.copy(stack=False)
            reached.push(move)
            best, reply = before.raw_result[0], after.raw_result[0]
            found.append(
                Case(
                    position_id=record["position_id"],
                    game=game["id"],
                    code=code,
                    fen=board.fen(),
                    previous=board.peek().uci() if board.move_stack else None,
                    move=move.uci(),
                    today=today.text,
                    texts=texts,
                    shown=shown,
                    played_score=_score(reply, -1),
                    played_line=_line(reached, reply.get("pv", [])),
                    best_score=_score(best, 1),
                    best_line=_line(board, best["pv"]),
                )
            )
    return found


def _new_texts(
    versions: Sequence[TeachingVersion],
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    board: chess.Board,
    lesson_key: str,
) -> tuple[dict[str, str], str | None]:
    """The text of every version that has its facts here, and the version a lesson would show."""

    def options(offered: Sequence[TeachingVersion]) -> LessonTeachingOptions | None:
        return lesson_teaching_options(
            diagnosis, evidence, board.fen(), offered, lesson_key=lesson_key, game=board
        )

    offered = options(versions)
    if offered is None or offered.chosen is None:
        return {}, None
    usable = {version.id: version for version in offered.versions}
    # A full version hides the short ones that would fit too.
    for version in versions:
        if version.tier == "short" and version.id not in usable:
            alone = options((version,))
            if alone is not None:
                usable |= {fitting.id: fitting for fitting in alone.versions}
    texts = {version_id: fitting.frames.explanation.text for version_id, fitting in usable.items()}
    return texts, offered.chosen.id


def _line(board: chess.Board, moves: Sequence[str]) -> str:
    return board.variation_san([chess.Move.from_uci(uci) for uci in moves[:SHOWN_PLIES]])


@dataclass(frozen=True)
class Row:
    """One text for the judge. The page shows neither ``group`` nor ``version``."""

    id: str
    group: Group
    # The new version's ID and revision, and whether a lesson here would really show it.
    version: str | None
    revision: int | None
    shown: bool
    text: str
    case: Case


def sample(
    pool: Iterable[Case], versions: Sequence[TeachingVersion], used_games: Iterable[str] = ()
) -> list[Row]:
    """Each new version once and as many of today's texts, each from a different game.

    Both groups come from positions where a new version would be shown, so that the
    wording differs and not the kind of position. The order is fixed by the positions alone.
    """
    used = set(used_games)
    ready = sorted(
        (case for case in pool if case.shown is not None and case.game not in used),
        key=lambda case: _order("sample", case.position_id),
    )
    games = {code: {case.game for case in ready if case.code == code} for code in KINDS}
    picked: list[tuple[Case, TeachingVersion | None]] = []
    missing = []

    def take(options: Iterable[Case], version: TeachingVersion | None, what: str) -> None:
        for case in options:
            if case.game not in used:
                used.add(case.game)
                picked.append((case, version))
                return
        missing.append(what)

    # The kinds and versions with the fewest places choose first.
    for code in sorted(KINDS, key=lambda code: (len(games[code]), code)):
        own = [case for case in ready if case.code == code]
        fits = {
            version.id: [case for case in own if version.id in case.texts]
            for version in versions
            if version.diagnosis == code
        }
        for version in sorted(
            (version for version in versions if version.id in fits),
            key=lambda version: (len(fits[version.id]), version.id),
        ):
            # Where a lesson would really show it, if there is such a place.
            options = sorted(fits[version.id], key=lambda case: case.shown != version.id)
            take(options, version, f"{KINDS[code]}: no unused game for {version.id}")
        for _ in range(PER_KIND):
            take(own, None, f"{KINDS[code]}: no unused game for today's wording")
    if missing:
        raise ComparisonError("The sample is incomplete.\n" + "\n".join(missing))
    picked.sort(key=lambda item: _order("page", item[0].position_id))
    return [
        Row(
            id=f"{number:02d}",
            group="today" if version is None else "new",
            version=None if version is None else version.id,
            revision=None if version is None else version.revision,
            shown=version is None or case.shown == version.id,
            text=case.today if version is None else case.texts[version.id],
            case=case,
        )
        for number, (case, version) in enumerate(picked, 1)
    ]


def coverage(pool: Sequence[Case], versions: Sequence[TeachingVersion]) -> list[str]:
    """How often a lesson could use the new wording, over every position and not the sample."""
    tiers = {version.id: version.tier for version in versions}
    lines = [
        "| Mistake | Positions | Full version | Short version | No version |",
        "|---|---:|---:|---:|---:|",
    ]
    for code, kind in KINDS.items():
        own = [case for case in pool if case.code == code]
        count = Counter(tiers[case.shown] if case.shown else None for case in own)
        lines.append(
            f"| {kind} | {len(own)} | {count['full']} | {count['short']} | {count[None]} |"
        )
    lines += ["", "| Version | Has its facts | Would be shown |", "|---|---:|---:|"]
    for version in versions:
        fits = sum(version.id in case.texts for case in pool)
        shown = sum(case.shown == version.id for case in pool)
        lines.append(f"| {version.id} r{version.revision} | {fits} | {shown} |")
    return lines


def _analysis_link(board: chess.Board, side: chess.Color, label: str) -> str:
    fen = board.fen().replace(" ", "_")
    colour = "white" if side else "black"
    return (
        f'<a href="https://lichess.org/analysis/standard/{fen}?color={colour}" '
        f'target="_blank" rel="noopener noreferrer">{label}</a>'
    )


def _question(row: Row, name: str, text: str) -> str:
    options = "".join(
        f'<label><input type="radio" name="{row.id}-{name}" value="{value}"> {value}</label>'
        for value in ("yes", "no", "unsure")
    )
    return f"<fieldset><legend>{text}</legend>{options}</fieldset>"


def _card(row: Row) -> str:
    case = row.case
    board = chess.Board(case.fen)
    move = chess.Move.from_uci(case.move)
    picture = chess.svg.board(
        board,
        orientation=board.turn,
        lastmove=chess.Move.from_uci(case.previous) if case.previous else None,
        arrows=[chess.svg.Arrow(move.from_square, move.to_square)],
        size=360,
    )
    reached = board.copy(stack=False)
    reached.push(move)
    side = "White" if board.turn else "Black"
    return (
        f'<article id="{row.id}"><h2>{row.id}. {side} played {html.escape(board.san(move))}</h2>'
        f"<div>{picture}<p>{_analysis_link(board, board.turn, 'Board before the move')} · "
        f"{_analysis_link(reached, board.turn, 'Board after the move')}</p></div>"
        f"<div><blockquote>{html.escape(row.text)}</blockquote>"
        f"<p>After the move: <b>{case.played_score}</b> {html.escape(case.played_line)}<br>"
        f"Engine's choice: <b>{case.best_score}</b> {html.escape(case.best_line)}</p>"
        + _question(row, "true", "Is everything it says about this position true?")
        + _question(row, "helpful", "Would it help this player next time?")
        + "<p><label>Reason, for any “no” or “unsure”<br><textarea rows=2></textarea></label></p>"
        "</div></article>"
    )


def page(rows: Sequence[Row], sample_digest: str) -> str:
    values = {
        "SAMPLE": json.dumps({"protocol": REVISION, "sample": sample_digest}),
        "CARDS": "\n".join(_card(row) for row in rows),
    }
    text = PAGE.read_text(encoding="utf-8")
    for name, value in values.items():
        text = text.replace(f"<!--{name}-->", value)
    return text


def _digest(key: dict[str, Any]) -> str:
    """Names the exact sample and grouping. The page shows it, so a file can't be mixed up."""
    text = json.dumps({k: v for k, v in key.items() if k != "sample"}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def _tracked(path: Path) -> bool:
    """Whether git would offer to commit files at ``path`` in this repository."""
    if not path.resolve().is_relative_to(REPO_ROOT.resolve()):
        return False
    ignored = subprocess.run(
        ("git", "check-ignore", "--quiet", str(path.resolve())), cwd=REPO_ROOT, check=False
    )
    return ignored.returncode != 0


def prepare(
    out: Path,
    rows: Sequence[Row],
    versions: Sequence[TeachingVersion],
    table: Sequence[str],
    commit: str,
) -> None:
    """Write the judge's page and the key into a new folder."""
    key: dict[str, Any] = {
        "protocol": REVISION,
        "commit": commit,
        "recordings": {
            path.relative_to(REPO_ROOT).as_posix(): engine_gate.digest(path)
            for path in (RECORDING, MORE_GAMES / RECORDING.name)
        },
        "catalogue": [version.model_dump(mode="json") for version in versions],
        "coverage": list(table),
        "rows": [asdict(row) for row in rows],
    }
    key["sample"] = _digest(key)
    # Never into an existing folder: an overwritten key makes that round's answers useless.
    out.mkdir(parents=True)
    (out / "send").mkdir()
    (out / "send" / "comparison.html").write_text(page(rows, key["sample"]), encoding="utf-8")
    (out / KEY).write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")


def read_key(path: Path) -> dict[str, Any]:
    key: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if key.get("protocol") != REVISION or key.get("sample") != _digest(key):
        raise ComparisonError(f"{path}: another protocol, or changed after the page was made")
    return key


def _rows(key: dict[str, Any]) -> list[Row]:
    return [Row(**(row | {"case": Case(**row["case"])})) for row in key["rows"]]


class _Saved(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Verdict = Literal["yes", "no", "unsure"]


class Answer(_Saved):
    true: Verdict
    helpful: Verdict
    reason: str


class AnswerFile(_Saved):
    protocol: str
    sample: str
    answers: dict[str, Answer]


def read_answers(path: Path, key: dict[str, Any]) -> dict[str, Answer]:
    """The judge's answers. Every text needs both, and a reason for a no or an unsure."""
    try:
        saved = AnswerFile.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise ComparisonError(f"{path}: not a complete answer file. {error}") from error
    if (saved.protocol, saved.sample) != (REVISION, key["sample"]):
        raise ComparisonError(f"{path}: answers a page that was made from another sample")
    if set(saved.answers) != {row["id"] for row in key["rows"]}:
        raise ComparisonError(f"{path}: does not answer exactly the texts of the page")
    for row_id, answer in saved.answers.items():
        if {answer.true, answer.helpful} != {"yes"} and not answer.reason.strip():
            raise ComparisonError(f"{path}: text {row_id} needs a reason")
    return saved.answers


def gate(rows: Sequence[Row], answers: dict[str, Answer]) -> tuple[bool, bool]:
    """No false or unsettled new claim, and more helpful new texts than today's."""
    new = [answers[row.id] for row in rows if row.group == "new"]
    today = [answers[row.id] for row in rows if row.group == "today"]
    return (
        all(answer.true == "yes" for answer in new),
        sum(answer.helpful == "yes" for answer in new)
        > sum(answer.helpful == "yes" for answer in today),
    )


def report(key: dict[str, Any], answers: dict[str, Answer]) -> list[str]:
    """The published counts, then the texts to look at again, by ID and without their words."""
    rows = _rows(key)
    lines = [
        "| Wording | Texts | True | Not true | Unsure | Helpful | Not helpful | Unsure |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for group, name in GROUPS.items():
        own = [answers[row.id] for row in rows if row.group == group]
        true, helpful = (Counter(getattr(a, field) for a in own) for field in ("true", "helpful"))
        cells = [counts[value] for counts in (true, helpful) for value in ("yes", "no", "unsure")]
        lines.append(f"| {name} | {len(own)} | {' | '.join(map(str, cells))} |")
    lines += [
        "",
        "| Mistake | Today: true | New: true | Today: helpful | New: helpful |",
        "|---|---:|---:|---:|---:|",
    ]
    for code, kind in KINDS.items():
        shares = []
        for field in ("true", "helpful"):
            for group in GROUPS:
                own = [answers[r.id] for r in rows if r.group == group and r.case.code == code]
                shares.append(f"{sum(getattr(a, field) == 'yes' for a in own)}/{len(own)}")
        lines.append(f"| {kind} | {' | '.join(shares)} |")
    settled, more_helpful = gate(rows, answers)
    lines += [
        "",
        f"- No false or unsure new text: {'met' if settled else 'not met'}.",
        f"- More helpful new texts than today's: {'met' if more_helpful else 'not met'}.",
        f"- Release gate: {'met' if settled and more_helpful else 'not met'}.",
    ]
    lines += ["", "Where a lesson could use the new wording, over every position:", ""]
    lines += key["coverage"]
    forced = [f"{row.version} r{row.revision}" for row in rows if not row.shown]
    if forced:
        lines += [
            "",
            "Judged where a lesson would show another version: " + ", ".join(forced) + ".",
        ]
    flagged = [row for row in rows if {answers[row.id].true, answers[row.id].helpful} != {"yes"}]
    if flagged:
        lines += ["", "Marked no or unsure:"]
    for row in flagged:
        answer = answers[row.id]
        wording = f"{row.version} r{row.revision}" if row.version else "today's wording"
        lines.append(
            f"- {row.id}, {KINDS[row.case.code]}, {wording}: true {answer.true}, "
            f"helpful {answer.helpful}. {' '.join(answer.reason.split())}"
        )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("prepare")
    make.add_argument("catalogue", type=Path, help="the approved versions, as JSON")
    make.add_argument("out", type=Path, help="a new folder for the page and the key")
    make.add_argument(
        "--exclude", type=Path, action="append", default=[], help="key.json of an earlier round"
    )
    mark = commands.add_parser("score")
    mark.add_argument("out", type=Path, help="the folder that prepare wrote")
    mark.add_argument("answers", type=Path, help="the file the judge saved")
    arguments = parser.parse_args()
    try:
        if arguments.command == "score":
            key = read_key(arguments.out / KEY)
            print("\n".join(report(key, read_answers(arguments.answers, key))))
            return
        if _tracked(arguments.out):
            raise ComparisonError(f"{arguments.out}: lesson texts must stay out of the repository")
        if arguments.out.exists():
            raise ComparisonError(f"{arguments.out}: already exists. Give a new folder.")
        commit = source_commit()
        versions = read_catalogue(arguments.catalogue)
        used = {row.case.game for path in arguments.exclude for row in _rows(read_key(path))}
        pool = asyncio.run(cases(versions))
        table = coverage(pool, versions)
        print("\n".join(table))
        rows = sample(pool, versions, used)
        prepare(arguments.out, rows, versions, table, commit)
        print(
            f"\n{len(rows)} texts. Send only {arguments.out / 'send'}; the key names the wording."
        )
    except (ComparisonError, OSError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
