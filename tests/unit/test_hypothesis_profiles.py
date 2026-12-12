"""Collecting generated-input checks leaves unrelated tests' profile alone."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize(
    "profile_args", [(), ("--hypothesis-profile=default",)], ids=["implicit", "explicit"]
)
def test_property_collection_does_not_override_profile(
    tmp_path: Path, profile_args: tuple[str, ...]
) -> None:
    # Collect from the parent so the property conftest is discovered after
    # Hypothesis processes its command-line options.
    for directory in (Path("tests"), Path("tests/property")):
        destination = tmp_path / directory
        destination.mkdir()
        for source in (ROOT / directory).glob("*.py"):
            if not source.name.startswith("test_") or source.name == "test_mastery_monotonicity.py":
                shutil.copyfile(source, destination / source.name)

    unit = tmp_path / "tests/unit"
    unit.mkdir()
    probe = unit / "test_unrelated_profile.py"
    probe.write_text(
        "from hypothesis import settings\n"
        "\n"
        "def test_unrelated_profile():\n"
        "    assert settings.get_current_profile_name() == 'default'\n",
        encoding="utf-8",
    )
    # Use a clean child environment so Hypothesis starts in its local default
    # profile even on CI, and developer pytest options cannot select a profile.
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot") if key in os.environ}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--disable-plugin-autoload",
            "-p",
            "hypothesispytest",
            "-p",
            "xdist",
            "-p",
            "no:cacheprovider",
            "-n",
            "1",
            *profile_args,
            "tests",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout
