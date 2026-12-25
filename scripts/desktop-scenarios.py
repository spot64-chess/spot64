"""Run native desktop scenarios on a debug build and keep the evidence.

python scripts/desktop-scenarios.py --app EXECUTABLE --build-commit SHA --out DIR
python scripts/desktop-scenarios.py --attach DATA_DIR --build-commit SHA --out DIR --scenario move

--app starts the debug build with control on and a new, empty data folder, and
stops it at the end. --attach drives a debug build that is already running with
control on. Every run starts with the launch scenario: with --app it waits for
the Play board and Start game, with --attach it takes a picture of the open
screen. --build-commit is the commit the app was built from. DIR receives the
pictures, manifest.json (platform, build commit, executable digest, every step
and answer) and report.md. The exit code is 1 when a step did not give the expected answer. See
docs/desktop-control.md#scenarios.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# Window sizes in CSS pixels: a laptop, a small desktop and a small window.
SIZES = ((1280, 800), (1024, 768), (800, 600))
# Each main screen and the name the web client puts in the window title.
SCREENS = {
    "/": "Today",
    "/play": "Play",
    "/games": "Your games",
    "/analysis": "Analysis",
    "/import": "Import games",
    "/training": "Train",
    "/puzzles": "Puzzles",
    "/profile": "Profile",
}
SETTLE = 1.5
START_LIMIT = 120.0

Send = Callable[..., dict[str, Any]]


def _client() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "desktop_control", ROOT / "scripts/desktop-control.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Recorder:
    """Send control actions, compare each answer with the expected one, keep pictures."""

    def __init__(self, send: Send, out: Path, pause: Callable[[float], None] = time.sleep) -> None:
        self.send = send
        self.out = out
        self.pause = pause
        self.scenarios: list[dict[str, Any]] = []
        self.current: dict[str, Any] | None = None

    @contextmanager
    def scenario(self, name: str, description: str) -> Iterator[None]:
        self.current = {
            "name": name,
            "description": description,
            "passed": True,
            "steps": [],
            "observations": {},
        }
        self.scenarios.append(self.current)
        try:
            yield
        finally:
            self.current = None

    def do(
        self,
        action: str,
        fields: dict[str, Any] | None = None,
        *,
        expect_ok: bool = True,
        expect_error: str | None = None,
    ) -> dict[str, Any]:
        """Send one action. A refusal passes only with expect_ok=False and, when given,
        an error that contains expect_error, so a refusal for another reason fails."""
        assert self.current is not None
        fields = fields or {}
        answer = self.ask(action, **fields)
        passed = answer.get("ok") is expect_ok and (
            expect_error is None or expect_error in str(answer.get("error", ""))
        )
        self.current["steps"].append(
            {
                "action": action,
                "fields": fields,
                "expected": "ok" if expect_ok else f"refused: {expect_error or 'any reason'}",
                "answer": answer,
                "passed": passed,
            }
        )
        if not passed:
            self.current["passed"] = False
        return answer

    def picture(self, label: str) -> None:
        assert self.current is not None
        answer = self.do("picture")
        if not answer.get("ok"):
            return
        step = self.current["steps"][-1]
        folder = self.out / self.current["name"]
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{len(self.current['steps']):02d}-{label}.png"
        try:
            shutil.copyfile(answer["value"]["file"], target)
        except (OSError, KeyError, TypeError) as error:
            step["passed"] = self.current["passed"] = False
            step["copy_error"] = str(error) or type(error).__name__
            return
        step["picture"] = target.relative_to(self.out).as_posix()

    def check(self, what: str, expected: str, observed: Any) -> None:
        """Record a comparison of an observed value with the expected one."""
        assert self.current is not None
        passed = observed == expected
        self.current["steps"].append(
            {
                "action": "check",
                "fields": {"what": what},
                "expected": expected,
                "answer": {"observed": observed},
                "passed": passed,
            }
        )
        if not passed:
            self.current["passed"] = False

    def observe(self, name: str, value: Any) -> None:
        assert self.current is not None
        self.current["observations"][name] = value

    def wait(self, check: Callable[[], bool], limit: float, what: str) -> bool:
        """Poll until check() holds; record a failed step when it never does."""
        assert self.current is not None
        deadline = time.monotonic() + limit
        while True:
            if check():
                return True
            if time.monotonic() >= deadline:
                self.current["steps"].append(
                    {"action": "wait", "fields": {"for": what}, "expected": "ok", "passed": False}
                )
                self.current["passed"] = False
                return False
            self.pause(0.25)

    def status(self) -> dict[str, Any]:
        answer = self.do("status")
        return dict(answer["value"]) if answer.get("ok") else {}

    def ask(self, action: str, **fields: Any) -> dict[str, Any]:
        """Get an answer without recording a step."""
        try:
            return self.send(action, **fields)
        except (OSError, ValueError, SystemExit) as error:
            return {"ok": False, "error": str(error) or type(error).__name__}


def launch(run: Recorder, *, attached: bool) -> None:
    description = "The attached app’s screen" if attached else "The Play board on first launch"
    with run.scenario("launch", description):
        if not run.status():
            return  # Control did not answer; that failed step is in the record.
        if attached:
            # An already open app may be on any screen. Leave it where it is.
            ready = run.wait(
                lambda: " · " in str(run.ask("status").get("value", {}).get("title", "")),
                60,
                "the attached app to show a screen",
            )
        else:
            # Start game is disabled until registration and the bot choice are ready.
            start = '.play-setup:has(cg-board) [data-testid="start-btn"]:enabled'
            ready = run.wait(
                lambda: run.ask("read", target=start).get("value") == "Start game",
                60,
                "the Play board and enabled Start game",
            )
        if not ready:
            return
        first = run.status()
        if not attached:
            run.check("first screen", "Play · Spot64", first.get("title"))
        run.observe("first_screen", first)
        run.picture("attached-screen" if attached else "first-play-board")


def screens(run: Recorder) -> None:
    with run.scenario("screens", "A picture of each main screen at the starting window size"):
        for path, name in SCREENS.items():
            run.do("open", {"path": path})
            run.pause(SETTLE)
            page = run.status()
            run.observe(path, page)
            run.check(f"title of {path}", f"{name} · Spot64", page.get("title"))
            run.picture(path.strip("/") or "today")


def sizes(run: Recorder) -> None:
    with run.scenario("sizes", "The Analysis board at several window sizes: does it stay square?"):
        run.do("open", {"path": "/analysis"})
        boards = []
        for width, height in SIZES:
            run.do("size", {"width": float(width), "height": float(height)})
            run.pause(SETTLE)
            page = run.status()
            board = run.do("measure", {"target": "cg-board"})
            box = board.get("value") or {}
            boards.append(
                {
                    "window": [width, height],
                    "page": [page.get("width"), page.get("height")],
                    "board": [box.get("width"), box.get("height")],
                    "square": bool(box) and abs(box["width"] - box["height"]) <= 1,
                }
            )
            run.picture(f"{width}x{height}")
        run.observe("boards", boards)


def move(run: Recorder) -> None:
    with run.scenario("move", "Analysis board: an illegal move is refused, a legal one lands"):
        run.do("open", {"path": "/analysis"})
        run.pause(SETTLE)
        run.do("measure", {"target": "cg-board"})
        run.picture("before")
        run.do(
            "move",
            {"from": "e2", "to": "e5"},
            expect_ok=False,
            expect_error="The board did not confirm the move",
        )
        run.do("move", {"from": "e2", "to": "e4"})
        run.pause(SETTLE)
        run.picture("after")


SCENARIOS: dict[str, Callable[[Recorder], None]] = {
    "screens": screens,
    "sizes": sizes,
    "move": move,
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _checkout() -> dict[str, Any]:
    """The commit of this runner's own checkout, which may differ from the build's."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    try:
        return {"sha": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.CalledProcessError) as error:
        return {"sha": None, "dirty": None, "error": str(error)}


def _platform() -> dict[str, Any]:
    details: dict[str, Any] = {
        "system": platform.system(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
    }
    if sys.platform == "darwin":
        details["macos"] = platform.mac_ver()[0]
    elif sys.platform == "win32":
        details["windows"] = platform.win32_ver()[1]
    return details


def _app(app: dict[str, Any]) -> str:
    if "attached" in app:
        return f"attached to the debug build using `{app['attached']}`"
    return f"`{app['path']}` (SHA-256 `{app['sha256']}`)"


def _webkit_owner(executable: Path) -> str | None:
    """The folder name WebKit uses for this app on macOS: its bundle identifier,
    or for an executable outside a bundle, its file name. None elsewhere."""
    if sys.platform != "darwin":
        return None
    plist = executable.parent.parent / "Info.plist"
    if not plist.is_file():
        return executable.name
    identifier = plistlib.loads(plist.read_bytes()).get("CFBundleIdentifier")
    if not isinstance(identifier, str) or not identifier:
        raise SystemExit(f"{plist} names no CFBundleIdentifier")
    return identifier


def _webkit_store(owner: str, data_dir: Path) -> Path:
    """The WebKit store a macOS debug build makes for this data folder (main.rs).

    It lives outside the data folder, under the bundle identifier, and is named
    after the first 16 bytes of the SHA-256 of the folder's canonical path.
    """
    digest = hashlib.sha256(os.fsencode(data_dir)).hexdigest()
    name = "-".join(digest[a:b] for a, b in ((0, 8), (8, 12), (12, 16), (16, 20), (20, 32)))
    return Path.home() / "Library" / "WebKit" / owner / "WebsiteDataStore" / name


def _size(pair: list[Any]) -> str:
    return "×".join(f"{value:g}" if isinstance(value, int | float) else "?" for value in pair)


def report(manifest: dict[str, Any]) -> str:
    runner = manifest["runner_checkout"]
    if runner["sha"] is None:
        checkout = "unavailable"
    else:
        checkout = f"`{runner['sha']}`{' with local changes' if runner['dirty'] else ''}"
    lines = [
        "# Native desktop scenarios",
        "",
        f"- Platform: {manifest['platform']['system']} {manifest['platform']['release']}"
        f" ({manifest['platform']['machine']})",
        f"- App: {_app(manifest['app'])}",
        f"- Build commit: `{manifest['build_commit']}`",
        f"- Runner checkout: {checkout}",
        f"- Run: {manifest['started']} to {manifest['finished']}",
        "",
        "| Scenario | Result | Steps | Pictures |",
        "| --- | --- | --- | --- |",
    ]
    for scenario in manifest["scenarios"]:
        pictures = [step["picture"] for step in scenario["steps"] if "picture" in step]
        lines.append(
            f"| {scenario['name']} | {'passed' if scenario['passed'] else 'FAILED'}"
            f" | {len(scenario['steps'])} | {len(pictures)} |"
        )
    for scenario in manifest["scenarios"]:
        failed = [step for step in scenario["steps"] if not step["passed"]]
        if failed:
            lines += ["", f"## {scenario['name']}: unexpected answers", ""]
            for step in failed:
                fields = json.dumps(step["fields"], ensure_ascii=False)
                got = json.dumps(step.get("answer"), ensure_ascii=False)
                lines.append(
                    f"- `{step['action']}` {fields}: expected {step['expected']}, got {got}"
                )
    for scenario in manifest["scenarios"]:
        if scenario["name"] == "sizes":
            lines += ["", "## Board at each window size", "", "| Window | Page | Board | Square |"]
            lines.append("| --- | --- | --- | --- |")
            for board in scenario["observations"].get("boards", []):
                square = "yes" if board["square"] else "no"
                lines.append(
                    f"| {_size(board['window'])} | {_size(board['page'])}"
                    f" | {_size(board['board'])} | {square} |"
                )
    if manifest.get("left_behind"):
        lines += ["", "Left behind after the run:", ""]
        lines += [f"- `{path}`" for path in manifest["left_behind"]]
    return "\n".join(lines) + "\n"


def _write(out: Path, manifest: dict[str, Any]) -> None:
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "report.md").write_text(report(manifest), encoding="utf-8")


def _full_sha(text: str) -> str:
    if len(text) != 40 or any(c not in "0123456789abcdef" for c in text):
        raise argparse.ArgumentTypeError("expected a full 40-character commit SHA")
    return text


def run_scenarios(
    send: Send, out: Path, names: list[str], app: dict[str, Any], build_commit: str
) -> dict[str, Any]:
    started = datetime.now(UTC).isoformat(timespec="seconds")
    checkout = _checkout()
    recorder = Recorder(send, out)
    launch(recorder, attached="attached" in app)
    for name in names:
        SCENARIOS[name](recorder)
    manifest = {
        "tool": "scripts/desktop-scenarios.py",
        "platform": _platform(),
        "app": app,
        "build_commit": build_commit,
        "runner_checkout": checkout,
        "started": started,
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "scenarios": recorder.scenarios,
    }
    _write(out, manifest)
    return manifest


def _wait_for_control(data_dir: Path, process: subprocess.Popen[bytes], send: Send) -> None:
    deadline = time.monotonic() + START_LIMIT
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"The app exited with code {process.returncode} before control was on")
        control = data_dir / "control.json"
        if control.exists() and control.read_text(encoding="utf-8"):
            try:
                if send("status").get("ok"):
                    return
            except (OSError, ValueError):
                pass
        time.sleep(0.5)
    raise SystemExit(f"Control was not on within {START_LIMIT:.0f} seconds")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--app", type=Path, help="debug build executable to start")
    target.add_argument(
        "--attach", type=Path, metavar="DATA_DIR", help="data folder of a running debug build"
    )
    parser.add_argument(
        "--build-commit",
        required=True,
        type=_full_sha,
        metavar="SHA",
        help="full commit SHA the debug build was built from",
    )
    parser.add_argument("--out", type=Path, required=True, help="new folder for the evidence")
    parser.add_argument(
        "--scenario", action="append", choices=list(SCENARIOS), help="run only these (default: all)"
    )
    args = parser.parse_args(argv)
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    args.out.mkdir(parents=True, exist_ok=True)
    names = args.scenario or list(SCENARIOS)
    client = _client()

    if args.attach is not None:
        data_dir = args.attach.resolve()
        manifest = run_scenarios(
            lambda action, **fields: client.call(data_dir, action, **fields),
            args.out,
            names,
            {"attached": str(data_dir)},
            args.build_commit,
        )
    else:
        executable = args.app.resolve()
        # Read the app's bundle before making anything that would need cleaning up.
        owner = _webkit_owner(executable)
        data_dir = Path(tempfile.mkdtemp(prefix="spot64-scenarios-")).resolve()
        store = None if owner is None else _webkit_store(owner, data_dir)
        environment = dict(os.environ, SPOT64_CONTROL="1", SPOT64_DATA_DIR=str(data_dir))

        def send(action: str, **fields: Any) -> dict[str, Any]:
            return dict(client.call(data_dir, action, **fields))

        with (args.out / "app.log").open("wb") as log:
            process = subprocess.Popen(
                [str(executable)], env=environment, stdout=log, stderr=subprocess.STDOUT
            )
            try:
                _wait_for_control(data_dir, process, send)
                manifest = run_scenarios(
                    send,
                    args.out,
                    names,
                    {"path": str(executable), "sha256": _sha256(executable)},
                    args.build_commit,
                )
            finally:
                try:
                    send("off")
                except (OSError, ValueError, SystemExit):
                    pass
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                shutil.rmtree(data_dir, ignore_errors=True)
                if store is not None:
                    shutil.rmtree(store, ignore_errors=True)
        # A process that outlived the app can hold files open, on Windows in particular.
        left = [str(path) for path in (data_dir, store) if path is not None and path.exists()]
        if left:
            manifest["left_behind"] = left
            _write(args.out, manifest)

    print((args.out / "report.md").read_text(encoding="utf-8"), end="")
    return 0 if all(scenario["passed"] for scenario in manifest["scenarios"]) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
