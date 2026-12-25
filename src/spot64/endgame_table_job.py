"""One desktop-owned, resumable download of the five-piece endgame tables."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import stat
import threading
import time
from collections.abc import Callable
from pathlib import Path

import chess
import httpx

from spot64.download_transport import DownloadTransport
from spot64.endgame_table_state import TableDownloadErrorCode, TableDownloadState, TableInstallation
from spot64.providers.engine import tablebase

logger = logging.getLogger(__name__)
_MIRROR = "https://tablebase.lichess.ovh/tables/standard"
_FREE_SPACE_MARGIN = 64 * 1024 * 1024
_PROGRESS_INTERVAL = 0.1
_MAX_SUBSCRIPTIONS = 8
_ACTIVE = {"running", "cancelling"}
_INSTALL_CHECKS: tuple[tuple[str, tablebase.ExactOutcome], ...] = (
    ("4k2r/8/8/8/8/8/8/QQ2K3 w - - 0 1", "win"),
    ("4k2n/8/8/8/8/8/8/NN2K3 w - - 0 1", "draw"),
)


class TableDownloadRunning(Exception):
    """A download already owns the table files."""


class TableOperationError(Exception):
    """An error with words safe to show to the player."""

    def __init__(self, message: str, code: TableDownloadErrorCode = "endgame_table_files") -> None:
        super().__init__(message)
        self.code = code


class TableSubscriptionLimit(Exception):
    """No slot is available for another progress stream."""


class _Cancelled(Exception):
    pass


class TableDownloadSubscription:
    def __init__(self, job: TableDownloadJob) -> None:
        self._job = job
        self._loop = asyncio.get_running_loop()
        self._event = asyncio.Event()
        self._pending = False
        self._closed = False

    def _notify_locked(self) -> None:
        if not self._pending:
            self._pending = True
            try:
                self._loop.call_soon_threadsafe(self._event.set)
            except RuntimeError:
                self._closed = True
                self._job._listeners.discard(self)

    async def next_state(self) -> TableDownloadState | None:
        await self._event.wait()
        with self._job._lock:
            self._event.clear()
            self._pending = False
            return None if self._closed else self._job._state

    def close(self) -> None:
        with self._job._lock:
            self._closed = True
            self._job._listeners.discard(self)
            self._notify_locked()


class TableDownloadJob:
    def __init__(
        self,
        data_dir: Path,
        *,
        base_url: str = _MIRROR,
        transport: Callable[[threading.Event], httpx.BaseTransport] = DownloadTransport,
    ) -> None:
        self.directory = data_dir / tablebase.DATA_DIRECTORY_NAME
        self._base_url = base_url
        self._transport = transport
        self._entries = tuple(e for e in tablebase.load_manifest().values() if e.set == "download")
        self._materials = {Path(e.name).stem for e in self._entries}
        self._commands = threading.Lock()
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._listeners: set[TableDownloadSubscription] = set()
        self._state = TableDownloadState(
            revision=0,
            status="idle",
            files_done=0,
            files_total=len(self._entries),
            bytes_done=0,
            bytes_total=sum(e.bytes for e in self._entries),
            bytes_per_second=None,
            error=None,
            error_code=None,
            installed=TableInstallation(
                complete=False,
                materials_covered=0,
                materials_total=len(self._materials),
                covered_materials=(),
                files_on_disk=0,
                bytes_on_disk=0,
                rejected_files=(),
            ),
        )
        for entry in self._entries:
            try:
                self._part(entry).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not clear an old endgame table download part.", exc_info=True)

    def _part(self, entry: tablebase.ManifestEntry) -> Path:
        return self.directory / f"{entry.name}.part"

    def _installation(self, tables: tablebase.EndgameTables) -> TableInstallation:
        count = size = 0
        for entry in self._entries:
            path = self.directory / entry.name
            try:
                info = path.stat()
            except OSError:
                # An unresolvable link can still be removed, but has no table bytes.
                count += path.is_symlink()
                continue
            if stat.S_ISREG(info.st_mode):
                count += 1
                size += info.st_size
        covered = tuple(sorted(self._materials & tables.coverage))
        return TableInstallation(
            complete=len(covered) == len(self._materials),
            materials_covered=len(covered),
            materials_total=len(self._materials),
            covered_materials=covered,
            files_on_disk=count,
            bytes_on_disk=size,
            rejected_files=tuple(sorted(tables.rejected)),
        )

    def _refresh(self, tables: tablebase.EndgameTables) -> TableDownloadState:
        verified = [entry for entry in self._entries if entry.name in tables.verified]
        return self._state.model_copy(
            update={
                "files_done": len(verified),
                "bytes_done": sum(e.bytes for e in verified),
                "installed": self._installation(tables),
            }
        )

    def _publish_locked(self, state: TableDownloadState) -> TableDownloadState:
        self._state = state.model_copy(update={"revision": self._state.revision + 1})
        for listener in tuple(self._listeners):
            listener._notify_locked()
        return self._state

    def state(self) -> TableDownloadState:
        with self._lock:
            if self._state.revision:
                return self._state
        # Initial inspection does not hold up an explicit start. If a command
        # published while we inspected the files, keep its newer snapshot.
        snapshot = self._refresh(tablebase.installed_tables())
        with self._lock:
            if self._state.revision:
                return self._state
            return self._publish_locked(snapshot)

    def subscribe(self) -> tuple[TableDownloadState, TableDownloadSubscription]:
        with self._lock:
            if len(self._listeners) >= _MAX_SUBSCRIPTIONS:
                raise TableSubscriptionLimit
            listener = TableDownloadSubscription(self)
            self._listeners.add(listener)
            return self._state, listener

    def _check_not_running(self) -> None:
        with self._lock:
            if self._state.status in _ACTIVE:
                raise TableDownloadRunning

    def start(self) -> TableDownloadState:
        with self._commands:
            self._check_not_running()
            self._cancel.clear()
            with self._lock:
                running = self._publish_locked(
                    self._state.model_copy(
                        update={
                            "status": "running",
                            "bytes_per_second": None,
                            "error": None,
                            "error_code": None,
                        }
                    )
                )
                self._thread = threading.Thread(target=self._run, daemon=True)
                try:
                    self._thread.start()
                except RuntimeError as error:
                    self._thread = None
                    message = "Could not start the endgame table download. Try again."
                    self._publish_locked(
                        running.model_copy(
                            update={
                                "status": "failed",
                                "error": message,
                                "error_code": "endgame_table_files",
                            }
                        )
                    )
                    raise TableOperationError(message) from error
                return running

    def cancel(self) -> TableDownloadState:
        self.state()
        with self._lock:
            if self._state.status == "running":
                self._cancel.set()
                return self._publish_locked(self._state.model_copy(update={"status": "cancelling"}))
            return self._state

    def remove(self) -> TableDownloadState:
        with self._commands:
            self._check_not_running()
            message = None
            try:
                tablebase.remove_downloaded_tables(self.directory, self._entries)
            except OSError:
                message = (
                    "Could not remove all the five-piece tables. "
                    "Close any app using them and try again."
                )
            snapshot = self._refresh(tablebase.installed_tables())
            with self._lock:
                result = self._publish_locked(
                    snapshot.model_copy(
                        update={
                            "status": "failed" if message else "idle",
                            "bytes_per_second": None,
                            "error": message,
                            "error_code": "endgame_table_files" if message else None,
                        }
                    )
                )
            if message:
                raise TableOperationError(message)
            return result

    def close(self) -> None:
        with self._lock:
            self._cancel.set()
            for listener in tuple(self._listeners):
                listener._closed = True
                listener._notify_locked()
            self._listeners.clear()
            worker = self._thread
        if worker is not None:
            worker.join(timeout=2)

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise _Cancelled

    def _download(
        self,
        client: httpx.Client,
        entry: tablebase.ManifestEntry,
        stamps: tablebase.VerificationStamps,
        progress: Callable[[int], None],
    ) -> None:
        part = self._part(entry)
        part.unlink(missing_ok=True)
        kind = "wdl" if entry.name.endswith(".rtbw") else "dtz"
        bad_file = "A downloaded table did not pass its check. Try downloading again."
        try:
            size = 0
            with client.stream("GET", f"{self._base_url}/3-4-5-{kind}/{entry.name}") as response:
                response.raise_for_status()
                with part.open("xb") as target:
                    for chunk in response.iter_raw():
                        self._check_cancel()
                        size += len(chunk)
                        if size > entry.bytes:
                            raise TableOperationError(bad_file)
                        target.write(chunk)
                        progress(size)
                    target.flush()
                    os.fsync(target.fileno())
            self._check_cancel()
            if not tablebase.file_matches(part, entry):
                raise TableOperationError(bad_file)
            verified_info = part.stat()
            self._check_cancel()
            os.replace(part, self.directory / entry.name)
            stamps.record(verified_info, entry)
            stamps.save()
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError):
            # The transport interrupts setup or a stalled read with an HTTP error.
            self._check_cancel()
            raise
        finally:
            part.unlink(missing_ok=True)

    def _prepare(
        self,
    ) -> tuple[list[tablebase.ManifestEntry], tablebase.VerificationStamps, int]:
        self._check_cancel()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamps = tablebase.VerificationStamps(self.directory)
        missing = []
        remaining = 0
        for entry in self._entries:
            self._check_cancel()
            if not stamps.verify(self.directory / entry.name, entry):
                missing.append(entry)
                remaining += entry.bytes
        self._check_cancel()
        if remaining and shutil.disk_usage(self.directory).free < remaining + _FREE_SPACE_MARGIN:
            raise TableOperationError(
                "Not enough free space. Free some disk space and try again.",
                "endgame_table_space",
            )
        stamps.save()
        return missing, stamps, remaining

    def _transfer(
        self,
        missing: list[tablebase.ManifestEntry],
        stamps: tablebase.VerificationStamps,
        remaining: int,
    ) -> None:
        started = time.monotonic()
        files_done = len(self._entries) - len(missing)
        bytes_done = resumed_bytes = self._state.bytes_total - remaining
        pending: int | None = None
        changed = threading.Event()
        stop = threading.Event()

        def publish_locked(size: int) -> None:
            elapsed = time.monotonic() - started
            self._publish_locked(
                self._state.model_copy(
                    update={
                        "files_done": files_done,
                        "bytes_done": size,
                        "bytes_per_second": (size - resumed_bytes) / elapsed
                        if size > resumed_bytes and elapsed > 0
                        else None,
                    }
                )
            )

        def report(in_flight: int) -> None:
            nonlocal pending
            with self._lock:
                if pending is None:
                    changed.set()
                pending = bytes_done + in_flight

        def flush() -> None:
            nonlocal pending
            # A stalled socket won't call report again. Send its last chunk
            # after one interval, coalescing any other chunks received meanwhile.
            while True:
                changed.wait()
                if stop.wait(_PROGRESS_INTERVAL):
                    return
                with self._lock:
                    changed.clear()
                    if pending is not None:
                        publish_locked(pending)
                        pending = None

        with self._lock:
            publish_locked(bytes_done)
        reporter = threading.Thread(target=flush, daemon=True)
        reporter.start()
        try:
            with httpx.Client(transport=self._transport(self._cancel), timeout=15) as client:
                for entry in missing:
                    self._check_cancel()
                    self._download(client, entry, stamps, report)
                    with self._lock:
                        files_done += 1
                        bytes_done += entry.bytes
                        pending = None
                        publish_locked(bytes_done)
        finally:
            stop.set()
            changed.set()
            reporter.join()

    def _run(self) -> None:
        message = None
        error_code: TableDownloadErrorCode | None = None
        cancelled = False

        try:
            missing, stamps, remaining = self._prepare()
            if missing:
                self._transfer(missing, stamps, remaining)
        except _Cancelled:
            cancelled = True
        except TableOperationError as error:
            message = str(error)
            error_code = error.code
        except httpx.HTTPError:
            message = "The endgame table download stopped. Check your connection and try again."
        except OSError:
            message = "Could not save the endgame tables. Check your free disk space and try again."
        except Exception:
            logger.exception("Unexpected failure in the endgame table download.")
            message = "Could not download the five-piece tables. Try again."
        try:
            tables = tablebase.reload_installed_tables()
            snapshot = self._refresh(tables)
            if message is None and not cancelled:
                if not snapshot.installed.complete or not self._check_installation(tables):
                    message = (
                        "The five-piece tables did not pass their check. Remove them and try again."
                    )
                    snapshot = snapshot.model_copy(
                        update={
                            "installed": snapshot.installed.model_copy(update={"complete": False})
                        }
                    )
        except (OSError, ValueError, RuntimeError):
            logger.exception("Could not reopen the endgame tables after downloading.")
            snapshot = self._state
            message = "Could not check the five-piece tables. Restart Spot64 and try again."
            error_code = None
        with self._lock:
            self._publish_locked(
                snapshot.model_copy(
                    update={
                        "status": "cancelled"
                        if cancelled
                        else "failed"
                        if message
                        else "succeeded",
                        "error": None if cancelled else message,
                        "error_code": None if cancelled else error_code,
                        "bytes_per_second": None,
                    }
                )
            )

    @staticmethod
    def _check_installation(tables: tablebase.EndgameTables) -> bool:
        for fen, expected in _INSTALL_CHECKS:
            actual = tables.probe(chess.Board(fen))
            if not isinstance(actual, tablebase.ExactResult) or actual.outcome != expected:
                return False
        return True
