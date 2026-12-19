"""Strict record checks shared by Spot64's player data files.

The player archive (``spot64.api.player_archive``) and the training record
(``spot64.learning.training_record``) are JSON objects of sections. Each section
holds rows of one table model, written with every field, where ``null`` means not
recorded. Reading a file refuses an unknown or missing field and a value of the
wrong JSON type, such as a number written as text, before anything is written.
Each file's published schema is generated from the same models.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from sqlmodel import SQLModel


class ExchangeRefused(ValueError):
    """A file this version of Spot64 does not read, with the reason."""


@dataclass(frozen=True)
class RecordSection:
    """One record type in a file: one record, an optional one, or a list."""

    model: type[SQLModel]
    shape: Literal["one", "optional", "many"]
    # Shared catalogue rows the player's records name, carried so the file is
    # closed; import never changes the installed catalogue.
    reference: bool = False


# The database stores a whole number in 64 bits; a larger one is refused, not stored.
_INT64 = Annotated[int, Field(ge=-(2**63), le=2**63 - 1)]


def _bounded(annotation: Any) -> Any:
    """The annotation with each whole-number column bounded to 64 bits."""
    if annotation is int:
        return _INT64
    if get_origin(annotation) in (Union, UnionType):
        members = tuple(_bounded(member) for member in get_args(annotation))
        return Union[members]  # noqa: UP007 - built from a runtime tuple of members
    return annotation


@cache
def strict_record(model: type[SQLModel]) -> type[BaseModel]:
    """The record's fields and types, checked strictly.

    Table models do not validate on their own, so a plain model with the same field
    types does it; the table model then validates values as before. A whole number a
    column cannot hold is refused like any other value of the wrong type.
    """
    fields: dict[str, Any] = {
        name: (_bounded(field.annotation), ...) for name, field in model.model_fields.items()
    }
    return create_model(
        f"Strict{model.__name__}",
        __config__=ConfigDict(extra="forbid", strict=True),
        **fields,
    )


def check_record(
    name: str, section: RecordSection, record: object, refused: type[ExchangeRefused]
) -> BaseModel:
    """Refuse a record with an unknown or missing field or a wrong JSON type."""
    if not isinstance(record, dict):
        raise refused(f"{name} must hold records")
    fields = section.model.model_fields
    if unknown := sorted(set(record) - set(fields)):
        raise refused(f"unknown field {unknown[0]} in {name}")
    if missing := [field for field in fields if field not in record]:
        raise refused(f"missing field {missing[0]} in {name}")
    try:
        # JSON rules, strictly: a number written as text, or a number where
        # true/false belongs, is refused rather than converted.
        return strict_record(section.model).model_validate_json(json.dumps(record))
    except ValidationError as error:
        location = error.errors()[0]["loc"]
        field = location[0] if location else "record"
        raise refused(f"malformed field {field} in {name}") from error


def check_section(
    name: str, section: RecordSection, value: object, refused: type[ExchangeRefused]
) -> list[BaseModel]:
    """Check a section by its shape; return its records, checked."""
    if section.shape == "many":
        if not isinstance(value, list):
            raise refused(f"{name} must be a list")
        return [check_record(name, section, record, refused) for record in value]
    if value is None and section.shape == "optional":
        return []
    return [check_record(name, section, value, refused)]


def section_type(section: RecordSection) -> Any:
    record: Any = section.model
    if section.shape == "one":
        return record
    if section.shape == "optional":
        return record | None
    return list[record]


def close_record_definitions(schema: dict[str, Any], sections: Iterable[RecordSection]) -> None:
    """Every field of every record is written, and no other; null means not recorded."""
    records = {section.model.__name__ for section in sections}
    for name, definition in schema["$defs"].items():
        if name in records:
            definition["required"] = list(definition["properties"])
            definition["additionalProperties"] = False


def schema_digest(schema: dict[str, Any]) -> str:
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_schema(schema: dict[str, Any], path: Path) -> None:
    path.write_text(
        json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
