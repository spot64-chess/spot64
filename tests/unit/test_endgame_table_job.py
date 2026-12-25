from __future__ import annotations

import asyncio
import json
import os
import runpy
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import chess
import httpcore
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spot64 import endgame_table_job as download
from spot64.api.desktop_security import SHELL_TOKEN_HEADER, add_desktop_security
from spot64.api.endgame_tables import router
from spot64.endgame_table_job import TableDownloadJob
from spot64.endgame_table_state import TableDownloadState
from spot64.providers.engine import tablebase

ENDPOINT = "/v1/app/endgame-tables"
SOURCE = tablebase.BUNDLED_DIRECTORY
NAMES = ("KRvK.rtbw", "KRvK.rtbz", "KQvK.rtbw", "KQvK.rtbz")
WIN = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
DRAW = "k7/8/1QK5/8/8/8/8/8 b - - 0 1"
Reply = Callable[[httpx.Request, threading.Event], httpx.Response]
MakeJob = Callable[[Reply], tuple[TableDownloadJob, TestClient]]


@pytest.fixture
def make_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MakeJob]:
    manifest = tablebase.load_manifest()
    entries = {name: replace(manifest[name], set="download") for name in NAMES}
    entries.update({name: manifest[name] for name in ("KBvK.rtbw", "KBvK.rtbz")})
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    for name in entries.keys() - set(NAMES):
        (bundle / name).write_bytes((SOURCE / name).read_bytes())
    data = tmp_path / "data"
    monkeypatch.setenv("SPOT64_DATA_DIR", str(data))
    monkeypatch.setattr(tablebase, "BUNDLED_DIRECTORY", bundle)
    monkeypatch.setattr(tablebase, "load_manifest", lambda: entries)
    monkeypatch.setattr(tablebase, "_tables", None)
    monkeypatch.setattr(download, "_INSTALL_CHECKS", ((WIN, "win"), (DRAW, "draw")))
    jobs: list[TableDownloadJob] = []

    def make(reply: Reply) -> tuple[TableDownloadJob, TestClient]:
        job = TableDownloadJob(
            data, transport=lambda cancel: httpx.MockTransport(lambda req: reply(req, cancel))
        )
        jobs.append(job)
        app = FastAPI()
        add_desktop_security(app, "fixture-shell-token")
        app.include_router(router)
        app.state.endgame_table_job = job
        return job, TestClient(app, headers={SHELL_TOKEN_HEADER: "fixture-shell-token"})

    yield make
    for job in jobs:
        job.close()
    if tablebase._tables is not None:
        tablebase._tables.close()


def test_endgame_schema_documents_guard_and_event_responses(make_job: MakeJob) -> None:
    _, client = make_job(lambda request, _: _real_bytes(request))
    paths = client.get("/openapi.json").json()["paths"]
    for path, method in (
        (ENDPOINT, "get"),
        (ENDPOINT, "post"),
        (ENDPOINT, "delete"),
        (ENDPOINT + "/files", "delete"),
        (ENDPOINT + "/events", "get"),
    ):
        assert paths[path][method]["responses"].keys() >= {"401", "404"}
    events = paths[ENDPOINT + "/events"]["get"]["responses"]
    assert "429" in events
    assert "application/x-ndjson" in events["200"]["content"]


def _real_bytes(request: httpx.Request) -> httpx.Response:
    name = request.url.path.rsplit("/", 1)[-1]
    return httpx.Response(200, stream=httpx.ByteStream((SOURCE / name).read_bytes()))


def _finished(job: TableDownloadJob) -> TableDownloadState:
    assert job._thread is not None
    job._thread.join(timeout=3)
    assert not job._thread.is_alive()
    return job.state()


def test_download_uses_correct_urls_resumes_and_reloads_verified_tables(make_job: MakeJob) -> None:
    requests = []

    def reply(request: httpx.Request, _: threading.Event) -> httpx.Response:
        requests.append(str(request.url))
        return _real_bytes(request)

    job, client = make_job(reply)
    job.directory.mkdir(parents=True)
    existing = job.directory / NAMES[0]
    existing.write_bytes((SOURCE / existing.name).read_bytes())
    existing_time = existing.stat().st_mtime_ns
    assert tablebase.installed_tables().probe(chess.Board(WIN)) == tablebase.NoExactResult(
        "not_covered"
    )
    response = client.post(ENDPOINT)
    assert response.status_code == 202
    state = _finished(job)
    assert state.status == "succeeded"
    assert state.files_done == state.files_total == len(NAMES)
    assert state.bytes_done == state.bytes_total == state.installed.bytes_on_disk
    assert state.installed.complete and state.installed.materials_covered == 2
    assert existing.stat().st_mtime_ns == existing_time
    assert requests == [
        "https://tablebase.lichess.ovh/tables/standard/3-4-5-dtz/KRvK.rtbz",
        "https://tablebase.lichess.ovh/tables/standard/3-4-5-wdl/KQvK.rtbw",
        "https://tablebase.lichess.ovh/tables/standard/3-4-5-dtz/KQvK.rtbz",
    ]
    assert set(json.loads((job.directory / "verified.json").read_text())) == set(NAMES)
    assert isinstance(tablebase.installed_tables().probe(chess.Board(WIN)), tablebase.ExactResult)
    stream = client.get(ENDPOINT + "/events")
    assert stream.headers["content-type"] == "application/x-ndjson"
    assert stream.text.splitlines() == [state.model_dump_json()]


def test_linked_tables_report_verified_target_size(make_job: MakeJob, tmp_path: Path) -> None:
    job, client = make_job(lambda request, _: _real_bytes(request))
    job.directory.mkdir(parents=True)
    target = tmp_path / "linked-table"
    target.write_bytes((SOURCE / NAMES[0]).read_bytes())
    (job.directory / NAMES[0]).symlink_to(target)

    state = client.get(ENDPOINT).json()
    assert state["files_done"] == state["installed"]["files_on_disk"] == 1
    assert state["installed"]["bytes_on_disk"] == target.stat().st_size

    assert client.delete(ENDPOINT + "/files").json()["installed"]["bytes_on_disk"] == 0
    assert target.is_file()


def test_checksum_mismatch_discards_part_and_leaves_good_file(make_job: MakeJob) -> None:
    def reply(request: httpx.Request, _: threading.Event) -> httpx.Response:
        if request.url.path.endswith(NAMES[0]):
            return _real_bytes(request)
        valid = (SOURCE / NAMES[1]).read_bytes()
        bad = bytes([valid[0] ^ 1]) + valid[1:]
        return httpx.Response(200, stream=httpx.ByteStream(bad))

    job, client = make_job(reply)
    assert client.post(ENDPOINT).status_code == 202
    state = _finished(job)
    assert state.status == "failed"
    assert state.error == "A downloaded table did not pass its check. Try downloading again."
    assert state.files_done == state.installed.files_on_disk == 1
    assert (job.directory / NAMES[0]).is_file()
    assert not (job.directory / NAMES[1]).exists()
    assert not list(job.directory.glob("*.part"))
    assert isinstance(tablebase.installed_tables().probe(chess.Board(WIN)), tablebase.NoExactResult)


def test_cancel_during_read_keeps_verified_files_and_rejects_competing_mutations(
    make_job: MakeJob,
) -> None:
    reading = threading.Event()
    unblocked = threading.Event()
    requests = []

    class Stalled(httpx.SyncByteStream):
        def __init__(self, cancel: threading.Event) -> None:
            self.cancel = cancel

        def __iter__(self) -> Iterator[bytes]:
            yield b"unfinished"
            reading.set()
            if self.cancel.wait(3):
                unblocked.set()
                raise httpx.ReadError("Cancelled")

    def reply(request: httpx.Request, cancel: threading.Event) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        requests.append(name)
        if name == NAMES[2] and requests.count(name) == 1:
            return httpx.Response(200, stream=Stalled(cancel))
        return _real_bytes(request)

    job, client = make_job(reply)
    assert client.post(ENDPOINT).status_code == 202
    assert reading.wait(3)
    assert list(job.directory.glob("*.part")) == [job.directory / (NAMES[2] + ".part")]
    assert client.get(ENDPOINT).json()["files_done"] == 2
    assert client.post(ENDPOINT).status_code == 409
    assert client.delete(ENDPOINT + "/files").status_code == 409
    assert client.delete(ENDPOINT).json()["status"] == "cancelling"
    state = _finished(job)
    assert unblocked.is_set() and state.status == "cancelled"
    assert state.installed.materials_covered == 1 and not state.installed.complete
    assert client.get(ENDPOINT).json()["installed"]["covered_materials"] == ["KRvK"]
    assert not list(job.directory.glob("*.part"))
    assert client.post(ENDPOINT).status_code == 202
    assert _finished(job).status == "succeeded"
    assert requests == [*NAMES[:3], *NAMES[2:]]


@pytest.mark.parametrize("phase", ["tcp", "tls"])
def test_cancel_does_not_wait_for_connection_setup(
    make_job: MakeJob, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    connecting = threading.Event()
    release = threading.Event()
    closed = threading.Event()

    class Connection(httpcore.NetworkStream):
        def start_tls(self, *_args, **_kwargs) -> httpcore.NetworkStream:
            return stalled_setup()

        def close(self) -> None:
            closed.set()

    def stalled_setup() -> httpcore.NetworkStream:
        connecting.set()
        release.wait(5)
        return Connection()

    def connect_tcp(*_args, **_kwargs) -> httpcore.NetworkStream:
        return stalled_setup() if phase == "tcp" else Connection()

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect_tcp)
    job, client = make_job(lambda request, _: _real_bytes(request))
    job._transport = download.DownloadTransport
    assert client.post(ENDPOINT).status_code == 202
    try:
        assert connecting.wait(3)
        assert client.delete(ENDPOINT).json()["status"] == "cancelling"
        assert job._thread is not None
        job._thread.join(timeout=0.75)
        assert not job._thread.is_alive()
        assert job.state().status == "cancelled"
        assert job.state().error is None
    finally:
        release.set()
    assert closed.wait(3)


def test_stalled_body_delivers_its_last_in_flight_progress(
    make_job: MakeJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    stalled = threading.Event()
    release = threading.Event()
    data = (SOURCE / NAMES[0]).read_bytes()
    chunk_size = len(data) // 2

    class OneChunk(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            yield data[:chunk_size]
            stalled.set()
            release.wait(3)
            yield data[chunk_size:]

    def reply(request: httpx.Request, _: threading.Event) -> httpx.Response:
        if request.url.path.endswith(NAMES[0]):
            return httpx.Response(200, stream=OneChunk())
        return _real_bytes(request)

    async def receive() -> TableDownloadState:
        state, listener = job.subscribe()
        try:
            while state.bytes_done != chunk_size:
                update = await listener.next_state()
                assert update is not None
                state = update
            return state
        finally:
            listener.close()

    # Force the chunk into the same throttle interval as the initial progress.
    monkeypatch.setattr(download, "time", SimpleNamespace(monotonic=lambda: 1.0))
    job, client = make_job(reply)
    assert client.post(ENDPOINT).status_code == 202
    try:
        assert stalled.wait(3)
        progress = asyncio.run(asyncio.wait_for(receive(), timeout=0.75))
        assert progress.status == "running"
        assert progress.files_done == 0
    finally:
        release.set()
    assert _finished(job).status == "succeeded"


def test_cancel_after_last_verified_file_does_not_hide_success(
    make_job: MakeJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    job, client = make_job(lambda request, _: _real_bytes(request))
    reloading = threading.Event()
    allow_reload = threading.Event()
    reload_tables = tablebase.reload_installed_tables
    check_installation = job._check_installation
    checked = []

    def reload_after_cancel() -> tablebase.EndgameTables:
        reloading.set()
        allow_reload.wait(3)
        return reload_tables()

    def check(tables: tablebase.EndgameTables) -> bool:
        checked.append(tables.coverage)
        return check_installation(tables)

    monkeypatch.setattr(tablebase, "reload_installed_tables", reload_after_cancel)
    monkeypatch.setattr(job, "_check_installation", check)
    assert client.post(ENDPOINT).status_code == 202
    try:
        assert reloading.wait(3)
        assert client.get(ENDPOINT).json()["files_done"] == len(NAMES)
        assert client.delete(ENDPOINT).json()["status"] == "cancelling"
    finally:
        allow_reload.set()

    state = _finished(job)
    assert state.status == "succeeded"
    assert state.installed.complete
    assert len(checked) == 1


def test_start_and_cancel_do_not_wait_for_installed_file_verification(
    make_job: MakeJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    job, client = make_job(lambda request, _: _real_bytes(request))
    job.directory.mkdir(parents=True)
    existing = job.directory / NAMES[0]
    existing.write_bytes((SOURCE / existing.name).read_bytes())
    verifying = threading.Event()
    allow_verify = threading.Event()
    verify = tablebase.VerificationStamps.verify

    def slow_verify(
        stamps: tablebase.VerificationStamps,
        path: Path,
        entry: tablebase.ManifestEntry,
        stop: threading.Event | None = None,
    ) -> bool:
        if path == existing:
            verifying.set()
            allow_verify.wait(5)
        return verify(stamps, path, entry, stop)

    monkeypatch.setattr(tablebase.VerificationStamps, "verify", slow_verify)
    with ThreadPoolExecutor() as executor:
        started = executor.submit(client.post, ENDPOINT)
        try:
            assert verifying.wait(3)
            assert started.result(timeout=2).status_code == 202
            assert client.get(ENDPOINT).json()["status"] == "running"
            assert client.delete(ENDPOINT).json()["status"] == "cancelling"
        finally:
            allow_verify.set()

    state = _finished(job)
    assert state.status == "cancelled"
    assert state.installed.files_on_disk == 1


def test_disk_space_refusal_uses_only_remaining_bytes(
    make_job: MakeJob, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = []

    def reply(request: httpx.Request, _: threading.Event) -> httpx.Response:
        requests.append(request.url.path)
        return _real_bytes(request)

    job, client = make_job(reply)
    job.directory.mkdir(parents=True)
    (job.directory / NAMES[0]).write_bytes((SOURCE / NAMES[0]).read_bytes())
    remaining = sum(tablebase.load_manifest()[name].bytes for name in NAMES[1:])
    sufficient = download._FREE_SPACE_MARGIN + remaining
    free = sufficient - 1

    def disk_usage(_path: Path) -> SimpleNamespace:
        return SimpleNamespace(free=free)

    monkeypatch.setattr(download.shutil, "disk_usage", disk_usage)
    assert client.post(ENDPOINT).status_code == 202
    refusal = _finished(job)
    assert refusal.status == "failed"
    assert refusal.error == "Not enough free space. Free some disk space and try again."
    assert not requests
    events = client.get(ENDPOINT + "/events")
    assert json.loads(events.text)["error_code"] == "endgame_table_space"
    free = sufficient
    assert client.post(ENDPOINT).status_code == 202
    assert _finished(job).status == "succeeded"
    assert len(requests) == 3


def test_removal_and_startup_clean_only_manifest_targets(make_job: MakeJob, tmp_path: Path) -> None:
    directory = tmp_path / "data" / tablebase.DATA_DIRECTORY_NAME
    directory.mkdir(parents=True)
    stale = directory / (NAMES[0] + ".part")
    stale.write_bytes(b"unfinished")
    keep = (directory / "unrelated.part", directory / "KBvK.rtbw", directory / "KQQQQvK.rtbw")
    for path in keep:
        path.write_bytes(b"not from the five-piece job")
    job, client = make_job(lambda request, _: _real_bytes(request))
    assert not stale.exists()
    assert client.post(ENDPOINT).status_code == 202
    assert _finished(job).installed.rejected_files == ("KQQQQvK.rtbw",)
    stale.write_bytes(b"unfinished")
    assert isinstance(tablebase.installed_tables().probe(chess.Board(WIN)), tablebase.ExactResult)
    result = client.delete(ENDPOINT + "/files")
    assert result.status_code == 200
    assert result.json()["installed"]["files_on_disk"] == 0
    assert not any((directory / name).exists() for name in NAMES)
    assert not stale.exists()
    assert all(path.is_file() for path in keep)
    assert tablebase.installed_tables().coverage == {"KBvK"}
    assert json.loads((directory / "verified.json").read_text()) == {}


def test_stamp_saves_keep_files_verified_by_concurrent_writers(tmp_path: Path) -> None:
    manifest = tablebase.load_manifest()
    installed, first, second = (tmp_path / name for name in NAMES[:3])
    installed.write_bytes((SOURCE / installed.name).read_bytes())

    warmup = tablebase.VerificationStamps(tmp_path)
    download_stamps = tablebase.VerificationStamps(tmp_path)
    assert warmup.verify(installed, manifest[installed.name])

    first.write_bytes((SOURCE / first.name).read_bytes())
    download_stamps.record(first.stat(), manifest[first.name])
    download_stamps.save()
    warmup.keep({installed.name})
    warmup.save()
    assert json.loads((tmp_path / "verified.json").read_text()).keys() == {
        installed.name,
        first.name,
    }

    second.write_bytes((SOURCE / second.name).read_bytes())
    download_stamps.record(second.stat(), manifest[second.name])
    download_stamps.save()
    assert json.loads((tmp_path / "verified.json").read_text()).keys() == {
        installed.name,
        first.name,
        second.name,
    }


@pytest.mark.parametrize("change", ["mtime", "size", "pin"])
def test_stamps_skip_unchanged_files_and_recheck_changed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    name = NAMES[0]
    added = tmp_path / name
    added.write_bytes((SOURCE / name).read_bytes())
    tablebase.open_tables([tmp_path], stamp_directory=tmp_path).close()
    checked = []
    real_check = tablebase.file_matches

    def verify(
        path: Path, entry: tablebase.ManifestEntry, stop: threading.Event | None = None
    ) -> bool:
        checked.append(path.name)
        return real_check(path, entry, stop)

    monkeypatch.setattr(tablebase, "file_matches", verify)
    unchanged = tablebase.open_tables([tmp_path], stamp_directory=tmp_path)
    assert name in unchanged.verified and not checked
    unchanged.close()
    if change == "mtime":
        info = added.stat()
        os.utime(added, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    elif change == "size":
        added.write_bytes(b"truncated")
    else:
        entry = replace(tablebase.load_manifest()[name], sha256="0" * 64)
        monkeypatch.setattr(tablebase, "load_manifest", lambda: {name: entry})
    changed = tablebase.open_tables([tmp_path], stamp_directory=tmp_path)
    assert checked == [name]
    assert changed.rejected == (frozenset() if change == "mtime" else {name})
    changed.close()


def test_a_stopped_check_keeps_the_stamps_of_the_files_it_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = sorted(NAMES)[:2]
    for name in (first, second):
        (tmp_path / name).write_bytes((SOURCE / name).read_bytes())
    stop = threading.Event()
    read = []
    real_check = tablebase.file_matches

    def quit_after_the_first(
        path: Path, entry: tablebase.ManifestEntry, stop: threading.Event | None = None
    ) -> bool:
        read.append(path.name)
        matches = real_check(path, entry, stop)
        assert stop is not None
        stop.set()
        return matches

    with monkeypatch.context() as patched:
        patched.setattr(tablebase, "file_matches", quit_after_the_first)
        with pytest.raises(tablebase.CheckStopped):
            tablebase.open_tables([tmp_path], stamp_directory=tmp_path, stop=stop)
    assert read == [first, second]
    # The next start reads only the file the stopped check had not finished.
    read.clear()
    monkeypatch.setattr(
        tablebase,
        "file_matches",
        lambda path, entry, stop=None: read.append(path.name) or real_check(path, entry, stop),
    )
    reopened = tablebase.open_tables([tmp_path], stamp_directory=tmp_path)
    assert read == [second]
    assert reopened.verified == {first, second}
    reopened.close()


def test_browser_has_no_table_job_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SPOT64_SHELL_TOKEN", raising=False)
    monkeypatch.setenv("SPOT64_WEB_DIST", "/nonexistent-test-client")
    app = runpy.run_module("spot64.api.app")["app"]
    assert not {ENDPOINT, ENDPOINT + "/events", ENDPOINT + "/files"} & app.openapi()["paths"].keys()
    client = TestClient(app)
    for method, suffix in (
        ("GET", ""),
        ("POST", ""),
        ("DELETE", ""),
        ("GET", "/events"),
        ("DELETE", "/files"),
    ):
        assert client.request(method, ENDPOINT + suffix).status_code == 404


def test_all_desktop_table_routes_require_the_shell_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPOT64_SHELL_TOKEN", "fixture-shell-token")
    app = runpy.run_module("spot64.api.app")["app"]
    assert app.openapi()["paths"].keys() >= {ENDPOINT, ENDPOINT + "/events", ENDPOINT + "/files"}
    client = TestClient(app)
    for method, suffix in (
        ("GET", ""),
        ("POST", ""),
        ("DELETE", ""),
        ("GET", "/events"),
        ("DELETE", "/files"),
    ):
        assert client.request(method, ENDPOINT + suffix).status_code == 401
