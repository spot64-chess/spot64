"""Desktop endgame table progress and installation snapshots."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

TableDownloadStatus = Literal["idle", "running", "cancelling", "cancelled", "succeeded", "failed"]
TableDownloadErrorCode = Literal["endgame_table_files", "endgame_table_space"]


class TableInstallation(BaseModel):
    model_config = ConfigDict(frozen=True)

    complete: bool
    materials_covered: int
    materials_total: int
    covered_materials: tuple[str, ...]
    files_on_disk: int
    bytes_on_disk: int
    rejected_files: tuple[str, ...]


class TableDownloadState(BaseModel):
    model_config = ConfigDict(frozen=True)

    revision: int
    status: TableDownloadStatus
    files_done: int
    files_total: int
    bytes_done: int
    bytes_total: int
    bytes_per_second: float | None
    error: str | None
    error_code: TableDownloadErrorCode | None
    installed: TableInstallation
