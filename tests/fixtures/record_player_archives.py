"""Record player archives written by the code of released Spot64 versions.

Run from the repository root with:
    uv run python tests/fixtures/record_player_archives.py [RELEASE ...]

For each release (default: all of ``RELEASES``) it checks out the release tag in a
temporary worktree, and runs that release's own lifecycle tests in its own locked
environment with the ``player_archive_capture`` plugin. The plugin saves the first
archive each test run exports, so every archive is written by the release's own
code, from data the release's own tests seed. The files go to
``tests/fixtures/player_archives/<release>/<test file>.json``; tests never run the
old releases.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/player_archives"
PLUGIN = Path(__file__).with_name("player_archive_capture.py")
REGENERATE = "uv run python tests/fixtures/record_player_archives.py"

# 0.1.0, 0.2.0 and 0.3.0 write version 0 (no `archive_version`): the first release,
# the first Stable and the latest Stable. Lesson opportunities gained their
# explanation fields in three steps: 0.3.2 writes only `explanation_digest`, 0.3.4
# all but `explanation_sentence_proofs`, 0.3.5 all five. 0.3.5 is the last version
# 0, 0.3.8 the last version 1, 0.3.9 the first version 2, 0.3.11 the last version 3 and
# 0.3.16 a version 5.
RELEASES = (
    "0.1.0",
    "0.2.0",
    "0.3.0",
    "0.3.2",
    "0.3.4",
    "0.3.5",
    "0.3.8",
    "0.3.9",
    "0.3.11",
    "0.3.16",
)
# Between them these fill every archive section; a test file a release does not
# have is skipped for that release.
TESTS = (
    "tests/integration/test_data_lifecycle_completeness.py::"
    "test_complete_lifecycle_roundtrip_has_no_player_residual_rows",
    "tests/integration/test_habit_archive.py",
    "tests/integration/test_habit_evidence_archive.py",
    "tests/integration/test_play_clock_lifecycle.py",
    "tests/integration/test_credit_lifecycle.py",
    "tests/integration/test_repertoire.py",
    "tests/integration/test_checkpoint_progress_lifecycle.py",
)


def _git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _run_release_test(checkout: Path, plugins: Path, test: str, capture: Path) -> list[str]:
    """Run a release's test in its own environment; the names of the tests that failed.

    The plugin writes the first exported archive to ``capture`` as soon as it is exported,
    so a test that fails later, on what the old release made of it, still leaves one.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"VIRTUAL_ENV", "PYTHONPATH"} and not key.startswith("SPOT64_")
    }
    env |= {"PYTHONPATH": str(plugins), "SPOT64_ARCHIVE_FIXTURE": str(capture)}
    options = ["-q", "-rfE", "-p", "no:cacheprovider", "-p", PLUGIN.stem]
    run = subprocess.run(
        ["uv", "run", "--frozen", "--quiet", "pytest", *options, test],
        cwd=checkout,
        env=env,
        check=False,
        stdout=subprocess.PIPE,
        text=True,
    )
    # 1 means that tests ran and some failed; anything else says nothing about the archive.
    if run.returncode not in {0, 1}:
        raise RuntimeError(f"pytest {test} stopped with exit code {run.returncode}:\n{run.stdout}")
    return re.findall(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$", run.stdout, re.MULTILINE)


def record_release(release: str) -> list[Path]:
    tag = f"v{release}"
    commit = _git("rev-parse", f"{tag}^{{commit}}")
    target = FIXTURES / release
    with tempfile.TemporaryDirectory(prefix=f"spot64-archive-{release}-") as scratch:
        checkout = Path(scratch) / "checkout"
        plugins = Path(scratch) / "plugins"
        plugins.mkdir()
        # The committed files are replaced only once every test file has recorded.
        staged = Path(scratch) / "archives"
        staged.mkdir()
        shutil.copy(PLUGIN, plugins / PLUGIN.name)
        _git("worktree", "add", "--detach", str(checkout), commit)
        try:
            for test in TESTS:
                test_file = test.split("::", 1)[0]
                if not (checkout / test_file).exists():
                    continue
                capture = Path(scratch) / "capture.json"
                capture.unlink(missing_ok=True)
                failed = _run_release_test(checkout, plugins, test, capture)
                if not capture.exists():
                    raise RuntimeError(
                        f"{tag} {test} exported no player archive"
                        + "".join(f"\n  failed: {name}" for name in failed)
                    )
                record = json.loads(capture.read_text(encoding="utf-8"))
                for name in failed:
                    kept = f"kept the archive {record['test']} exported"
                    print(f"{tag} {name} failed; {kept}", file=sys.stderr)
                fixture = staged / f"{Path(test_file).stem}.json"
                fixture.write_text(
                    json.dumps(
                        {"release": release, "commit": commit, **record},
                        indent=1,
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                    + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
        finally:
            _git("worktree", "remove", "--force", str(checkout))
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(staged, target)
    return sorted(target.iterdir())


def main(releases: list[str]) -> None:
    for release in releases or RELEASES:
        for fixture in record_release(release):
            print(fixture.relative_to(ROOT))


if __name__ == "__main__":
    main(sys.argv[1:])
