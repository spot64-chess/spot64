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


def test_known_differences_pass_with_their_reasons(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    released = tree(tmp_path / "released", RELEASED)
    rebuilt = {**RELEASED}
    rebuilt["Contents/MacOS/spot64-desktop"] = b"other toolchain"
    rebuilt["Contents/Resources/stockfish/stockfish"] = b"other compiler"
    rebuilt["Contents/Resources/spot64-server/_internal/fastapi-0.1.0.dist-info/RECORD"] = b"x"
    del rebuilt[
        "Contents/Resources/spot64-server/_internal/notices/python/components/LICENSE.zstd.txt"
    ]
    rebuilt["Contents/_CodeSignature/CodeResources"] = b"signature"
    assert compare.main([str(released), str(tree(tmp_path / "rebuilt", rebuilt))]) == 0
    out = capsys.readouterr().out
    assert "Contents/MacOS/spot64-desktop: different; native code" in out
    assert "stockfish/stockfish: different; native code" in out
    assert "dist-info/RECORD: different; build metadata" in out
    assert "LICENSE.zstd.txt: only in the release; interpreter build" in out
    assert "CodeResources: only in the rebuild; signature" in out
    assert out.endswith("3 identical, 5 known exceptions, 0 unexplained\n")


@pytest.mark.parametrize(
    "name",
    [
        "Contents/Resources/stockfish/nn-one.nnue",
        "Contents/Resources/spot64-server/_internal/fastapi-0.1.0.dist-info/METADATA",
        "Contents/Resources/notices/THIRD_PARTY_NOTICES.md",
    ],
)
def test_any_other_difference_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    released = tree(tmp_path / "released", RELEASED)
    rebuilt = tree(tmp_path / "rebuilt", {**RELEASED, name: b"changed"})
    assert compare.main([str(released), str(rebuilt)]) == 1
    assert f"{name}: different; NOT A KNOWN EXCEPTION" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "side"),
    [
        ("Contents/MacOS/injected", "rebuilt"),
        ("Contents/Resources/spot64-server/_internal/libextra.dylib", "released"),
        ("Contents/Resources/spot64-server/_internal/x.dist-info/RECORD", "rebuilt"),
        # A pattern's `*` stays within one name, and only licence files may be one-sided.
        ("Contents/Resources/notices/python/components/payload.dylib", "released"),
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
