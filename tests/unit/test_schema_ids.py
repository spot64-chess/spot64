"""Every published schema is named by one convention (``schemas/README.md``)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

SCHEMAS = {
    path.name.removesuffix(".schema.json"): json.loads(path.read_text(encoding="utf-8"))
    for path in (Path(__file__).parents[2] / "schemas").glob("*.schema.json")
}
# Records without a format version.
UNVERSIONED = {"events", "taxonomy"}


def constants(schema: Any, field: str) -> set[str | int]:
    """Every value the schema fixes ``field`` to, wherever it is a property."""
    if isinstance(schema, list):
        return set().union(*(constants(item, field) for item in schema))
    if not isinstance(schema, dict):
        return set()
    found = set().union(*(constants(item, field) for item in schema.values()))
    declared = schema.get("properties", {}).get(field, {})
    return found | {declared["const"]} if "const" in declared else found


def test_only_records_without_a_version_have_no_id() -> None:
    assert {name for name, schema in SCHEMAS.items() if "$id" not in schema} == UNVERSIONED


@pytest.mark.parametrize("name", sorted(SCHEMAS.keys() - UNVERSIONED))
def test_the_id_names_the_file_and_a_version(name: str) -> None:
    assert re.fullmatch(rf"urn:spot64:{name}:\d+(\.\d+)?", SCHEMAS[name]["$id"])


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("board-lines-facts", "schema_version"),
        ("concept-graph", "format"),
        ("fact-sheet", "schema_version"),
        ("lesson-pack", "format_version"),
        ("narrator-facts", "schema_version"),
        ("player-archive", "archive_version"),
        ("training-record", "format_version"),
    ],
)
def test_the_version_is_the_newest_one_the_schema_describes(name: str, field: str) -> None:
    versions = {int(str(value).rsplit("/", 1)[-1]) for value in constants(SCHEMAS[name], field)}
    assert SCHEMAS[name]["$id"] == f"urn:spot64:{name}:{max(versions)}"
