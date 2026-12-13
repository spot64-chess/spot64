"""The published OpenAPI schema and its committed client snapshot (#385)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.testclient import TestClient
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


class Picked(BaseModel):
    kept: int = 0
    dropped: int = 0


def _app() -> PublishedSchemaAPI:
    # Routes come from an included router, as every route of the real app does.
    router = APIRouter(prefix="/v1")

    @router.get("/sent")
    def sent() -> Sent:
        return Sent()

    @router.post("/body")
    def body(payload: Body) -> Shared:
        return payload.shared

    @router.get("/trimmed", response_model=Trimmed, response_model_exclude_none=True)
    def trimmed() -> Trimmed:
        return Trimmed()

    @router.get("/picked", response_model=Picked, response_model_exclude={"dropped"})
    def picked() -> Picked:
        return Picked()

    app = PublishedSchemaAPI()
    app.include_router(router)
    return app


def _schemas() -> dict[str, Any]:
    schemas: dict[str, Any] = _app().openapi()["components"]["schemas"]
    return schemas


def test_response_fields_with_defaults_are_required() -> None:
    assert _schemas()["Sent"]["required"] == ["count", "note", "tags"]


def test_request_and_partial_response_schemas_keep_optional_fields() -> None:
    schemas = _schemas()
    assert schemas["Body"]["required"] == ["shared"]
    # Shared is a request field and a response: a request may leave it out.
    assert "required" not in schemas["Shared"]
    # Routes that drop None values or named fields can leave them out.
    assert "required" not in schemas["Trimmed"]
    assert "required" not in schemas["Picked"]


def test_every_required_response_field_is_sent() -> None:
    app = _app()
    schemas = app.openapi()["components"]["schemas"]
    client = TestClient(app)
    for path, name in (("/v1/sent", "Sent"), ("/v1/trimmed", "Trimmed"), ("/v1/picked", "Picked")):
        sent = client.get(path).json()
        assert set(schemas[name].get("required", [])) <= set(sent), path


def test_committed_snapshot_matches_the_server() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/export_openapi.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
