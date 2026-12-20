"""Read a file sent as a JSON request body, bounded before it is parsed (guardrail 19)."""

from __future__ import annotations

import json
from json import JSONDecodeError
from typing import Any

from fastapi import HTTPException, Request

_MIB = 1024 * 1024


def _size(limit: int) -> str:
    return f"{limit // _MIB} MiB" if limit % _MIB == 0 else f"{limit} bytes"


async def read_bounded_json(request: Request, what: str, limit: int) -> dict[str, Any]:
    """The request body as a JSON object, refused with 413 past ``limit`` bytes.

    A declared length past the limit is refused before anything is read; otherwise the
    body is refused as soon as it passes the limit.
    """
    refused = HTTPException(status_code=413, detail=f"{what} exceeds the limit of {_size(limit)}")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdecimal() and int(declared) > limit:
        raise refused
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > limit - len(body):
            raise refused
        body.extend(chunk)
    try:
        document = json.loads(body)
    except (JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail=f"Invalid {what}: not JSON") from error
    except (ValueError, RecursionError) as error:
        # A number past Python's digit limit, or nesting past its recursion limit.
        raise HTTPException(
            status_code=400, detail=f"Invalid {what}: a number or nesting too large to read"
        ) from error
    if not isinstance(document, dict):
        raise HTTPException(status_code=400, detail=f"Invalid {what}: not a JSON object")
    return document
