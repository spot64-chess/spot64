from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
from sqlmodel import Session

import spot64.api.app as app_module
from spot64.providers.engine import tablebase


@pytest.mark.asyncio
async def test_quitting_does_not_wait_for_files_placed_by_hand_to_be_checked(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    placed = tmp_path / tablebase.DATA_DIRECTORY_NAME
    placed.mkdir()
    entry = next(e for e in tablebase.load_manifest().values() if e.set == "download")
    (placed / entry.name).write_bytes(b"placed by hand")
    monkeypatch.setenv("SPOT64_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SPOT64_ENGINE_POOL_ENABLED", "0")
    monkeypatch.setattr(app_module, "shell_token", None)
    monkeypatch.setattr(tablebase, "_tables", None)
    reading = threading.Event()
    file_matches = tablebase.file_matches

    def slow_disk(
        path: Path, entry: tablebase.ManifestEntry, stop: threading.Event | None = None
    ) -> bool:
        if path.parent != placed:
            return file_matches(path, entry, stop)
        reading.set()
        assert stop is not None
        if not stop.wait(20):
            return False
        raise tablebase.CheckStopped

    monkeypatch.setattr(tablebase, "file_matches", slow_disk)
    async with asyncio.timeout(10):
        async with app_module.lifespan(app_module.app):
            assert await asyncio.to_thread(reading.wait, 5)
    # The unfinished check left nothing behind: the next use checks the files again.
    assert tablebase._tables is None
