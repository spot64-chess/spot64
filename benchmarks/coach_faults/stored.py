"""The recorded form of a mistake and its engine lines."""

import json
from pathlib import Path
from typing import Any

import chess

from benchmarks.stored import refuse_stored
from spot64.explanations.motifs.lines import Line, Lines
from spot64.explanations.motifs.search import LINE_LENGTH

# What the app searches, and the longer search that a lesson is compared with.
DEPTHS = (300_000, 1_000_000)


def _record(line: Line | None, length: int | None = None) -> dict[str, Any] | None:
    if line is None:
        return None
    score = {"cp": line.cp} if line.mate is None else {"mate": line.mate}
    return {**score, "line": " ".join(move.uci() for move in line.moves[:length])}


def _line(record: dict[str, Any] | None) -> Line | None:
    if record is None:
        return None
    moves = tuple(chess.Move.from_uci(uci) for uci in record["line"].split())
    return Line(moves, cp=record.get("cp"), mate=record.get("mate"))


def line_record(lines: Lines) -> dict[str, Any]:
    return {
        "best": _record(lines.best),
        "reply": _record(lines.reply),
        "threat_best": _record(lines.threat_best),
        "threat_played": _record(lines.threat_played),
        "answer_best": _record(lines.answer_best),
        "answer_played": _record(lines.answer_played),
        "before": _record(lines.before),
        "choices": [_record(line, LINE_LENGTH) for line in lines.choices],
        "offers": [_record(line, LINE_LENGTH) for line in lines.offers],
        "defences": [" ".join(move.uci() for move in line) for line in lines.defences],
        "escapes": [" ".join(move.uci() for move in line) for line in lines.escapes],
    }


def lines_from(record: dict[str, Any]) -> Lines:
    best, reply = _line(record["best"]), _line(record["reply"])
    assert best is not None and reply is not None
    return Lines(
        best,
        reply,
        _line(record["threat_best"]),
        _line(record["threat_played"]),
        _line(record["answer_best"]),
        _line(record["answer_played"]),
        _line(record["before"]),
        tuple(line for choice in record["choices"] if (line := _line(choice))),
        tuple(line for offer in record["offers"] if (line := _line(offer))),
        *(
            tuple(tuple(chess.Move.from_uci(uci) for uci in line.split()) for line in record[key])
            for key in ("defences", "escapes")
        ),
    )


def read(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["mistakes"]
    return entries


def write(path: Path, provenance: dict[str, Any], entries: list[dict[str, Any]]) -> None:
    """One mistake per line, so a change to the set is easy to see."""
    refuse_stored(path)
    lines = ",\n".join(json.dumps(entry, separators=(",", ":")) for entry in entries)
    head = json.dumps(provenance, indent=1)
    path.write_text(f'{{"provenance": {head},\n"mistakes": [\n{lines}\n]}}\n', encoding="utf-8")
