"""The data exchange routes' published contract, as the generated web client reads it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from spot64.api.player_archive import ARCHIVE_SECTIONS, ENVELOPE_FIELDS, NOTICE_FIELD

SNAPSHOT = Path(__file__).resolve().parents[2] / "apps/spot64-web/src/api/openapi.json"


def _schema() -> dict[str, Any]:
    schema: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return schema


def test_the_import_documents_every_section_of_this_version_as_required() -> None:
    schema = _schema()
    body = schema["paths"]["/v1/imports"]["post"]["requestBody"]
    assert body["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlayerArchive"
    }
    archive = schema["components"]["schemas"]["PlayerArchive"]
    expected = {*ENVELOPE_FIELDS, NOTICE_FIELD, *ARCHIVE_SECTIONS}
    assert set(archive["required"]) == set(archive["properties"]) == expected
