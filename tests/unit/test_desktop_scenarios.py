"""scripts/desktop-scenarios.py against a fake debug app that speaks the control protocol."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
PNG = b"\x89PNG\r\n\x1a\n"
BUILD = "b4e9a4fc7171a3598807f52e61c8c6c8151d6df1"

# A stand-in for a debug build with control on: same file, protocol and answers.
FAKE_APP = r"""
import json, os, socket, sys
from pathlib import Path

data = Path(os.environ["SPOT64_DATA_DIR"])
data.mkdir(parents=True, exist_ok=True)
if os.environ.get("FAKE_WEBKIT") == "1":
    # Like a macOS debug build: a WebKit store outside the data folder (main.rs).
    import hashlib
    digest = hashlib.sha256(os.fsencode(data.resolve())).hexdigest()
    uuid = "-".join(digest[a:b] for a, b in ((0, 8), (8, 12), (12, 16), (16, 20), (20, 32)))
    name = Path(os.environ["FAKE_EXECUTABLE"]).name
    store = Path.home() / "Library" / "WebKit" / name / "WebsiteDataStore" / uuid
    store.mkdir(parents=True)
    (store / "LocalStorage").write_text("player")
if os.environ.get("FAKE_PID_FILE"):
    Path(os.environ["FAKE_PID_FILE"]).write_text(f"{os.getpid()} {data}")
accept_illegal = os.environ.get("FAKE_ACCEPT_ILLEGAL") == "1"
no_board = os.environ.get("FAKE_NO_BOARD") == "1"
lost_page = os.environ.get("FAKE_LOST_PAGE")
lost_picture = os.environ.get("FAKE_LOST_PICTURE") == "1"
play_start = '.play-setup:has(cg-board) [data-testid="start-btn"]:enabled'
titles = {"/": "Today", "/play": "Play", "/games": "Your games", "/analysis": "Analysis",
          "/import": "Import games", "/training": "Train", "/puzzles": "Puzzles",
          "/profile": "Profile"}
# The real window is titled "Spot64" until the web client has drawn its first screen.
state = {"path": "/play", "title": "Play · Spot64", "width": 1200.0, "height": 820.0, "pictures": 0,
         "loading": 3, "registering": True, "play_ready": False}
server = socket.create_server(("127.0.0.1", 0))
(data / "control.json").write_text(json.dumps({"port": server.getsockname()[1], "key": "k"}))

def answer(request):
    if request.get("key") != "k":
        return {"ok": False, "error": "Wrong key"}
    do = request["do"]
    if do == "status":
        value = {k: state[k] for k in ("path", "title", "width", "height")}
        if state["loading"]:
            state["loading"] -= 1
            value["title"] = "Spot64"
        return {"ok": True, "value": value}
    if do in ("measure", "move") and no_board:
        return {"ok": False, "error": "The page has no board"}
    if do == "read" and request["target"] == play_start:
        if state["loading"]:
            state["loading"] -= 1
        elif state["registering"]:
            state["registering"] = False
        else:
            state["play_ready"] = True
            return {"ok": True, "value": "Start game"}
        return {"ok": False, "error": "Nothing on the page matches the target"}
    if do == "open":
        state["path"] = request["path"]
        name = "Page not found" if request["path"] == lost_page else titles[request["path"]]
        state["title"] = name + " · Spot64"
        return {"ok": True, "value": {"path": request["path"]}}
    if do == "size":
        state["width"], state["height"] = request["width"], request["height"] - 28
        return {"ok": True, "value": True}
    if do == "measure" and request["target"] == "cg-board":
        side = min(state["width"] - 360, state["height"] - 120)
        return {"ok": True, "value": {"x": 40, "y": 60, "width": side, "height": side}}
    if do == "move":
        if request["to"] == "e4" or accept_illegal:
            return {"ok": True, "value": "White pawn"}
        return {"ok": False, "error": "The board did not confirm the move"}
    if do == "picture":
        if os.environ.get("FAKE_PID_FILE") and state["path"] == "/play" and not state["play_ready"]:
            return {"ok": False, "error": "The first Play board is not ready"}
        folder = data / "control-pictures"
        folder.mkdir(exist_ok=True)
        state["pictures"] += 1
        path = folder / f"{state['pictures']}.png"
        if not lost_picture:
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes([state["pictures"]]))
        return {"ok": True, "value": {"file": str(path)}}
    if do == "off":
        (data / "control.json").write_text("")
        return {"ok": True, "value": True}
    return {"ok": False, "error": "Unknown action"}

while True:
    connection, _ = server.accept()
    with connection, connection.makefile("rw", encoding="utf-8") as stream:
        reply = answer(json.loads(stream.readline()))
        stream.write(json.dumps(reply) + "\n")
"""


@pytest.fixture(scope="module")
def scenarios() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "desktop_scenarios", ROOT / "scripts/desktop-scenarios.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    setattr(module, "SETTLE", 0)
    return module


def _start(tmp_path: Path, **environment: str) -> tuple[subprocess.Popen[bytes], Path]:
    script = tmp_path / "fake_app.py"
    script.write_text(FAKE_APP, encoding="utf-8")
    data = tmp_path / "data"
    process = subprocess.Popen(
        [sys.executable, str(script)],
        env=dict(os.environ, SPOT64_DATA_DIR=str(data), **environment),
    )
    deadline = time.monotonic() + 20
    while not ((data / "control.json").exists() and (data / "control.json").read_text()):
        assert time.monotonic() < deadline, "the fake app did not turn control on"
        time.sleep(0.05)
    return process, data


@pytest.fixture
def app(tmp_path: Path) -> Iterator[Path]:
    process, data = _start(tmp_path)
    yield data
    process.kill()
    process.wait()


def _manifest(out: Path) -> dict[str, Any]:
    return dict(json.loads((out / "manifest.json").read_text(encoding="utf-8")))


def test_attached_run_records_every_scenario_with_pictures(
    scenarios: ModuleType, app: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    assert scenarios.main(["--build-commit", BUILD, "--attach", str(app), "--out", str(out)]) == 0

    manifest = _manifest(out)
    runs = {run["name"]: run for run in manifest["scenarios"]}
    assert list(runs) == ["launch", "screens", "sizes", "move"]
    assert all(run["passed"] for run in runs.values())
    assert runs["launch"]["observations"]["first_screen"]["title"] == "Play · Spot64"
    assert manifest["app"] == {"attached": str(app.resolve())}
    assert manifest["build_commit"] == BUILD
    assert len(manifest["runner_checkout"]["sha"]) == 40
    assert manifest["platform"]["system"]

    pictures = [
        step["picture"] for run in runs.values() for step in run["steps"] if "picture" in step
    ]
    assert len(pictures) == 1 + len(scenarios.SCREENS) + len(scenarios.SIZES) + 2
    assert len({(out / picture).read_bytes() for picture in pictures}) == len(pictures)
    assert all((out / picture).read_bytes().startswith(PNG) for picture in pictures)

    refused = [step for step in runs["move"]["steps"] if step["expected"].startswith("refused")]
    assert [step["fields"] for step in refused] == [{"from": "e2", "to": "e5"}]
    boards = runs["sizes"]["observations"]["boards"]
    assert [board["window"] for board in boards] == [list(size) for size in scenarios.SIZES]
    assert all(board["square"] for board in boards)
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "| launch | passed | 3 | 1 |" in report  # polls for the first screen are not steps
    assert "| move | passed | 6 | 2 |" in report
    assert f"- App: attached to the debug build using `{app.resolve()}`" in report
    assert f"- Build commit: `{BUILD}`" in report
    titles = [step for step in runs["screens"]["steps"] if step["action"] == "check"]
    assert [step["answer"]["observed"] for step in titles][:2] == [
        "Today · Spot64",
        "Play · Spot64",
    ]
    assert "| 800×600 | 800×572 | 440×440 | yes |" in report


def test_an_illegal_move_that_lands_fails_the_run(scenarios: ModuleType, tmp_path: Path) -> None:
    process, data = _start(tmp_path, FAKE_ACCEPT_ILLEGAL="1")
    try:
        out = tmp_path / "out"
        assert (
            scenarios.main(
                [
                    "--build-commit",
                    BUILD,
                    "--attach",
                    str(data),
                    "--out",
                    str(out),
                    "--scenario",
                    "move",
                ]
            )
            == 1
        )
    finally:
        process.kill()
        process.wait()

    runs = {run["name"]: run for run in _manifest(out)["scenarios"]}
    assert list(runs) == ["launch", "move"]
    assert runs["launch"]["passed"] and not runs["move"]["passed"]
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "| move | FAILED |" in report
    assert (
        '`move` {"from": "e2", "to": "e5"}: expected refused: The board did not confirm the move,'
        ' got {"ok": true' in report
    )


def test_a_refusal_for_another_reason_fails_the_move(scenarios: ModuleType, tmp_path: Path) -> None:
    process, data = _start(tmp_path, FAKE_NO_BOARD="1")
    try:
        out = tmp_path / "out"
        assert (
            scenarios.main(
                [
                    "--build-commit",
                    BUILD,
                    "--attach",
                    str(data),
                    "--out",
                    str(out),
                    "--scenario",
                    "move",
                ]
            )
            == 1
        )
    finally:
        process.kill()
        process.wait()

    move = _manifest(out)["scenarios"][1]
    refused = next(step for step in move["steps"] if step["expected"].startswith("refused"))
    assert refused["answer"] == {"ok": False, "error": "The page has no board"}
    assert not refused["passed"] and not move["passed"]


def test_a_screen_that_did_not_open_fails(scenarios: ModuleType, tmp_path: Path) -> None:
    process, data = _start(tmp_path, FAKE_LOST_PAGE="/puzzles")
    try:
        out = tmp_path / "out"
        assert (
            scenarios.main(
                [
                    "--build-commit",
                    BUILD,
                    "--attach",
                    str(data),
                    "--out",
                    str(out),
                    "--scenario",
                    "screens",
                ]
            )
            == 1
        )
    finally:
        process.kill()
        process.wait()

    screens = _manifest(out)["scenarios"][1]
    failed = [step for step in screens["steps"] if not step["passed"]]
    assert [step["fields"] for step in failed] == [{"what": "title of /puzzles"}]
    assert failed[0]["answer"] == {"observed": "Page not found · Spot64"}


def test_a_missing_picture_fails_its_step_and_the_run_still_reports(
    scenarios: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process, data = _start(tmp_path, FAKE_LOST_PICTURE="1")

    def no_git(*args: object, **kwargs: object) -> None:
        raise subprocess.CalledProcessError(128, "git")

    monkeypatch.setattr(scenarios.subprocess, "run", no_git)
    try:
        out = tmp_path / "out"
        assert (
            scenarios.main(
                [
                    "--build-commit",
                    BUILD,
                    "--attach",
                    str(data),
                    "--out",
                    str(out),
                    "--scenario",
                    "move",
                ]
            )
            == 1
        )
    finally:
        process.kill()
        process.wait()

    manifest = _manifest(out)
    assert manifest["runner_checkout"]["sha"] is None
    pictures = [
        step
        for run in manifest["scenarios"]
        for step in run["steps"]
        if step["action"] == "picture"
    ]
    assert pictures and all(not step["passed"] and "copy_error" in step for step in pictures)
    assert "- Runner checkout: unavailable" in (out / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("commit", ["b4e9a4f", "HEAD", "B4E9A4FC7171A3598807F52E61C8C6C8151D6DF1"])
def test_the_build_commit_must_be_a_full_sha(
    scenarios: ModuleType, tmp_path: Path, commit: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        scenarios.main(
            ["--build-commit", commit, "--attach", str(tmp_path), "--out", str(tmp_path / "out")]
        )
    assert "full 40-character commit SHA" in capsys.readouterr().err


def test_control_off_fails_every_step(scenarios: ModuleType, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert (
        scenarios.main(
            [
                "--build-commit",
                BUILD,
                "--attach",
                str(tmp_path),
                "--out",
                str(out),
                "--scenario",
                "sizes",
            ]
        )
        == 1
    )
    steps = [step for run in _manifest(out)["scenarios"] for step in run["steps"]]
    assert steps and all(not step["passed"] for step in steps)
    assert {step["answer"]["error"] for step in steps} == {"Control is off"}


@pytest.mark.skipif(sys.platform == "win32", reason="the fake app starts through a shell script")
def test_app_run_starts_the_app_in_a_new_data_folder_and_stops_it(
    scenarios: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "fake_app.py"
    script.write_text(FAKE_APP, encoding="utf-8")
    executable = tmp_path / "spot64-desktop"
    executable.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}"\n', encoding="utf-8")
    executable.chmod(0o755)
    record = tmp_path / "pid"
    monkeypatch.setenv("FAKE_PID_FILE", str(record))
    monkeypatch.setenv("FAKE_EXECUTABLE", str(executable))
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    if sys.platform == "darwin":
        monkeypatch.setenv("FAKE_WEBKIT", "1")
    out = tmp_path / "out"
    command = ["--build-commit", BUILD, "--app", str(executable), "--out", str(out)]
    assert scenarios.main([*command, "--scenario", "move"]) == 0

    pid, data = record.read_text().split(" ", 1)
    assert Path(data).name.startswith("spot64-scenarios-") and not Path(data).exists()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the app was still running after the scenarios")
    manifest = _manifest(out)
    first = manifest["scenarios"][0]
    assert first["observations"]["first_screen"]["path"] == "/play"
    (picture,) = [step["picture"] for step in first["steps"] if "picture" in step]
    assert picture.endswith("-first-play-board.png")
    app = manifest["app"]
    assert app == {
        "path": str(executable),
        "sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
    }
    # On macOS the debug build's WebKit store for the temporary folder goes too.
    assert not list(home.glob("Library/WebKit/*/WebsiteDataStore/*"))
    assert "left_behind" not in _manifest(out)


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS has a WebKit store to clean up")
def test_an_app_bundle_without_an_identifier_stops_before_making_a_data_folder(
    scenarios: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    contents = tmp_path / "Spot64.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "Spot64"}))
    executable = contents / "MacOS" / "spot64-desktop"
    executable.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    monkeypatch.setattr(scenarios.tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    out = tmp_path / "out"
    command = ["--build-commit", BUILD, "--app", str(executable), "--out", str(out)]
    with pytest.raises(SystemExit, match="names no CFBundleIdentifier"):
        scenarios.main(command)
    assert not list((tmp_path / "temp").iterdir())


def test_an_existing_evidence_folder_is_not_overwritten(
    scenarios: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "keep.png").write_bytes(PNG)
    with pytest.raises(SystemExit):
        scenarios.main(
            ["--build-commit", BUILD, "--attach", str(tmp_path), "--out", str(tmp_path / "out")]
        )
    assert "is not empty" in capsys.readouterr().err
