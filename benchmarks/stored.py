"""Stored records are measurements: the benchmark tools never change a file that git tracks."""

from __future__ import annotations

import subprocess
from pathlib import Path


def refuse_stored(*paths: Path) -> None:
    """Stop when a file a tool would write or append to is tracked by git."""
    for path in paths:
        real = path.resolve()
        tracked = real.parent.is_dir() and (
            subprocess.run(
                ["git", "ls-files", "--error-unmatch", "--", real.name],
                cwd=real.parent,
                capture_output=True,
                check=False,
            ).returncode
            == 0
        )
        if tracked:
            raise SystemExit(f"{path} is a stored record (tracked by git). Work on a copy.")
