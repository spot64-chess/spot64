"""The rules every engine search result must follow (docs/engine-evidence.md).

Each check is a property of the result: whether its moves are legal, its
scores well formed and consistent with the board. None depends on which move
an engine picks or how deep it searches, so any engine that follows the rules
passes, whatever its strength. A field the engine did not send is "not
reported" (``unreported``), never a finding.

Rules E4 (score perspective in a decisive position) and E10 (lines reach the
explanation layer with a replayable citation) need knowledge of the position or
of layers above this one; the conformance suite in ``tests/conformance`` checks
them.

The stored lines are what python-chess kept, not what the engine sent. A PV
python-chess cannot read is dropped from its ``info`` update, so the line
keeps an earlier PV beside the new score, or has none. Only python-chess's own
log shows that; ``unreadable_pvs`` collects it while a search runs.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import chess

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.variants import UnsupportedVariantError, board_class, board_variant

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# python-chess logs this, at ERROR, when it drops a PV from an ``info`` update.
UNREADABLE_PV = "Exception parsing pv"
SCORE_KEYS = ("score_cp", "score_mate")
COUNT_KEYS = ("depth", "seldepth", "nodes")
# Fields a line may leave out. Their absence is disclosed, never a violation.
OPTIONAL_FIELDS = ("score", "wdl", "depth", "seldepth", "nodes")


@dataclass(frozen=True)
class Finding:
    """One broken rule. ``line`` is the zero-based line index, ``None`` for the result."""

    rule: str
    line: int | None
    detail: str

    def __str__(self) -> str:
        where = "result" if self.line is None else f"line {self.line + 1}"
        return f"{self.rule} ({where}): {self.detail}"


def _is_int(value: object) -> bool:
    return type(value) is int


def check_analysis(
    analysis: EngineAnalysis, *, searched: chess.Board | None = None
) -> list[Finding]:
    """Every rule that needs only the fresh search result (E1–E3, E5–E9).

    ``searched`` is the position the caller asked for, when it knows it; the
    result must be tied to it. Without it, only the result's own root is known.
    """
    findings = []
    name = analysis.config.get("engine_name")
    if not isinstance(name, str) or not name:
        findings.append(Finding("E1", None, "the config records no engine_name"))
    version = analysis.config.get("engine_version")
    if not isinstance(version, str) or not DIGEST.fullmatch(version):
        findings.append(
            Finding("E1", None, f"engine_version is not an executable digest: {version!r}")
        )
    root = analysis.search_root
    if root is None:
        findings.append(Finding("E1", None, "the result is not tied to the position it searched"))
        return findings
    if searched is not None:
        try:
            asked = searched.fen(), board_variant(searched)
        except UnsupportedVariantError as error:
            findings.append(
                Finding("E1", None, f"the searched position cannot be checked: {error}")
            )
            return findings
        if root != asked:
            detail = f"{searched.fen()} was searched, but the result is tied to {root[0]}"
            findings.append(Finding("E1", None, detail))
            return findings
    fen, variant = root
    multipv = analysis.config.get("multipv", 1)
    if not _is_int(multipv) or multipv < 1:
        findings.append(Finding("E1", None, f"the config records an invalid multipv {multipv!r}"))
        multipv = 1
    return findings + check_lines(board_class(variant)(fen), analysis.raw_result, multipv=multipv)


def check_lines(
    root: chess.Board, lines: Sequence[Mapping[str, Any]], *, multipv: int
) -> list[Finding]:
    """The rules for stored lines searched from ``root`` with ``multipv`` requested."""
    findings: list[Finding] = []
    legal = root.legal_moves.count()
    if legal and not lines:
        findings.append(Finding("E2", None, "no line was returned"))
    if len(lines) > multipv:
        findings.append(
            Finding("E6", None, f"{len(lines)} lines were returned for {multipv} requested")
        )
    first_moves: dict[str, int] = {}
    moved = 0
    for index, line in enumerate(lines):
        if not isinstance(line, Mapping):
            findings.append(Finding("E2", index, "the line is not an object"))
            continue
        moves, line_findings = _check_line(root, line, index, legal=legal)
        findings += line_findings
        if moves:
            moved += 1
            first = moves[0].uci()
            if first in first_moves:
                findings.append(
                    Finding("E6", index, f"starts with {first}, as line {first_moves[first] + 1}")
                )
            else:
                first_moves[first] = index
    if moved > legal:
        findings.append(
            Finding("E6", None, f"{moved} lines have moves, but the position has {legal} legal")
        )
    return findings


def _check_line(
    root: chess.Board, line: Mapping[str, Any], index: int, *, legal: int
) -> tuple[list[chess.Move], list[Finding]]:
    """The line's legal moves (empty unless its whole PV is legal) and its findings."""
    findings = [
        Finding("E9", index, f"{key} is stored as null; a field not sent is left out")
        for key, value in line.items()
        if value is None
    ]
    moves, pv_findings = _replay(root, line, index, legal=legal)
    findings += pv_findings

    scores = [key for key in SCORE_KEYS if line.get(key) is not None]
    if len(scores) > 1:
        findings.append(Finding("E3", index, "the line has both a centipawn and a mate score"))
    for key in scores:
        if not _is_int(line[key]):
            findings.append(Finding("E3", index, f"{key} is not an integer: {line[key]!r}"))
    if len(scores) == 1 and _is_int(line[scores[0]]):
        findings += _check_score(root, line, index, moves)

    if line.get("multipv") is not None and line["multipv"] != index + 1:
        findings.append(
            Finding("E6", index, f"multipv is {line['multipv']!r}, its rank is {index + 1}")
        )
    if line.get("wdl") is not None:
        wdl = line["wdl"]
        if not (
            isinstance(wdl, list | tuple)
            and len(wdl) == 3
            and all(_is_int(value) and value >= 0 for value in wdl)
        ):
            findings.append(
                Finding("E7", index, f"wdl is not three non-negative integers: {wdl!r}")
            )
    for key in COUNT_KEYS:
        value = line.get(key)
        if value is not None and not (_is_int(value) and value >= 0):
            findings.append(Finding("E8", index, f"{key} is not a non-negative integer: {value!r}"))
    return moves, findings


def _replay(
    root: chess.Board, line: Mapping[str, Any], index: int, *, legal: int
) -> tuple[list[chess.Move], list[Finding]]:
    pv = line.get("pv")
    if not legal:
        if pv:
            return [], [Finding("E2", index, "the PV has moves from a finished position")]
        return [], []
    if pv is None:
        # python-chess leaves out a PV with an unreadable or illegal move.
        return [], [Finding("E2", index, "the line has no PV")]
    if not isinstance(pv, list) or not pv:
        return [], [Finding("E2", index, f"the PV is not a list of moves: {pv!r}")]
    board = root.copy(stack=False)
    moves: list[chess.Move] = []
    for ply, uci in enumerate(pv, start=1):
        if not isinstance(uci, str):
            return [], [Finding("E2", index, f"move {ply} is not a UCI string: {uci!r}")]
        try:
            move = board.parse_uci(uci)
        except ValueError:
            return [], [Finding("E2", index, f"move {ply} ({uci}) is not legal")]
        if not move:
            return [], [Finding("E2", index, f"move {ply} is a null move")]
        moves.append(move)
        board.push(move)
    return moves, []


def _check_score(
    root: chess.Board, line: Mapping[str, Any], index: int, moves: list[chess.Move]
) -> list[Finding]:
    """E5: a reported score agrees with a finished root and with a PV that ends in mate.

    A root with no legal move is finished: checkmate, stalemate or a variant's
    own end (a king on the hill, a king on the eighth rank, no pieces left).
    python-chess's ``outcome`` gives its result, which the score must agree with.
    """
    mate = line.get("score_mate")
    cp = line.get("score_cp")
    if not root.legal_moves.count():
        outcome = root.outcome()
        if outcome is None:
            return []
        ending = outcome.termination.name.lower().replace("_", " ")
        if outcome.winner is None:
            if mate is not None or cp != 0:
                return [Finding("E5", index, f"the game is drawn ({ending}), but it scores not 0")]
        elif outcome.winner == root.turn:
            # ``mate 0`` carries no sign: UCI has no "-0", and Fairy-Stockfish
            # sends it for a finished game the side to move has won too.
            if (mate is not None and mate < 0) or (cp is not None and cp <= 0):
                detail = f"the side to move has won ({ending}), but its score says otherwise"
                return [Finding("E5", index, detail)]
        elif (mate is not None and mate > 0) or (cp is not None and cp >= 0):
            detail = f"the side to move has lost ({ending}), but its score says otherwise"
            return [Finding("E5", index, detail)]
        return []
    if mate == 0:
        return [Finding("E5", index, "mate 0 says the game is over, but it is not")]
    if mate is None or not moves:
        return []
    board = root.copy(stack=False)
    for move in moves:
        board.push(move)
    if not board.is_checkmate():
        return []
    plies = len(moves)
    expected = (plies + 1) // 2 if plies % 2 else -(plies // 2)
    if mate != expected:
        return [
            Finding("E5", index, f"the PV mates in {plies} plies, so mate {expected}, not {mate}")
        ]
    return []


# Held while a capture is open, in any thread or event loop of the process.
_capture = threading.Lock()


@contextmanager
def unreadable_pvs() -> Iterator[list[str]]:
    """python-chess's reports of a PV it dropped while the block runs (E2).

    Each entry is the logged message, which names the ``info`` line and the
    root FEN. A report names no engine process, so the capture counts every
    search the process makes while it is open: the caller makes only the
    searches it checks, one at a time. A second capture while one is open, in
    any thread, raises ``RuntimeError``.
    """
    if not _capture.acquire(blocking=False):
        raise RuntimeError(
            "PV report captures do not overlap: python-chess's reports name no search"
        )
    reports: list[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            message = record.getMessage()
            if message.startswith(UNREADABLE_PV):
                reports.append(message)

    logger = logging.getLogger("chess.engine")
    handler = Collect(logging.ERROR)
    try:
        logger.addHandler(handler)
        yield reports
    finally:
        logger.removeHandler(handler)
        _capture.release()


def unreported(lines: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """Optional fields that at least one line left out, in ``OPTIONAL_FIELDS`` order."""
    present = [line for line in lines if isinstance(line, Mapping)]
    missing = {
        field
        for line in present
        for field in OPTIONAL_FIELDS
        if (
            all(line.get(key) is None for key in SCORE_KEYS)
            if field == "score"
            else line.get(field) is None
        )
    }
    if not present:
        missing.update(OPTIONAL_FIELDS)
    return tuple(field for field in OPTIONAL_FIELDS if field in missing)
