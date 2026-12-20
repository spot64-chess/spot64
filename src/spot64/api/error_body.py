"""The body of a refused request, for routes that publish their error responses."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """Why the request was refused."""

    detail: str


def error_responses(descriptions: dict[int, str]) -> dict[int | str, dict[str, Any]]:
    """``responses=`` for a route: each status with its description and error body."""
    return {
        status: {"model": ErrorDetail, "description": description}
        for status, description in descriptions.items()
    }
