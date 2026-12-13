"""The published OpenAPI schema, with response fields that are always sent marked required.

Pydantic lists a response field that has a default (including ``None`` or a
default factory) as optional, although the server always sends it. Generated
client types would then make it optional too.

Routes that read their JSON body themselves publish it with ``hand_read_body``,
so it appears in the components like a declared body.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

_COMPONENT = "#/components/schemas/{model}"
# Carries a hand-read body's schemas from its operation to the components.
_BODY_SCHEMAS = "x-spot64-body-schemas"


def hand_read_body(model: type[BaseModel]) -> dict[str, Any]:
    """``openapi_extra`` for a route that reads and validates its JSON body itself.

    The body is published as a declared one would be: a reference to a component
    schema, with every model it uses added to the components.
    """
    references, definitions = models_json_schema([(model, "validation")], ref_template=_COMPONENT)
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": references[(model, "validation")]}},
        },
        _BODY_SCHEMAS: definitions["$defs"],
    }


def _publish_body_schemas(schema: dict[str, Any]) -> None:
    components: dict[str, Any] = schema.setdefault("components", {}).setdefault("schemas", {})
    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            for name, definition in operation.pop(_BODY_SCHEMAS, {}).items():
                if components.setdefault(name, definition) != definition:
                    raise ValueError(f"Two different schemas are both named {name}")


def _references(node: object, schemas: dict[str, Any], found: set[str]) -> set[str]:
    """Every component schema ``node`` refers to, directly or through other schemas."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            name = ref.rsplit("/", 1)[1]
            if name not in found:
                found.add(name)
                _references(schemas[name], schemas, found)
        for value in node.values():
            _references(value, schemas, found)
    elif isinstance(node, list):
        for value in node:
            _references(value, schemas, found)
    return found


def require_response_fields(
    schema: dict[str, Any], partial: Iterable[tuple[str, str]] = ()
) -> None:
    """Mark every field required in schemas only responses use.

    Response models are Pydantic models and dataclasses, which send every field
    the schema lists. A schema a request also uses keeps its optional fields. So
    does one that a ``partial`` operation (path, method) can send with fields
    left out.
    """
    schemas: dict[str, Any] = schema.get("components", {}).get("schemas", {})
    skipped = set(partial)
    requests: set[str] = set()
    responses: set[str] = set()
    omitted: set[str] = set()
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            _references(operation.get("requestBody", {}), schemas, requests)
            _references(operation.get("parameters", []), schemas, requests)
            sent = {
                code: response
                for code, response in operation.get("responses", {}).items()
                if code.startswith("2")
            }
            target = omitted if (path, method) in skipped else responses
            _references(sent, schemas, target)
    for name in sorted(responses - requests - omitted):
        properties: dict[str, Any] = schemas[name].get("properties", {})
        if properties:
            schemas[name]["required"] = list(properties)


def _partial_operations(app: FastAPI) -> set[tuple[str, str]]:
    """Operations whose responses can leave out fields the schema lists."""
    # Included routers are wrapped in app.routes; FastAPI's own schema
    # generation reads their routes through the same contexts.
    return {
        (context.path_format, method.lower())
        for context in iter_route_contexts(app.routes)
        if isinstance(context.original_route, APIRoute)
        and context.path_format is not None
        and (
            context.response_model_exclude_none
            or context.response_model_exclude_unset
            or context.response_model_exclude_defaults
            or context.response_model_include is not None
            or context.response_model_exclude is not None
        )
        for method in context.methods or ()
    }


class PublishedSchemaAPI(FastAPI):
    """Serves and exports the schema with always-sent response fields required."""

    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is not None:
            return self.openapi_schema
        schema = super().openapi()
        # FastAPI caches the schema before this processing; a failure must not leave it cached.
        self.openapi_schema = None
        _publish_body_schemas(schema)
        require_response_fields(schema, _partial_operations(self))
        self.openapi_schema = schema
        return schema
