"""The published OpenAPI schema and its committed client snapshot (#385)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from spot64.api.openapi import PublishedSchemaAPI

ROOT = Path(__file__).resolve().parents[2]


class Sent(BaseModel):
    count: int = 0
    note: str | None = None
    tags: list[str] = Field(default_factory=list)


class Shared(BaseModel):
    seconds: int = 0


class Body(BaseModel):
    limit: int = 10
    shared: Shared


class Trimmed(BaseModel):
    label: str | None = None


def _schemas() -> dict[str, Any]:
    app = PublishedSchemaAPI()

    @app.get("/sent")
    def sent() -> Sent:
        return Sent()

    @app.post("/body")
    def body(payload: Body) -> Shared:
        return payload.shared

    @app.get("/trimmed", response_model=Trimmed, response_model_exclude_none=True)
    def trimmed() -> Trimmed:
        return Trimmed()

    schemas: dict[str, Any] = app.openapi()["components"]["schemas"]
    return schemas


def test_response_fields_with_defaults_are_required() -> None:
    assert _schemas()["Sent"]["required"] == ["count", "note", "tags"]


def test_request_and_partial_response_schemas_keep_optional_fields() -> None:
    schemas = _schemas()
    assert schemas["Body"]["required"] == ["shared"]
    # Shared is a request field and a response: a request may leave it out.
    assert "required" not in schemas["Shared"]
    # A route that drops None values can leave the field out of a response.
    assert "required" not in schemas["Trimmed"]


def test_committed_snapshot_matches_the_server() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/export_openapi.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
