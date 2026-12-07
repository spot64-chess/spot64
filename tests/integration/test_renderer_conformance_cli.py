from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
REFERENCE = ROOT / "packages/chess-lesson-spec/examples/reference-renderer"
BROKEN = Path(__file__).parents[1] / "fixtures" / "broken_renderer_stub"


def test_reference_renderer_conforms() -> None:
    result = _run_renderer(REFERENCE, "board")

    assert result.returncode == 0
    assert result.stdout.startswith("Conformance passed: LessonSpec 1.0, board profile, ")
    assert result.stderr == ""


def test_broken_renderer_is_nonconformant() -> None:
    result = _run_renderer(BROKEN, "core")

    assert result.returncode == 1
    assert "FAIL refuses invalid/unknown_command.json (step 1): " in result.stdout
    assert "Conformance failed: LessonSpec 1.0, core profile" in result.stdout


def _run_renderer(renderer: Path, profile: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["spot64-conformance", "run", "--renderer", str(renderer), "--profile", profile],
        check=False,
        capture_output=True,
        text=True,
    )
