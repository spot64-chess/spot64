import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("previously_enabled", [False, True])
def test_client_reports_control_is_off(tmp_path: Path, previously_enabled: bool) -> None:
    if previously_enabled:
        (tmp_path / "control.json").write_text("", encoding="utf-8")
    client = Path(__file__).resolve().parents[2] / "scripts/desktop-control.py"
    result = subprocess.run(
        [sys.executable, str(client), str(tmp_path), "status"], capture_output=True, text=True
    )
    assert result.returncode == 1
    assert result.stderr.strip() == "Control is off"
