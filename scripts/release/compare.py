"""Compare a rebuilt Spot64 desktop app with a release's, file by file.

    python scripts/release/compare.py RELEASED REBUILT

RELEASED and REBUILT are directories holding the same installer's contents, unpacked as
`docs/release-testing.md` (Rebuild a release) describes. Every file is compared by SHA-256 and
every symlink by its target. A file that differs, or exists on one side only, is printed with
its reason when it is one of the known exceptions below; the command exits 1 when any
difference is not one of them.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path, PurePosixPath

# Known ways a rebuild differs from the release, first match wins: the reason and the paths
# whose bytes it may change. With the release's tools (docs/release-testing.md) a rebuild has
# no difference at all, at any checkout path; these come from another compiler, SDK or set of
# system packages. A pattern matches the end of a path, one name per segment: `*` never spans a
# `/`. Any other difference, a file on one side only and any change to a symlink is unexplained.
EXCEPTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "signature: covers the digests of the files below",
        ("Contents/_CodeSignature/CodeResources",),
    ),
    (
        "native code: built by the build machine's compiler and SDK",
        tuple(
            f"{program}{suffix}"
            for program in (
                "stockfish/stockfish",
                "stockfish/stockfish11",
                "caissa/caissa",
                "arasan/arasan",
            )
            for suffix in ("", ".exe")
        )
        + ("Contents/MacOS/spot64-desktop", "usr/bin/spot64-desktop", "spot64-desktop.exe"),
    ),
    (
        "macOS signing: PyInstaller signs these again with the build machine's tools",
        (
            "Contents/Resources/spot64-server/spot64-server",
            "_internal/libpython3.*.dylib",
            "*-darwin.so",
        ),
    ),
    (
        "system library: copied from the build machine's packages or Windows SDK",
        (
            "_internal/libgcc_s.so.*",
            "_internal/libstdc++.so.*",
            "usr/lib/*.so",
            "usr/lib/*.so.*",
            "usr/lib/gdk-pixbuf-2.0/*/loaders/*.so",
            "usr/lib/gio/modules/*.so",
            "usr/lib/gtk-3.0/*/immodules/*.so",
            "usr/lib/gtk-3.0/*/printbackends/*.so",
            "usr/lib/*/webkit2gtk-4.1/*",
            "usr/lib/*/webkit2gtk-4.1/injected-bundle/*.so",
            "_internal/api-ms-win-*.dll",
            "_internal/ucrtbase.dll",
            "_internal/MSVCP140.dll",
            "_internal/VCRUNTIME140*.dll",
        ),
    ),
)


def digests(root: Path) -> dict[str, str]:
    """Each file and symlink under root by its relative POSIX path, with the SHA-256 of a
    file's bytes or the target of a link."""
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            files[path.relative_to(root).as_posix()] = f"symlink to {path.readlink().as_posix()}"
        elif path.is_file():
            files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def reason(path: str, kind: str) -> str | None:
    """The known exception a difference of a regular file falls under, if any."""
    if kind == "different":
        for text, patterns in EXCEPTIONS:
            if any(PurePosixPath(path).match(pattern) for pattern in patterns):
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
        links = any(side.get(path, "").startswith("symlink to ") for side in (before, after))
        differences.append((path, kind, None if links else reason(path, kind)))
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
