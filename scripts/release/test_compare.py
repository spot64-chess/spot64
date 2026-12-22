"""A rebuild passes the comparison only when every difference is a known exception."""

from __future__ import annotations

from pathlib import Path

import compare
import pytest

RELEASED = {
    "Contents/MacOS/spot64-desktop": b"desktop",
    "Contents/Resources/stockfish/stockfish": b"engine",
    "Contents/Resources/stockfish/nn-one.nnue": b"network",
    "Contents/Resources/spot64-server/_internal/fastapi-0.1.0.dist-info/METADATA": b"Name",
    "Contents/Resources/spot64-server/_internal/fastapi-0.1.0.dist-info/RECORD": b"paths",
    "Contents/Resources/spot64-server/_internal/notices/python/components/LICENSE.zstd.txt": b"z",
    "Contents/Resources/notices/THIRD_PARTY_NOTICES.md": b"notices",
}


def tree(root: Path, files: dict[str, bytes]) -> Path:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def test_identical_trees_pass(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    released = tree(tmp_path / "released", RELEASED)
    rebuilt = tree(tmp_path / "rebuilt", RELEASED)
    assert compare.main([str(released), str(rebuilt)]) == 0
    assert capsys.readouterr().out == "7 identical, 0 known exceptions, 0 unexplained\n"


MACOS = "Contents/Resources/spot64-server/"
LINUX = "usr/lib/Spot64/spot64-server/"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("Contents/MacOS/spot64-desktop", "native code"),
        ("Contents/Resources/stockfish/stockfish", "native code"),
        ("usr/lib/Spot64/caissa/caissa", "native code"),
        ("arasan/arasan.exe", "native code"),
        ("spot64-desktop.exe", "native code"),
        ("Contents/_CodeSignature/CodeResources", "signature"),
        (f"{MACOS}spot64-server", "macOS signing"),
        (f"{MACOS}_internal/libpython3.12.dylib", "macOS signing"),
        (f"{MACOS}_internal/zstandard/backend_c.cpython-312-darwin.so", "macOS signing"),
        (f"{LINUX}_internal/libstdc++.so.6", "system library"),
        ("usr/lib/libwebkit2gtk-4.1.so.0", "system library"),
        ("usr/lib/gtk-3.0/3.0.0/immodules/im-ibus.so", "system library"),
        ("usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/WebKitWebProcess", "system library"),
        ("spot64-server/_internal/api-ms-win-core-file-l1-1-0.dll", "system library"),
    ],
)
def test_a_file_from_the_build_machine_may_differ_and_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, reason: str
) -> None:
    released = tree(tmp_path / "released", {**RELEASED, name: b"release's tools"})
    rebuilt = tree(tmp_path / "rebuilt", {**RELEASED, name: b"other tools"})
    assert compare.main([str(released), str(rebuilt)]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"{name}: different; {reason}: ")
    assert " identical, 1 known exceptions, 0 unexplained\n" in out


@pytest.mark.parametrize(
    "name",
    [
        "Contents/Resources/stockfish/nn-one.nnue",
        "Contents/Resources/spot64-server/_internal/fastapi-0.1.0.dist-info/METADATA",
        "Contents/Resources/notices/THIRD_PARTY_NOTICES.md",
        # The same in every rebuild with the release's pinned tools, at any path.
        "Contents/Resources/notices/rust-licenses.json",
        f"{MACOS}_internal/base_library.zip",
        f"{MACOS}_internal/fastapi-0.1.0.dist-info/RECORD",
        f"{MACOS}_internal/notices/python/components/LICENSE.zstd.txt",
        f"{LINUX}spot64-server",
        f"{LINUX}_internal/libpython3.12.so.1.0",
        f"{LINUX}_internal/zstandard/backend_c.cpython-312-x86_64-linux-gnu.so",
        "spot64-server/_internal/python312.dll",
        "uninstall.exe",
    ],
)
def test_any_other_difference_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    released = tree(tmp_path / "released", {**RELEASED, name: b"released"})
    rebuilt = tree(tmp_path / "rebuilt", {**RELEASED, name: b"changed"})
    assert compare.main([str(released), str(rebuilt)]) == 1
    assert f"{name}: different; NOT A KNOWN EXCEPTION" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "side"),
    [
        ("Contents/MacOS/injected", "rebuilt"),
        ("Contents/Resources/spot64-server/_internal/libextra.dylib", "released"),
        ("Contents/Resources/spot64-server/_internal/x.dist-info/RECORD", "rebuilt"),
        ("Contents/Resources/notices/python/components/LICENSE.zstd.txt", "released"),
        ("Contents/Resources/spot64-server/_internal/libpython3-extra/hook.so", "released"),
        ("Contents/Resources/evil.sig", "released"),
    ],
)
def test_a_binary_or_metadata_file_on_one_side_only_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, side: str
) -> None:
    """Native code may differ in its bytes, but a missing or extra file is a real difference."""
    released = tree(
        tmp_path / "released", {**RELEASED, **({name: b"x"} if side == "released" else {})}
    )
    rebuilt = tree(
        tmp_path / "rebuilt", {**RELEASED, **({name: b"x"} if side == "rebuilt" else {})}
    )
    assert compare.main([str(released), str(rebuilt)]) == 1
    assert f"{name}: only in the {'release' if side == 'released' else 'rebuild'}; NOT A KNOWN" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize("name", ["Contents/link", "Contents/MacOS/AppRun"])
def test_a_symlink_to_another_target_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """Even where native code may differ, a link to another file is a real difference."""
    released = tree(tmp_path / "released", RELEASED)
    rebuilt = tree(tmp_path / "rebuilt", RELEASED)
    (released / name).symlink_to("spot64-desktop")
    (rebuilt / name).symlink_to("../Resources/stockfish/nn-one.nnue")
    assert compare.main([str(released), str(rebuilt)]) == 1
    assert f"{name}: different; NOT A KNOWN EXCEPTION" in capsys.readouterr().out


def test_refuses_missing_directories(tmp_path: Path) -> None:
    assert compare.main([str(tmp_path)]) == 2
    assert compare.main([str(tmp_path), str(tmp_path / "absent")]) == 2
