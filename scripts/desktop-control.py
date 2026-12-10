"""Drive a debug build of the desktop app (docs/desktop-control.md).

python scripts/desktop-control.py DATA_DIR status
python scripts/desktop-control.py DATA_DIR open path=/analysis
python scripts/desktop-control.py DATA_DIR move from=e2 to=e4
"""

from __future__ import annotations

import json
import socket
import sys
from pathlib import Path
from typing import Any


def call(data_dir: Path, action: str, **fields: Any) -> dict[str, Any]:
    try:
        text = (data_dir / "control.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit("Control is off") from None
    if not text:
        raise SystemExit("Control is off")
    control = json.loads(text)
    with socket.create_connection(("127.0.0.1", control["port"]), timeout=30) as connection:
        request = {"key": control["key"], "do": action, **fields}
        connection.sendall(json.dumps(request).encode() + b"\n")
        with connection.makefile(encoding="utf-8") as answer:
            return dict(json.loads(answer.readline()))


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    fields: dict[str, Any] = dict(item.split("=", 1) for item in argv[2:])
    for name in ("width", "height"):
        if name in fields:
            fields[name] = float(fields[name])
    answer = call(Path(argv[0]), argv[1], **fields)
    print(json.dumps(answer, indent=1, ensure_ascii=False))
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
