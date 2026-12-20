"""The published OpenAPI schema and its committed client snapshot (#385)."""

from __future__ import annotations

import json
import subprocess
import sys
from enum import StrEnum
from pathlib import Path
from typing import Any, get_args

import pytest
from chess_lesson_spec.models import VisualizationType
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, create_model

from spot64.api.openapi import PublishedSchemaAPI, hand_read_body

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "apps/spot64-web/src/api/openapi.json"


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


class Kind(StrEnum):
    A = "a"
    B = "b"


class Inner(BaseModel):
    kind: Kind


class HandRead(BaseModel):
    inner: Inner
    note: str | None = None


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

    @router.put("/hand-read", openapi_extra=hand_read_body(HandRead))
    def hand_read() -> Shared:
        return Shared()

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


def _references(node: object) -> list[str]:
    if isinstance(node, dict):
        own = [node["$ref"]] if "$ref" in node else []
        return own + [ref for value in node.values() for ref in _references(value)]
    if isinstance(node, list):
        return [ref for value in node for ref in _references(value)]
    return []


def _keys(node: object) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {key for value in node.values() for key in _keys(value)}
    if isinstance(node, list):
        return {key for value in node for key in _keys(value)}
    return set()


def _assert_self_contained(schema: dict[str, Any]) -> None:
    names = set(schema["components"]["schemas"])
    for ref in _references(schema):
        assert ref.removeprefix("#/components/schemas/") in names, ref
    assert not {"$defs", "x-spot64-body-schemas"} & _keys(schema)


def test_a_hand_read_body_is_published_through_components() -> None:
    schema = _app().openapi()
    body = schema["paths"]["/v1/hand-read"]["put"]["requestBody"]
    assert body["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/HandRead"
    }
    schemas = schema["components"]["schemas"]
    assert schemas["HandRead"]["required"] == ["inner"]
    assert schemas["Inner"]["properties"]["kind"] == {"$ref": "#/components/schemas/Kind"}
    assert schemas["Kind"]["enum"] == ["a", "b"]
    _assert_self_contained(schema)


def test_a_failed_schema_is_never_cached() -> None:
    # Two different models with one name, as two modules might each declare one.
    left = create_model("LeftBody", clash=(create_model("Clash", left=(int, ...)), ...))
    right = create_model("RightBody", clash=(create_model("Clash", right=(int, ...)), ...))
    router = APIRouter()

    @router.put("/left", openapi_extra=hand_read_body(left))
    def left_route() -> None:
        return None

    @router.put("/right", openapi_extra=hand_read_body(right))
    def right_route() -> None:
        return None

    app = PublishedSchemaAPI()
    app.include_router(router)
    for _ in range(2):
        with pytest.raises(ValueError, match="both named Clash"):
            app.openapi()
    assert app.openapi_schema is None


def test_every_board_mark_field_lists_each_command_and_its_fields() -> None:
    (union, *_) = get_args(VisualizationType)
    variants = {model.model_fields["command"].default: model for model in get_args(union)}
    schemas = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["components"]["schemas"]
    fields = {
        name: schema["properties"]["visualizations"]["items"]
        for name, schema in schemas.items()
        if "visualizations" in schema.get("properties", {})
    }
    # Hints, insights and puzzle feedback, as well as lesson specifications.
    assert {"HintCandidate", "PositionInsight", "PuzzleMoveExplanationRead"} <= set(fields)
    for name, items in fields.items():
        mapping = items["discriminator"]["mapping"]
        assert items["discriminator"]["propertyName"] == "command", name
        assert set(mapping) == set(variants), name
        for command, reference in mapping.items():
            variant = schemas[reference.removeprefix("#/components/schemas/")]
            assert set(variant["required"]) == {
                field
                for field, info in variants[command].model_fields.items()
                if info.is_required()
            } | {"command"}, (name, command)


def test_every_reference_in_the_published_schema_resolves() -> None:
    _assert_self_contained(json.loads(SNAPSHOT.read_text(encoding="utf-8")))


def test_committed_snapshot_matches_the_server() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/export_openapi.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
