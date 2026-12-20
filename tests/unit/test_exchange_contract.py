"""The data exchange routes' published contract, as the generated web client reads it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from spot64.api.player_archive import ARCHIVE_SECTIONS, ENVELOPE_FIELDS, NOTICE_FIELD
from spot64.learning.foreign_reviews import ReviewLogRow

SNAPSHOT = Path(__file__).resolve().parents[2] / "apps/spot64-web/src/api/openapi.json"


def _schema() -> dict[str, Any]:
    schema: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return schema


def test_the_export_and_import_document_one_archive_with_every_section_required() -> None:
    schema = _schema()
    body = schema["paths"]["/v1/imports"]["post"]["requestBody"]
    exported = schema["paths"]["/v1/exports"]["post"]["responses"]["200"]
    reference = {"$ref": "#/components/schemas/PlayerArchive"}
    # A typed client can send an export back to import as it is.
    assert body["content"]["application/json"]["schema"] == reference
    assert exported["content"]["application/json"]["schema"] == reference
    archive = schema["components"]["schemas"]["PlayerArchive"]
    expected = {*ENVELOPE_FIELDS, NOTICE_FIELD, *ARCHIVE_SECTIONS}
    assert set(archive["required"]) == set(archive["properties"]) == expected


@pytest.mark.parametrize(
    ("path", "refusals"),
    [
        ("/v1/imports", {"400", "401", "403", "409", "413"}),
        ("/v1/players/{player_id}/training-record", {"400", "401", "403", "404", "409", "413"}),
        (
            "/v1/players/{player_id}/training-record/foreign-review-log",
            {"400", "401", "403", "404", "413"},
        ),
    ],
)
def test_each_exchange_route_publishes_every_refusal_with_its_body(
    path: str, refusals: set[str]
) -> None:
    responses = _schema()["paths"][path]["post"]["responses"]
    # FastAPI lists 422 for every route with parameters.
    assert set(responses) - {"200", "422"} == refusals
    for status in refusals:
        assert responses[status]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorDetail"
        }, status


def test_the_review_log_row_names_its_nine_fields() -> None:
    schemas = _schema()["components"]["schemas"]
    rows = schemas["ReviewLogUpload"]["properties"]["review_log"]["items"]
    assert rows == {"$ref": "#/components/schemas/ReviewLogRow"}
    row = schemas["ReviewLogRow"]
    fields = {field.alias or name for name, field in ReviewLogRow.model_fields.items()}
    assert set(row["required"]) == set(row["properties"]) == fields
    assert len(fields) == 9
