"""Exact results of positions with few pieces, from verified Syzygy endgame tables.

Spot64 opens a table file only after its size, SHA-256 and the checksum the
generator embedded in its last 16 bytes all match ``manifest.json`` beside the
bundled files. Probing a damaged file is undefined behaviour in python-chess, so
a file that failed verification is never handed to it. python-chess reads a
file at its first probe; a file another program rewrites after it verified is
not detected.

A result is either exact, for the side to move, or explicitly absent with a
reason; it is never an estimate. The tables assume the fifty-move counter is
zero, so the board's halfmove clock is applied here with the distance to the
next capture or pawn move (DTZ). That distance can be one ply longer than the
table says, so a result whose outcome depends on that ply is reported as absent.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, cast

import chess
import chess.syzygy

BUNDLED_DIRECTORY = Path(__file__).resolve().parents[2] / "content" / "tablebases"
MANIFEST_PATH = BUNDLED_DIRECTORY / "manifest.json"
# Tables a player adds live here, inside SPOT64_DATA_DIR, never in the package.
DATA_DIRECTORY_NAME = "tablebases"
# The halfmove clock at which a player may claim a draw (fifty moves by each side).
FIFTY_MOVE_PLIES = 100

ExactOutcome = Literal["win", "win_but_claimable_draw", "draw", "loss_but_claimable_draw", "loss"]
NoExactReason = Literal[
    # The position is not standard chess, or not a legal position.
    "not_standard",
    # The tables hold no position with castling rights.
    "castling_rights",
    # No verified table holds this material.
    "not_covered",
    # A table for this material is present but did not verify.
    "unverified",
    # This material's tables verified, but a table it leads to did not.
    "missing_table",
    # A verified table could no longer be read.
    "unreadable",
    # The outcome depends on a ply the tables round away.
    "near_fifty_move_limit",
]
TableSet = Literal["bundled", "download"]

_OTHER_SIDE: dict[ExactOutcome, ExactOutcome] = {
    "win": "loss",
    "win_but_claimable_draw": "loss_but_claimable_draw",
    "draw": "draw",
    "loss_but_claimable_draw": "win_but_claimable_draw",
    "loss": "win",
}


@dataclass(frozen=True)
class ExactResult:
    outcome: ExactOutcome
    # Plies to the next capture or pawn move along the tables' line, as the
    # tables give it (possibly one ply short); None for a draw.
    plies_to_zeroing: int | None


@dataclass(frozen=True)
class NoExactResult:
    reason: NoExactReason


Probe = ExactResult | NoExactResult


@dataclass(frozen=True)
class ManifestEntry:
    name: str
    pieces: int
    bytes: int
    sha256: str
    # The checksum the generator embedded in the file's last 16 bytes.
    checksum: str
    set: TableSet


def other_side(probe: Probe) -> Probe:
    """The same result seen by the other player."""
    if isinstance(probe, NoExactResult):
        return probe
    return ExactResult(_OTHER_SIDE[probe.outcome], probe.plies_to_zeroing)


@cache
def load_manifest() -> dict[str, ManifestEntry]:
    document = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if document.get("format_version") != 1:
        raise ValueError(f"{MANIFEST_PATH} has an unsupported format_version")
    entries = {}
    for item in document["files"]:
        entry = ManifestEntry(
            name=item["name"],
            pieces=item["pieces"],
            bytes=item["bytes"],
            sha256=item["sha256"],
            checksum=item["checksum"],
            set=cast(TableSet, item["set"]),
        )
        entries[entry.name] = entry
    return entries


def file_matches(path: Path, entry: ManifestEntry) -> bool:
    """Whether the file is byte for byte the table the manifest pins."""
    try:
        if path.stat().st_size != entry.bytes:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1 << 20):
                digest.update(chunk)
            stream.seek(-16, 2)
            tail = stream.read(16)
    except OSError:
        return False
    return digest.hexdigest() == entry.sha256 and tail.hex() == entry.checksum


def _mates_in_one(board: chess.Board) -> bool:
    for move in board.legal_moves:
        board.push(move)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return True
    return False


def _material(board: chess.Board) -> str:
    return chess.syzygy.normalize_tablename(chess.syzygy.calc_key(board))


class EndgameTables:
    """Probes only the table files that verified against the manifest."""

    def __init__(self, files: Iterable[Path], rejected: Iterable[str] = ()) -> None:
        self._tablebase = chess.syzygy.Tablebase()
        verified = set()
        for path in files:
            self._tablebase.add_file(str(path))
            verified.add(path.name)
        self._verified = frozenset(verified)
        self._rejected = frozenset(rejected) - self._verified
        materials = {name.split(".")[0] for name in self._verified}
        self._coverage = frozenset(
            material
            for material in materials
            if all(
                f"{needed}.rtbw" in self._verified and f"{needed}.rtbz" in self._verified
                for needed in chess.syzygy.all_dependencies([material])
            )
        )

    @property
    def coverage(self) -> frozenset[str]:
        """Materials, as table names, whose every needed table verified."""
        return self._coverage

    @property
    def rejected(self) -> frozenset[str]:
        """Table files that were present but did not verify."""
        return self._rejected

    def close(self) -> None:
        self._tablebase.close()

    def probe(self, board: chess.Board) -> Probe:
        """The exact result for the side to move, or why there is none."""
        if board.uci_variant != "chess" or not board.is_valid():
            return NoExactResult("not_standard")
        # Mate ends the game before any draw claim, whatever the clock says.
        if board.is_checkmate():
            return ExactResult("loss", 0)
        if board.castling_rights:
            return NoExactResult("castling_rights")
        if board.occupied == board.kings:
            return ExactResult("draw", None)
        material = _material(board)
        if material not in self._coverage:
            own = {f"{material}.rtbw", f"{material}.rtbz"}
            if own & self._rejected:
                return NoExactResult("unverified")
            if own <= self._verified:
                return NoExactResult("missing_table")
            return NoExactResult("not_covered")
        # python-chess must not see the board change while it probes.
        board = board.copy(stack=False)
        try:
            wdl = self._tablebase.probe_wdl(board)
            dtz = self._tablebase.probe_dtz(board) if wdl else 0
        except chess.syzygy.MissingTableError:
            return NoExactResult("missing_table")
        except (OSError, IndexError, ValueError, RecursionError):
            # A file that could not be read at its first probe: python-chess
            # maps it then. Spot64 replaces files atomically and reopens, so
            # only another program writing into a table file reaches this.
            return NoExactResult("unreadable")
        if wdl == 2 and board.halfmove_clock and _mates_in_one(board):
            return ExactResult("win", 1)
        return apply_halfmove_clock(wdl, dtz, board.halfmove_clock)

    def probe_moves(self, board: chess.Board) -> dict[chess.Move, Probe]:
        """The exact result after each legal move, for the player making it."""
        results = {}
        for move in board.legal_moves:
            after = board.copy(stack=False)
            after.push(move)
            results[move] = other_side(self.probe(after))
        return results


def apply_halfmove_clock(wdl: int, dtz: int, clock: int) -> Probe:
    if wdl == 0:
        return ExactResult("draw", None)
    distance = abs(dtz)
    claimable: ExactOutcome = "win_but_claimable_draw" if wdl > 0 else "loss_but_claimable_draw"
    if abs(wdl) == 1:
        return ExactResult(claimable, distance)
    # A decisive result needs the next capture or pawn move before a draw can
    # be claimed. With a zero clock the tables' own rounding never changes the
    # outcome; otherwise the true distance may be one ply longer.
    if clock == 0 or distance + 1 + clock <= FIFTY_MOVE_PLIES:
        return ExactResult("win" if wdl > 0 else "loss", distance)
    if distance + clock > FIFTY_MOVE_PLIES:
        return ExactResult(claimable, distance)
    return NoExactResult("near_fifty_move_limit")


def open_tables(directories: Sequence[Path]) -> EndgameTables:
    """Open every table file in the directories that verifies against the manifest.

    A table found in an earlier directory is not replaced by a later copy.
    Files the manifest does not name, or that differ from it, are never opened.
    """
    manifest = load_manifest()
    files: dict[str, Path] = {}
    rejected = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.rtb[wz]")):
            if path.name in files:
                continue
            entry = manifest.get(path.name)
            if entry is not None and file_matches(path, entry):
                files[path.name] = path
            else:
                rejected.add(path.name)
    return EndgameTables(files.values(), rejected)


def table_directories() -> tuple[Path, ...]:
    """Where this process looks for tables: the bundled set, then the data directory's."""
    data_dir = os.environ.get("SPOT64_DATA_DIR")
    if not data_dir:
        return (BUNDLED_DIRECTORY,)
    return (BUNDLED_DIRECTORY, Path(data_dir) / DATA_DIRECTORY_NAME)


_tables_lock = threading.Lock()
_tables: EndgameTables | None = None


def installed_tables() -> EndgameTables:
    """The process's verified tables, opened on first use.

    Review, drills and detectors all probe through this one instance, so they
    always agree on what is installed.
    """
    global _tables
    with _tables_lock:
        if _tables is None:
            _tables = open_tables(table_directories())
        return _tables


def reload_installed_tables() -> EndgameTables:
    """Open the tables again after files were added or removed.

    The replaced instance is not closed: a probe already running on it finishes
    there, and its files close when it is collected.
    """
    global _tables
    opened = open_tables(table_directories())
    with _tables_lock:
        _tables = opened
    return opened
