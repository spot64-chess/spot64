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
table says; when the outcome depends on that ply, the result is worked out
from the results after each legal move instead, so a position and its moves
always agree. The seventy-five-move rule draws the game outright, so a clock
of 150 is a draw, and so is a win whose next capture or pawn move cannot come
by then.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, cast

import chess
import chess.syzygy

BUNDLED_DIRECTORY = Path(__file__).resolve().parents[2] / "content" / "tablebases"
MANIFEST_PATH = BUNDLED_DIRECTORY / "manifest.json"
# Tables a player adds live here, inside SPOT64_DATA_DIR, never in the package.
DATA_DIRECTORY_NAME = "tablebases"
logger = logging.getLogger(__name__)
# The halfmove clock at which a player may claim a draw (fifty moves by each side).
FIFTY_MOVE_PLIES = 100
# The halfmove clock that draws the game without a claim (75 moves by each side).
SEVENTY_FIVE_MOVE_PLIES = 150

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
    # The outcome depends on a ply the tables round away, at the fifty-move
    # limit or at the seventy-five-move limit.
    "near_fifty_move_limit",
    "near_seventy_five_move_limit",
    # An online lookup the player asked for got no usable answer.
    "lookup_failed",
]
TableSet = Literal["bundled", "download"]

# Better outcomes for the side to move rank higher.
_RANK: dict[ExactOutcome, int] = {
    "loss": 0,
    "loss_but_claimable_draw": 1,
    "draw": 2,
    "win_but_claimable_draw": 3,
    "win": 4,
}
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

_NEAR_FIFTY = NoExactResult("near_fifty_move_limit")
_NEAR_SEVENTY_FIVE = NoExactResult("near_seventy_five_move_limit")
_DRAW = ExactResult("draw", None)


def seventy_five_move_draw(board: chess.Board) -> bool:
    """Whether 75 moves by each side without a capture or pawn move drew the game.

    A mate given by the 150th ply stands (FIDE 9.6.2); one at a later clock came
    after the game was already drawn.
    """
    clock = board.halfmove_clock
    return clock > SEVENTY_FIVE_MOVE_PLIES or (
        clock == SEVENTY_FIVE_MOVE_PLIES and not board.is_checkmate()
    )


def seventy_five_move_limit(dtz: int, clock: int, *, rounded: bool = True) -> Probe | None:
    """The result when the seventy-five-move rule decides a win or loss, else None.

    The next capture or pawn move must come by ply 150. A rounded distance can
    be one ply short; past 100 a distance may count a later phase's 100 plies,
    so its shortest reading is 100 less and the longer one may still be meant.
    """
    distance = abs(dtz)
    later_phase = distance > FIFTY_MOVE_PLIES
    shortest = distance - FIFTY_MOVE_PLIES if later_phase else distance
    if clock + shortest > SEVENTY_FIVE_MOVE_PLIES:
        return _DRAW
    if clock + shortest == SEVENTY_FIVE_MOVE_PLIES and (rounded or later_phase):
        return _NEAR_SEVENTY_FIVE
    return None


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


class CheckStopped(Exception):
    """The caller stopped a check of the table files before its result was known."""


def file_matches(path: Path, entry: ManifestEntry, stop: threading.Event | None = None) -> bool:
    """Whether the file is byte for byte the table the manifest pins.

    Raises CheckStopped within one read once ``stop`` is set.
    """
    try:
        if path.stat().st_size != entry.bytes:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1 << 20):
                if stop is not None and stop.is_set():
                    raise CheckStopped
                digest.update(chunk)
            stream.seek(-16, 2)
            tail = stream.read(16)
    except OSError:
        return False
    return digest.hexdigest() == entry.sha256 and tail.hex() == entry.checksum


_stamp_write_lock = threading.Lock()


class VerificationStamps:
    """Local cache for checked files; bind each stamp to the manifest's current pin."""

    def __init__(self, directory: Path) -> None:
        self._path = directory / "verified.json"
        self._stored = self._load()
        self._updates: dict[str, list[int | str]] = {}
        self._removed: set[str] = set()

    def _load(self) -> dict[str, object]:
        try:
            stored: object = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return cast(dict[str, object], stored) if isinstance(stored, dict) else {}

    @staticmethod
    def _stamp(info: os.stat_result, entry: ManifestEntry) -> list[int | str]:
        return [info.st_size, info.st_mtime_ns, entry.sha256, entry.checksum]

    def _set(self, name: str, stamp: list[int | str]) -> None:
        if self._stored.get(name) != stamp:
            self._updates[name] = stamp
        else:
            self._updates.pop(name, None)
        self._removed.discard(name)

    def record(self, info: os.stat_result, entry: ManifestEntry) -> None:
        """Record the metadata of a file the downloader verified and published."""
        self._set(entry.name, self._stamp(info, entry))

    def verify(self, path: Path, entry: ManifestEntry, stop: threading.Event | None = None) -> bool:
        try:
            before = path.stat()
            stamp = self._stamp(before, entry)
            expected = self._updates.get(entry.name) or self._stored.get(entry.name)
            if before.st_size != entry.bytes or expected != stamp:
                if not file_matches(path, entry, stop) or self._stamp(path.stat(), entry) != stamp:
                    return False
                self._set(entry.name, stamp)
            return True
        except OSError:
            return False

    def keep(self, names: set[str]) -> None:
        self._removed.update(self._stored.keys() - names)
        for name in self._updates.keys() - names:
            del self._updates[name]

    def save(self) -> None:
        if not self._updates and not self._removed:
            return
        # Warm-up and download scan independently. Merge only their own changes,
        # and never prune a stamp another writer just added or replaced.
        with _stamp_write_lock:
            latest = self._load()
            for name in self._removed:
                if latest.get(name) == self._stored[name]:
                    latest.pop(name, None)
            for name, stamp in self._updates.items():
                try:
                    info = (self._path.parent / name).stat()
                except OSError:
                    continue
                if stamp[0] == info.st_size and stamp[1] == info.st_mtime_ns:
                    latest[name] = stamp
            self._write(latest)
            self._stored = latest
            self._updates.clear()
            self._removed.clear()

    def _write(self, stamps: dict[str, object]) -> None:
        temporary = None
        try:
            with NamedTemporaryFile(
                dir=self._path.parent,
                prefix=".verified-",
                suffix=".tmp",
                mode="w",
                encoding="utf-8",
                delete=False,
            ) as target:
                temporary = Path(target.name)
                json.dump(stamps, target, sort_keys=True)
            os.replace(temporary, self._path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def _material(board: chess.Board) -> str:
    return chess.syzygy.normalize_tablename(chess.syzygy.calc_key(board))


class EndgameTables:
    """Probes only the table files that verified against the manifest."""

    def __init__(self, files: Iterable[Path], rejected: Iterable[str] = ()) -> None:
        self._tablebase = chess.syzygy.Tablebase()
        self._probe_lock = threading.Lock()
        self._closed = False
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

    @property
    def verified(self) -> frozenset[str]:
        """Table names verified in this snapshot."""
        return self._verified

    def close(self) -> None:
        with self._probe_lock:
            self._closed = True
            self._tablebase.close()

    def probe(self, board: chess.Board) -> Probe:
        """The exact result for the side to move, or why there is none."""
        with self._probe_lock:
            return self._probe(board)

    def _probe(self, board: chess.Board) -> Probe:
        result, wdl = self._table_result(board)
        if result == _NEAR_FIFTY:
            # A lost position has no drawing move: the defender can at best claim.
            return self._from_moves(board, "win" if wdl > 0 else "loss_but_claimable_draw", result)
        if result == _NEAR_SEVENTY_FIVE:
            # The seventy-five-move rule can draw a lost position outright.
            return self._from_moves(board, "win" if wdl > 0 else "draw", result)
        return result

    def probe_moves(self, board: chess.Board) -> dict[chess.Move, Probe]:
        """The exact result after each legal move, for the player making it."""
        results: dict[chess.Move, Probe] = {}
        with self._probe_lock:
            if (
                not self._closed
                and board.uci_variant == "chess"
                and board.is_valid()
                and seventy_five_move_draw(board)
            ):
                # No move changes a game that is already drawn.
                return dict.fromkeys(board.legal_moves, _DRAW)
            for move in board.legal_moves:
                after = board.copy(stack=False)
                after.push(move)
                results[move] = other_side(self._probe(after))
        return results

    def _from_moves(
        self, board: chess.Board, best_possible: ExactOutcome, unsettled: NoExactResult
    ) -> Probe:
        """The best result a legal move gives the side to move, judging each
        move by the tables alone; absent when one of them cannot tell."""
        # With 99 plies played, the player to move may claim a draw with any
        # move that is not a capture or pawn move, instead of playing on.
        claim = (
            best_possible != "win"
            and board.halfmove_clock >= FIFTY_MOVE_PLIES - 1
            and any(not board.is_zeroing(move) for move in board.legal_moves)
        )
        best: ExactResult | None = None
        missing: NoExactResult | None = None
        for move in board.legal_moves:
            after = board.copy(stack=False)
            after.push(move)
            result = other_side(self._table_result(after)[0])
            if isinstance(result, NoExactResult):
                missing = result
                continue
            if after.halfmove_clock == 0:
                plies: int | None = 1
            elif result.plies_to_zeroing is None:
                plies = None
            else:
                plies = result.plies_to_zeroing + 1
            candidate = ExactResult(result.outcome, plies)
            if candidate.outcome == best_possible:
                return candidate
            if best is None or _better(candidate, best):
                best = candidate
        if best is not None and missing is None:
            if claim and _RANK[best.outcome] < _RANK["loss_but_claimable_draw"]:
                return ExactResult("loss_but_claimable_draw", best.plies_to_zeroing)
            return best
        return missing or unsettled

    def _table_result(self, board: chess.Board) -> tuple[Probe, int]:
        """The tables' result with the clock applied, and their raw win/draw/loss."""
        if self._closed:
            return NoExactResult("unreadable"), 0
        if board.uci_variant != "chess" or not board.is_valid():
            return NoExactResult("not_standard"), 0
        # A drawn game needs no table, whatever the material.
        if seventy_five_move_draw(board):
            return _DRAW, 0
        # Mate ends the game before any draw claim.
        if board.is_checkmate():
            return ExactResult("loss", 0), -2
        if board.castling_rights:
            return NoExactResult("castling_rights"), 0
        if board.occupied == board.kings:
            return ExactResult("draw", None), 0
        material = _material(board)
        if material not in self._coverage:
            own = {f"{material}.rtbw", f"{material}.rtbz"}
            if own & self._rejected:
                return NoExactResult("unverified"), 0
            if own <= self._verified:
                return NoExactResult("missing_table"), 0
            return NoExactResult("not_covered"), 0
        # python-chess must not see the board change while it probes.
        board = board.copy(stack=False)
        try:
            wdl = self._tablebase.probe_wdl(board)
            dtz = self._tablebase.probe_dtz(board) if wdl else 0
            result = apply_halfmove_clock(wdl, dtz, board.halfmove_clock)
            # A winning capture or pawn move, or a mate, ends the count before
            # the defender moves again, whatever the clock.
            if wdl == 2 and result != ExactResult("win", dtz) and self._wins_at_once(board):
                result = ExactResult("win", 1)
        except chess.syzygy.MissingTableError:
            return NoExactResult("missing_table"), 0
        except (OSError, IndexError, ValueError, RecursionError):
            # A file that could not be read at its first probe: python-chess
            # maps it then. Spot64 replaces files atomically and reopens, so
            # only another program writing into a table file reaches this.
            return NoExactResult("unreadable"), 0
        return result, wdl

    def _wins_at_once(self, board: chess.Board) -> bool:
        for move in board.legal_moves:
            zeroing = board.is_zeroing(move)
            board.push(move)
            try:
                if board.is_checkmate() or (zeroing and self._tablebase.probe_wdl(board) == -2):
                    return True
            finally:
                board.pop()
        return False


def _better(candidate: ExactResult, best: ExactResult) -> bool:
    """Whether the side to move prefers candidate: a better outcome, then a
    faster win or a slower loss."""
    if _RANK[candidate.outcome] != _RANK[best.outcome]:
        return _RANK[candidate.outcome] > _RANK[best.outcome]
    if candidate.plies_to_zeroing is None or best.plies_to_zeroing is None:
        return False
    if _RANK[candidate.outcome] > _RANK["draw"]:
        return candidate.plies_to_zeroing < best.plies_to_zeroing
    return candidate.plies_to_zeroing > best.plies_to_zeroing


def apply_halfmove_clock(wdl: int, dtz: int, clock: int) -> Probe:
    if wdl == 0:
        return _DRAW
    limited = seventy_five_move_limit(dtz, clock)
    if limited is not None:
        return limited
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
    return _NEAR_FIFTY


def open_tables(
    directories: Sequence[Path],
    *,
    stamp_directory: Path | None = None,
    stop: threading.Event | None = None,
) -> EndgameTables:
    """Open every table file in the directories that verifies against the manifest.

    A table found in an earlier directory is not replaced by a later copy.
    Files the manifest does not name, or that differ from it, are never opened.
    Only the optional data directory may reuse verification stamps.

    Setting ``stop`` ends the check with CheckStopped; the files checked so far
    keep their stamps, so the next check goes on from there.
    """
    manifest = load_manifest()
    files: dict[str, Path] = {}
    rejected = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        stamps = (
            VerificationStamps(directory)
            if directory == stamp_directory and directory.resolve() != BUNDLED_DIRECTORY
            else None
        )
        checked: set[str] = set()
        verify = stamps.verify if stamps is not None else file_matches
        try:
            for path in sorted(directory.glob("*.rtb[wz]")):
                if path.name in files:
                    continue
                entry = manifest.get(path.name)
                if entry is not None and verify(path, entry, stop):
                    files[path.name] = path
                    if stamps is not None:
                        checked.add(path.name)
                else:
                    rejected.add(path.name)
            if stamps is not None:
                stamps.keep(checked)
        finally:
            if stamps is not None:
                try:
                    stamps.save()
                except OSError:
                    # A read-only data mount can still use freshly checked tables.
                    logger.warning(
                        "Could not save endgame table verification stamps.", exc_info=True
                    )
    return EndgameTables(files.values(), rejected)


def table_directories() -> tuple[Path, ...]:
    """Where this process looks for tables: the bundled set, then the data directory's."""
    data_dir = os.environ.get("SPOT64_DATA_DIR")
    if not data_dir:
        return (BUNDLED_DIRECTORY,)
    return (BUNDLED_DIRECTORY, Path(data_dir) / DATA_DIRECTORY_NAME)


_tables_lock = threading.Lock()
_tables: EndgameTables | None = None


def _open_installed(stop: threading.Event | None = None) -> EndgameTables:
    bundled, *data = table_directories()
    return open_tables([bundled, *data], stamp_directory=data[0] if data else None, stop=stop)


def installed_tables(stop: threading.Event | None = None) -> EndgameTables:
    """The process's verified tables, opened on first use.

    Review, drills and detectors all probe through this one instance, so they
    always agree on what is installed. Setting ``stop`` ends a first use that is
    still checking the files with CheckStopped, and the next call checks again.
    """
    global _tables
    with _tables_lock:
        if _tables is None:
            _tables = _open_installed(stop)
        return _tables


def reload_installed_tables() -> EndgameTables:
    """Open the tables again after files were added or removed."""
    global _tables
    with _tables_lock:
        opened = _open_installed()
        if _tables is not None:
            _tables.close()
        _tables = opened
        return opened


def remove_downloaded_tables(directory: Path, entries: Iterable[ManifestEntry]) -> None:
    """Release mapped tables before unlinking them, including on Windows."""
    global _tables
    with _tables_lock:
        if _tables is not None:
            _tables.close()
            _tables = None
        try:
            for entry in entries:
                (directory / entry.name).unlink(missing_ok=True)
                (directory / f"{entry.name}.part").unlink(missing_ok=True)
        finally:
            _tables = _open_installed()
