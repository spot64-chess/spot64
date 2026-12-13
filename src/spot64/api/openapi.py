"""The published OpenAPI schema, with response fields that are always sent marked required.

Pydantic lists a response field that has a default (including ``None`` or a
default factory) as optional, although the server always sends it. Generated
client types would then make it optional too.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute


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
    return {
        (route.path_format, method.lower())
        for route in app.routes
        if isinstance(route, APIRoute)
        and (
            route.response_model_exclude_none
            or route.response_model_exclude_unset
            or route.response_model_exclude_defaults
        )
        for method in route.methods or ()
    }


class PublishedSchemaAPI(FastAPI):
    """Serves and exports the schema with always-sent response fields required."""

    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is not None:
            return self.openapi_schema
        schema = super().openapi()
        require_response_fields(schema, _partial_operations(self))
        return schema
