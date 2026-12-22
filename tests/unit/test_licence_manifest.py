"""Every bundled asset has one row in docs/licence-manifest.md, and every row has an asset."""

from __future__ import annotations

import importlib.util
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "docs/licence-manifest.md"
# Folders whose files the builds copy into the installers and the Docker image.
BUNDLED = (
    ROOT / "apps/spot64-web/public",
    ROOT / "apps/spot64-web/src/assets",
    ROOT / "apps/spot64-desktop/src-tauri/icons",
    ROOT / "src/spot64",
)
# The program itself, which the Software section covers, and its build leftovers.
CODE = {".py", ".pyc", ".typed", ".mako"}
CODE_SPAN = re.compile(r"`([^`]+)`")
LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")


def _tables() -> list[tuple[str, list[dict[str, str]]]]:
    """Each table's first column name and its rows, keyed by column name."""
    tables = []
    for block in re.findall(r"(?:^\|.*\n)+", MANIFEST.read_text(encoding="utf-8"), re.MULTILINE):
        header, _, *rows = (
            [cell.strip() for cell in line.strip("|").split("|")] for line in block.splitlines()
        )
        tables.append((header[0], [dict(zip(header, row, strict=True)) for row in rows]))
    return tables


def _rows(first_column: str) -> list[dict[str, str]]:
    return [row for name, rows in _tables() if name == first_column for row in rows]


def _bundled_files() -> set[str]:
    return {
        file.relative_to(ROOT).as_posix()
        for folder in BUNDLED
        for file in folder.rglob("*")
        if file.is_file() and file.suffix not in CODE and not file.name.startswith(".")
    }


def _listed_files() -> tuple[Counter[str], list[str]]:
    """How many rows list each file, and the patterns that match nothing."""
    listed: Counter[str] = Counter()
    unmatched = []
    for row in _rows("Files"):
        matches = set()
        for pattern in CODE_SPAN.findall(row["Files"]):
            files = {file.relative_to(ROOT).as_posix() for file in ROOT.glob(pattern)}
            if not files:
                unmatched.append(pattern)
            matches |= files
        listed.update(matches)
    return listed, unmatched


def test_every_bundled_file_has_one_row_and_every_row_has_a_file() -> None:
    bundled = _bundled_files()
    assert "apps/spot64-web/public/pieces/firi/wK.svg" in bundled
    listed, unmatched = _listed_files()
    missing = sorted(bundled - listed.keys())
    assert not missing, "\n".join(["no row in docs/licence-manifest.md:", *missing])
    assert not unmatched, "\n".join(["docs/licence-manifest.md lists no such file:", *unmatched])
    repeated = [file for file, rows in sorted(listed.items()) if rows > 1]
    assert not repeated, "\n".join(["more than one row in docs/licence-manifest.md:", *repeated])


def test_every_bundled_engine_has_a_row() -> None:
    spec = importlib.util.spec_from_file_location("build_server", ROOT / "scripts/build-server.py")
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    programs = [CODE_SPAN.findall(row["Program"]) for row in _rows("Program")]
    assert programs == [[engine] for engine in builder.ENGINE_FILES]


def test_no_asset_is_limited_to_non_commercial_use() -> None:
    limited = [row for _, rows in _tables() for row in rows if re.search(r"\bNC\b", row["Licence"])]
    assert not limited


def test_every_row_names_a_licence_a_duty_and_a_text_that_exists() -> None:
    rows = [row for _, rows in _tables() for row in rows]
    assert len(rows) > 30
    for row in rows:
        assert row["Licence"] and row["What you must do"], row
        texts = LINK.findall(row["Full text"])
        assert texts, row
        assert [text for text in texts if not (MANIFEST.parent / text).is_file()] == [], row
