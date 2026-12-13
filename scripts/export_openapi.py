"""Write the server's OpenAPI schema to the web client's snapshot.

Run from the repository root after changing an API model or route:

    uv run python scripts/export_openapi.py
    pnpm --dir apps/spot64-web run gen:api

The snapshot describes the desktop app's API, which adds the puzzle import
routes to the web server's. ``--check`` exits 1 when the snapshot is stale.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parents[1] / "apps/spot64-web/src/api/openapi.json"


def render() -> str:
    # The desktop routes are mounted only when the shell passes its token.
    os.environ.setdefault("SPOT64_SHELL_TOKEN", "openapi-export")
    from spot64.api.app import app

    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if argv == ["--check"]:
        if SNAPSHOT.read_text(encoding="utf-8") != text:
            print(f"{SNAPSHOT} is stale: run uv run python scripts/export_openapi.py")
            return 1
        return 0
    if argv:
        print("usage: export_openapi.py [--check]", file=sys.stderr)
        return 2
    SNAPSHOT.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
