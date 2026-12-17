"""Shell-token protected controls for the optional five-piece endgame tables."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.types import Receive, Scope, Send

from spot64.endgame_table_job import (
    TableDownloadJob,
    TableDownloadRunning,
    TableOperationError,
    TableSubscriptionLimit,
)
from spot64.endgame_table_state import TableDownloadState

router = APIRouter(
    prefix="/v1/app/endgame-tables",
    tags=["app"],
    responses={
        401: {"description": "Invalid or missing desktop shell token"},
        404: {"description": "The desktop table job is unavailable"},
    },
)
_MUTATION_ERRORS: dict[int | str, dict[str, str]] = {
    409: {"description": "A download is already running"},
    422: {"description": "The table files cannot be changed"},
}


def _job(request: Request) -> TableDownloadJob:
    job: TableDownloadJob | None = getattr(request.app.state, "endgame_table_job", None)
    if job is None:
        raise HTTPException(status_code=404, detail="Not found")
    return job


@router.get("")
def endgame_table_state(request: Request) -> TableDownloadState:
    return _job(request).state()


@router.get(
    "/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Newline-delimited table download snapshots",
            "content": {"application/x-ndjson": {"schema": {"type": "string"}}},
        },
        429: {"description": "Too many endgame table streams"},
    },
)
async def endgame_table_events(request: Request) -> StreamingResponse:
    job = _job(request)
    await run_in_threadpool(job.state)
    try:
        state, listener = job.subscribe()
    except TableSubscriptionLimit as error:
        raise HTTPException(status_code=429, detail="Too many endgame table streams") from error

    async def events() -> AsyncIterator[str]:
        current = state
        while True:
            yield current.model_dump_json() + "\n"
            if current.status not in {"running", "cancelling"}:
                return
            while (update := await listener.next_state()) is not None:
                if update.revision > current.revision:
                    current = update
                    break
            else:
                return

    class TableEventStream(StreamingResponse):
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            try:
                await super().__call__(scope, receive, send)
            finally:
                listener.close()

    return TableEventStream(
        events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )


@router.post(
    "",
    status_code=202,
    responses={
        **_MUTATION_ERRORS,
        202: {"description": "Download accepted; progress includes file and free-space checks"},
        422: {"description": "The download worker could not be started"},
    },
)
def start_endgame_table_download(request: Request) -> TableDownloadState:
    try:
        return _job(request).start()
    except TableDownloadRunning as error:
        raise HTTPException(
            status_code=409, detail="A table download is already running"
        ) from error
    except TableOperationError as error:
        raise HTTPException(
            status_code=422, detail={"code": error.code, "message": str(error)}
        ) from error


@router.delete("")
def cancel_endgame_table_download(request: Request) -> TableDownloadState:
    return _job(request).cancel()


@router.delete("/files", responses=_MUTATION_ERRORS)
def remove_endgame_table_files(request: Request) -> TableDownloadState:
    try:
        return _job(request).remove()
    except TableDownloadRunning as error:
        raise HTTPException(
            status_code=409, detail="Cancel the download before removing tables"
        ) from error
    except TableOperationError as error:
        raise HTTPException(
            status_code=422, detail={"code": error.code, "message": str(error)}
        ) from error
