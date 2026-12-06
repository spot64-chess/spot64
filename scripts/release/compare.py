"""Compare a rebuilt Spot64 desktop app with a release's, file by file.

    python scripts/release/compare.py RELEASED REBUILT

RELEASED and REBUILT are directories holding the same installer's contents, unpacked as
`docs/release-testing.md` (Rebuild a release) describes. Every file is compared by SHA-256.
A file that differs, or exists on one side only, is printed with its reason when it is one of
the known exceptions below; the command exits 1 when any difference is not one of them.
"""

from __future__ import annotations

import fnmatch
import hashlib
import sys
from pathlib import Path

# Known ways a rebuild differs from the release, first match wins. A pattern matches a path
# relative to the compared directory, or any path ending in it.
EXCEPTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "signature: the code signature or update signature covers the signed bytes",
        ("_CodeSignature/*", "*.sig"),
    ),
    (
        "interpreter build: the CPython build uv installed; identical only with the build "
        "the component list names",
        ("libpython3*", "python3*.dll", "notices/python/components/*"),
    ),
    (
        "build metadata: written with the build machine's paths and times",
        (
            "*.dist-info/RECORD",
            "*.dist-info/direct_url.json",
            "*.dist-info/uv_cache.json",
            "base_library.zip",
            "notices/rust-licenses.json",
        ),
    ),
    (
        "native code: built, linked or re-signed on the build machine (compiler, SDK, "
        "checkout path, PyInstaller's ad-hoc signing); identical only with the same toolchain "
        "and path",
        (
            "MacOS/*",
            "usr/bin/*",
            "AppRun",
            "*.dylib",
            "*.so",
            "*.so.*",
            "*.pyd",
            "*.dll",
            "*.exe",
            "spot64-server/spot64-server",
            "stockfish/stockfish",
            "caissa/caissa",
            "arasan/arasan",
        ),
    ),
)


def digests(root: Path) -> dict[str, str]:
    """Each regular file under root by its relative POSIX path, with its SHA-256."""
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def reason(path: str) -> str | None:
    """The known exception a differing path falls under, if any."""
    for text, patterns in EXCEPTIONS:
        if any(
            fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(path, f"*/{p}") for p in patterns
        ):
            return text
    return None


def compare(released: Path, rebuilt: Path) -> tuple[int, list[tuple[str, str, str | None]]]:
    """The number of identical files, and each difference: path, kind and known reason."""
    before, after = digests(released), digests(rebuilt)
    differences = []
    for path in sorted(before.keys() | after.keys()):
        if path not in after:
            kind = "only in the release"
        elif path not in before:
            kind = "only in the rebuild"
        elif before[path] != after[path]:
            kind = "different"
        else:
            continue
        differences.append((path, kind, reason(path)))
    return len(before.keys() & after.keys()) - sum(
        kind == "different" for _, kind, _ in differences
    ), differences


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: compare.py RELEASED REBUILT", file=sys.stderr)
        return 2
    released, rebuilt = (Path(argument) for argument in argv)
    for directory in (released, rebuilt):
        if not directory.is_dir():
            print(f"Not a directory: {directory}", file=sys.stderr)
            return 2
    identical, differences = compare(released, rebuilt)
    for path, kind, known in differences:
        print(f"{path}: {kind}; {known or 'NOT A KNOWN EXCEPTION'}")
    unexplained = sum(known is None for _, _, known in differences)
    print(
        f"{identical} identical, {len(differences) - unexplained} known exceptions, "
        f"{unexplained} unexplained"
    )
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
