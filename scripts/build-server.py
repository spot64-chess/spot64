#!/usr/bin/env python3
"""Stage native frozen servers, the bundled engines and complete redistribution notices.

Stockfish 18, the Stockfish 11 coaching sidecar, Caissa 2.0 (analysis) and Arasan
26.1 (bot ladder) are built from pinned source and any required networks. The
pins are the Dockerfile's; this script never accepts an input the image would not.

Run ``uv sync --locked --group build --python-preference only-managed``, build
the web client, and install ``cargo-about`` 0.8.2 with ``cargo install cargo-about
--version 0.8.2 --locked``. Then run ``uv run --no-sync python
scripts/build-server.py`` before Tauri's bundle build on each target OS.
"""

from __future__ import annotations

import hashlib
import html
import http.client
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "build" / "server-inputs"
RESOURCES = ROOT / "apps" / "spot64-desktop" / "resources"
# Downloaded inputs per engine; each one's SHA-256 is read from the Dockerfile.
ENGINE_FILES = {
    "stockfish": (
        (
            "stockfish-sf_18.tar.gz",
            "https://codeload.github.com/official-stockfish/Stockfish/tar.gz/refs/tags/sf_18",
        ),
        ("nn-c288c895ea92.nnue", "https://tests.stockfishchess.org/api/nn/nn-c288c895ea92.nnue"),
        ("nn-37f18f62d772.nnue", "https://tests.stockfishchess.org/api/nn/nn-37f18f62d772.nnue"),
    ),
    "stockfish11": (
        (
            "stockfish-sf_11.tar.gz",
            "https://codeload.github.com/official-stockfish/Stockfish/tar.gz/refs/tags/sf_11",
        ),
    ),
    "caissa": (
        ("caissa-2.0.tar.gz", "https://codeload.github.com/Witek902/Caissa/tar.gz/refs/tags/2.0"),
        (
            "eval-ml-8-152B-spsa.pnn",
            "https://github.com/Witek902/Caissa-Nets/releases/download/"
            "eval-ml-8-152B-spsa/eval-ml-8-152B-spsa.pnn",
        ),
        (
            "Caissa-Nets-LICENSE",
            "https://raw.githubusercontent.com/Witek902/Caissa-Nets/"
            "8098255ee7b6608d9698ce0c725b743c74ab2f9b/LICENSE",
        ),
    ),
    "arasan": (
        (
            "arasan-v26.1.tar.gz",
            "https://codeload.github.com/jdart1/arasan-chess/tar.gz/refs/tags/v26.1",
        ),
        (
            "fathom-c9c6fef0.tar.gz",
            "https://codeload.github.com/jdart1/Fathom/tar.gz/"
            "c9c6fef0dddc05d2e242c183acf5833149ab676d",
        ),
    ),
}
CAISSA_NETWORK = "eval-ml-8-152B-spsa.pnn"
# Inside the Arasan source archive; Arasan loads it from its executable's directory.
ARASAN_NETWORK = "arasanv8-20261005.nnue"
# GCC-only parts of Caissa's makefile FLAGS. Clang rejects -flto-partition, and with
# -fno-exceptions it rejects the throw in the uninstantiated Allocator template
# (src/backend/Memory.hpp). Caissa's CMake build for clang uses neither flag.
CAISSA_GCC_ONLY_FLAGS = ("-flto-partition=one", "-fno-exceptions")
# Arasan 26.1 builds on Windows only with MSVC. Two preprocessor guards let MinGW
# take the MSVC branches it supports: no POSIX headers (the getrlimit code that
# needs <sys/resource.h> is already #ifndef _WIN32) and _aligned_malloc with
# _aligned_free (MinGW has no std::aligned_alloc). The edits apply to the
# digest-checked archive, must match exactly once, and change nothing else.
ARASAN_MINGW_EDITS = (
    (
        "globals.cpp",
        "#elif !defined(_MSC_VER)\n// assume POSIX system",
        "#elif !defined(_WIN32)\n// assume POSIX system",
    ),
    (
        "types.h",
        '#ifdef _MSC_VER\nextern "C" {\n   #include <malloc.h>',
        '#if defined(_MSC_VER) || defined(__MINGW32__)\nextern "C" {\n   #include <malloc.h>',
    ),
)
CARGO_ABOUT_VERSION = "0.8.2"
FONT_LICENSES = ("host-grotesk-OFL.txt", "jetbrains-mono-OFL.txt")


class BuildPlatform(NamedTuple):
    engine_arch: str
    compiler: str
    compiler_binary: str
    make: str
    suffix: str
    python_target: str
    python_optimization: str
    cxx: str
    caissa_target: str


def build_platform() -> BuildPlatform:
    """Only native builds for the three supported desktop architectures."""
    target = (sys.platform, platform.machine().lower())
    if target == ("darwin", "arm64"):
        return BuildPlatform(
            "apple-silicon",
            "clang",
            "clang",
            "make",
            "",
            "aarch64-apple-darwin",
            "pgo+lto",
            "clang++",
            "neon",
        )
    if target in (("win32", "amd64"), ("win32", "x86_64")):
        return BuildPlatform(
            "x86-64-sse41-popcnt",
            "mingw",
            "g++",
            "mingw32-make",
            ".exe",
            "x86_64-pc-windows-msvc",
            "pgo",
            "g++",
            "sse4",
        )
    if target == ("linux", "x86_64"):
        return BuildPlatform(
            "x86-64-sse41-popcnt",
            "gcc",
            "g++",
            "make",
            "",
            "x86_64-unknown-linux-gnu",
            "pgo+lto",
            "g++",
            "sse4",
        )
    raise SystemExit("Server packaging requires macOS arm64, Windows x64 or Linux x64")


def run(*args: str) -> None:
    subprocess.run(args, cwd=ROOT, check=True)


def mingw_macros(compiler: str) -> str:
    """The predefined macros of a MinGW compiler after it reads <_mingw.h>."""
    return subprocess.check_output(
        [compiler, "-dM", "-E", "-x", "c++", "-"],
        cwd=ROOT,
        input="#include <_mingw.h>\n",
        text=True,
    )


def mingw_c_runtime(compiler: str) -> str:
    """The C runtime that the engines link: __MSVCRT_VERSION__, 0xE00 on UCRT64, 0x600 on MINGW64.

    MINGW64 and UCRT64 g++ print the same --version line, so only this macro tells them apart.
    """
    found = re.search(r"^#define __MSVCRT_VERSION__ (\S+)", mingw_macros(compiler), re.MULTILINE)
    if found is None:
        raise ValueError(f"No __MSVCRT_VERSION__ from {compiler}")
    return found.group(1)


def require_windows_compiler() -> None:
    """Windows engines need MSYS2 UCRT64's x64 g++, which targets the Universal C Runtime.

    MSYS2's MINGW64 g++ reports the same target but links the deprecated msvcrt.dll.
    """
    target = subprocess.check_output(["g++", "-dumpmachine"], cwd=ROOT, text=True).strip()
    macros = mingw_macros("g++")
    if (
        not target.startswith("x86_64-")
        or "mingw" not in target
        or re.search(r"^#define _UCRT\b", macros, re.MULTILINE) is None
    ):
        raise SystemExit("Windows engines require MSYS2 UCRT64 g++ on PATH")


def build_toolchain(target: BuildPlatform) -> dict[str, str]:
    """Observe the native build inputs, without claiming they are shipped components."""

    def output(*args: str) -> str:
        executable = shutil.which(args[0])
        if executable is None:
            raise ValueError(f"Build tool missing: {args[0]}")
        value = subprocess.check_output([executable, *args[1:]], cwd=ROOT, text=True).strip()
        if not value:
            raise ValueError(f"No build identity from {args[0]}")
        return value

    tools = {
        "uv": output("uv", "--version"),
        "python": ".".join(str(value) for value in sys.version_info[:3]),
        "python-build": (Path(sys.base_prefix) / "BUILD").read_text().strip(),
        "rustc": output("rustc", "-vV"),
        "cargo": output("cargo", "--version"),
        "node": output("node", "--version"),
        "pnpm": output("pnpm", "--version"),
        "cargo-about": output("cargo-about", "--version"),
        "engine-compiler": output(target.compiler_binary, "--version").splitlines()[0],
        "make": output(target.make, "--version").splitlines()[0],
        "os": platform.platform(),
    }
    for variable in ("ImageOS", "ImageVersion", "SOURCE_DATE_EPOCH", "PYTHONHASHSEED"):
        if value := os.environ.get(variable):
            tools[variable] = value
    if sys.platform == "darwin":
        tools["xcode"] = output("xcodebuild", "-version")
        tools["macos-sdk"] = output("xcrun", "--sdk", "macosx", "--show-sdk-version")
        tools["macos-sdk-build"] = output("xcrun", "--sdk", "macosx", "--show-sdk-build-version")
    elif sys.platform == "win32":
        tools["engine-c-runtime"] = mingw_c_runtime(target.compiler_binary)
        # The Rust MSVC target uses Visual Studio's tools, not the MinGW engine compiler.
        program_files = Path(os.environ["ProgramFiles(x86)"])
        vswhere = str(program_files / "Microsoft Visual Studio" / "Installer" / "vswhere.exe")
        options = (
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
        )
        tools["visual-studio"] = output(vswhere, *options, "-property", "installationVersion")
        installation = Path(output(vswhere, *options, "-property", "installationPath"))
        version_file = (
            installation / "VC" / "Auxiliary" / "Build" / "Microsoft.VCToolsVersion.default.txt"
        )
        tools["msvc-default-toolset"] = version_file.read_text().strip()
        sdk = program_files / "Windows Kits" / "10" / "Lib"
        # Installed SDK versions are an observation, not a claim about which one rustc selected.
        tools["windows-sdks-installed"] = ", ".join(
            sorted(p.name for p in sdk.iterdir() if p.is_dir())
        )
        if sdk_environment := os.environ.get("WindowsSDKVersion"):
            tools["windows-sdk-environment"] = sdk_environment.rstrip("\\/")
    else:
        distro = platform.freedesktop_os_release()
        tools["linux-distribution"] = f"{distro['ID']} {distro['VERSION_ID']}"
        tools["linker"] = output("ld", "--version").splitlines()[0]
    return tools


DOWNLOAD = re.compile(r"curl --fail --location --retry 3 (https://\S+) --output (\S+)")
CHECK = re.compile(r"echo '([0-9a-f]{64})  (\S+)' \| sha256sum --check")


def dockerfile_runs(dockerfile: str) -> list[list[str]]:
    """The && commands of every RUN in a stage the image build uses.

    Comment lines never count. A used stage is the final stage or one that a
    COPY --from names; a download in any other stage never reaches the image.
    """
    lines = [line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")]
    instructions = re.split(r"(?<!\\)\n", "\n".join(lines))
    stage = None
    runs: list[tuple[str | None, str]] = []
    used: set[str | None] = set()
    for instruction in instructions:
        joined = re.sub(r"\s*\\\n\s*", " ", instruction).strip()
        words = joined.split()
        if not words:
            continue
        keyword = words[0].upper()
        if keyword == "FROM":
            stage = words[3] if len(words) >= 4 and words[2].upper() == "AS" else None
        elif keyword == "COPY":
            used.update(
                word.removeprefix("--from=") for word in words if word.startswith("--from=")
            )
        elif keyword == "RUN":
            runs.append((stage, joined[len(words[0]) :]))
    used.add(stage)
    return [
        [command.strip() for command in text.split("&&")] for name, text in runs if name in used
    ]


def dockerfile_checks(dockerfile: str, name: str) -> list[tuple[str, str]]:
    """The (digest, path) of every exact SHA-256 check of a file of this name."""
    return [
        (match[1], match[2])
        for run in dockerfile_runs(dockerfile)
        for command in run
        if (match := CHECK.fullmatch(command)) and Path(match[2]).name == name
    ]


def dockerfile_digest(dockerfile: str, name: str) -> str:
    """The one SHA-256 the Dockerfile checks for a file of this name."""
    matches = dockerfile_checks(dockerfile, name)
    if len(matches) != 1:
        raise ValueError(f"Dockerfile pin missing: {name}")
    return matches[0][0]


def dockerfile_download_digest(dockerfile: str, name: str, url: str) -> str:
    """The SHA-256 of the one download of this file, checked later in its own RUN.

    The download and its check are exact commands in one && chain, so a
    neutralised check ("|| true") or a download in an unused stage never pins.
    This guards against drift, not a hostile Dockerfile: it reads command order,
    not shell control flow (a leading "false ;" is still accepted).
    """
    found = []
    for run in dockerfile_runs(dockerfile):
        for index, command in enumerate(run):
            download = DOWNLOAD.fullmatch(command)
            if download and Path(download[2]).name == name:
                checks = [
                    match[1]
                    for later in run[index + 1 :]
                    if (match := CHECK.fullmatch(later)) and match[2] == download[2]
                ]
                found.append((download[1], checks))
    if len(found) != 1 or found[0][0] != url or len(found[0][1]) != 1:
        raise ValueError(f"Dockerfile pin missing: {name}")
    return found[0][1][0]


def pinned_engine_files(dockerfile: str) -> dict[str, list[tuple[str, str, str]]]:
    """Use the container's authoritative pins; never accept an unchecked input."""
    return {
        engine: [
            (name, url, dockerfile_download_digest(dockerfile, name, url)) for name, url in files
        ]
        for engine, files in ENGINE_FILES.items()
    }


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def extract(archive_path: Path, destination: Path) -> Path:
    """Unpack a source archive safely and return its single top-level directory."""
    with tarfile.open(archive_path, "r:gz") as archive:
        roots = {Path(member.name).parts[0] for member in archive.getmembers()}
        if len(roots) != 1:
            raise ValueError(f"Source archive has no single top-level directory: {archive_path}")
        archive.extractall(destination, filter="data")
    return destination / roots.pop()


def replace_once(path: Path, old: str, new: str) -> None:
    """Edit pinned upstream source only where the expected text occurs exactly once."""
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(f"Expected one match in {path.name}: {old.splitlines()[0]}")
    path.write_text(text.replace(old, new), encoding="utf-8")


# The bundled engines a fresh desktop install selects: each profile is the
# image's, with its binary relative to the profile (resources/engines/).
BUNDLED_PROFILES = ("caissa", "arasan")


def desktop_profile(container_profile: str, binary: str) -> str:
    """The image's profile with ``binary_path`` beside it in the desktop resources."""
    line = re.compile(r'^binary_path = "[^"\n]+"$', re.MULTILINE)
    if len(line.findall(container_profile)) != 1:
        raise SystemExit("A bundled engine profile needs exactly one binary_path line")
    header = (
        "# Staged for the desktop app by scripts/build-server.py from the image's\n"
        "# profile below; only binary_path differs, relative to this file.\n"
    )
    return header + line.sub(f'binary_path = "../{binary}"', container_profile)


def makefile_list(makefile: str, variable: str) -> list[str]:
    """A plain `NAME = a b \\` list from an upstream makefile, continuation lines included."""
    match = re.search(rf"^{re.escape(variable)} = ((?:.*\\\n)*.*)$", makefile, re.MULTILINE)
    if match is None:
        raise ValueError(f"Makefile variable missing: {variable}")
    return match[1].replace("\\\n", " ").split()


def build_stockfish(
    target: BuildPlatform, engine: Path, source: Path, files: list[tuple[str, str, str]]
) -> list[str]:
    """Build one Stockfish version and return the executable and licence to stage."""
    (archive,) = [name for name, _, _ in files if name.endswith(".tar.gz")]
    tree = extract(engine / archive, source)
    for name, _, _ in files:
        if name.endswith(".nnue"):
            shutil.copy2(engine / name, tree / "src" / name)
    arch = target.engine_arch
    license_name = "Copying.txt"
    flags = []
    if engine.name == "stockfish11":
        # SF11 embeds __DATE__. Use the sf_11 commit time in every release build.
        flags.append("SOURCE_DATE_EPOCH=1579308277")
        license_name = "stockfish11-Copying.txt"
        arch = "x86-64"
        if sys.platform == "darwin":
            # SF11's general-64 still adds -m64 and Darwin's invalid -arch any.
            # Use native clang's target with SF11's portable 64-bit configuration.
            arch = "general-64"
            flags += [
                "CXXFLAGS=-std=c++11 -O3 -DNDEBUG -DIS_64BIT -DNO_PREFETCH -fno-exceptions",
                "LDFLAGS=-pthread",
            ]
    if sys.platform == "win32":
        # MSYS2 native g++ and windowless UCI pipes. Upstream MinGW adds -static.
        flags += ["COMPCXX=g++", "EXTRALDFLAGS=-Wl,--subsystem,windows"]
    run(
        target.make,
        "-C",
        str(tree / "src"),
        "-j2",
        "build",
        f"ARCH={arch}",
        f"COMP={target.compiler}",
        *flags,
    )
    binary = engine.name + target.suffix
    shutil.copy2(tree / "src" / f"stockfish{target.suffix}", engine / binary)
    shutil.copy2(tree / "Copying.txt", engine / license_name)
    return [binary, license_name]


def build_caissa(target: BuildPlatform, engine: Path, source: Path) -> None:
    """src/makefile build with the verified network embedded through EVALFILE."""
    tree = extract(engine / "caissa-2.0.tar.gz", source)
    networks = tree / "data" / "neuralNets"
    networks.mkdir(parents=True, exist_ok=True)
    shutil.copy2(engine / CAISSA_NETWORK, networks / CAISSA_NETWORK)
    command = [
        target.make,
        "-C",
        str(tree / "src"),
        target.caissa_target,
        f"CC={target.cxx}",
        # GNU make 3.81 (macOS) cannot read version.txt with $(file <).
        "VERSION=2.0",
        f"EVALFILE=../data/neuralNets/{CAISSA_NETWORK}",
    ]
    # The makefile's FLAGS ask for debug information (-g1), which holds the build's paths.
    # LIBS comes after FLAGS on the compiler's command line, so -g0 there wins.
    libraries = "-lpthread -g0"
    if sys.platform == "win32":
        # The makefile links MinGW builds statically; a GUI subsystem keeps the
        # child windowless while its CRT still receives the UCI pipes.
        libraries = "-pthread -Wl,--subsystem,windows -g0"
    command.append(f"LIBS={libraries}")
    if target.cxx == "clang++":
        makefile = (tree / "src" / "makefile").read_text(encoding="utf-8")
        match = re.search(r"^FLAGS = (.*)$", makefile, re.MULTILINE)
        if match is None:
            raise ValueError("Caissa makefile FLAGS missing")
        flags = match[1].split()
        for flag in CAISSA_GCC_ONLY_FLAGS:
            if flags.count(flag) != 1:
                raise ValueError(f"Caissa makefile FLAGS changed: {flag}")
            flags.remove(flag)
        # A command-line FLAGS also skips the makefile's g++-only `FLAGS +=`
        # (-fno-peel-loops), which matches "clang++" through findstring g++.
        command.append("FLAGS=" + " ".join(flags))
    run(*command)
    built = [path for path in (tree / "src").glob("caissa-2.0-*") if path.is_file()]
    if len(built) != 1:
        raise ValueError(f"Caissa build produced {len(built)} executables")
    shutil.copy2(built[0], engine / f"caissa{target.suffix}")
    shutil.copy2(tree / "LICENSE", engine / "LICENSE")
    shutil.copy2(tree / "src" / "backend" / "syzygy" / "LICENSE", engine / "Fathom-LICENSE")


def build_arasan(target: BuildPlatform, engine: Path, source: Path, dockerfile: str) -> None:
    """Compile the upstream Makefile's arasanx sources and flags in one compiler call.

    The Makefile itself needs bc, gawk and getconf for GCC and links with gold on
    Linux; the Windows runner's shell has none of them. Docker uses the Makefile.
    """
    tree = extract(engine / "arasan-v26.1.tar.gz", source)
    fathom = extract(engine / "fathom-c9c6fef0.tar.gz", source)
    shutil.copytree(fathom, tree / "src" / "syzygy", dirs_exist_ok=True)
    network = tree / "network" / ARASAN_NETWORK
    if sha256(network) != dockerfile_digest(dockerfile, ARASAN_NETWORK):
        raise ValueError(f"SHA-256 mismatch: {ARASAN_NETWORK}")
    src = tree / "src"
    if sys.platform == "win32":
        for name, old, new in ARASAN_MINGW_EDITS:
            replace_once(src / name, old, new)
    sources = makefile_list((src / "Makefile").read_text(encoding="utf-8"), "ARASANX_SOURCES")
    if sys.platform == "darwin":
        simd = ["-D_MAC", "-DSIMD", "-DNEON"]
        optimization = ["-O3", "-fno-rtti", "-DNDEBUG"]
        libraries = ["-lm"]
    else:
        # BUILD_TYPE=modern, the SSE4.1/POPCNT level of the Stockfish build.
        simd = ["-DSIMD", "-DSSE2", "-msse2", "-msse3", "-DUSE_POPCNT", "-DSSSE3", "-DSSE41"]
        simd += ["-mssse3", "-msse4.1", "-msse4.2", "-mpopcnt"]
        optimization = ["-Ofast", "-fno-rtti", "-fno-enforce-eh-specs", "-DNDEBUG"]
        libraries = (
            ["-static", "-Wl,--subsystem,windows"] if sys.platform == "win32" else ["-lm", "-lrt"]
        )
    binary = engine / f"arasan{target.suffix}"
    run(
        target.cxx,
        "-std=c++17",
        "-fno-strict-aliasing",
        "-DUSE_INTRINSICS",
        "-DUSE_ASM",
        "-DSYZYGY_TBS",
        "-D_64BIT",
        "-DSMP_STATS",
        "-DARASAN_VERSION=26.1",
        f"-DNETWORK={ARASAN_NETWORK}",
        f"-I{src}",
        f"-I{src / 'nnue'}",
        *simd,
        *optimization,
        "-pthread",
        *(str(src / name) for name in [*sources, "syzygy.cpp"]),
        "-x",
        "c++",
        str(src / "syzygy" / "src" / "tbprobe.c"),
        "-o",
        str(binary),
        *libraries,
    )
    shutil.copy2(network, engine / ARASAN_NETWORK)
    shutil.copy2(tree / "LICENSE", engine / "LICENSE")
    shutil.copy2(fathom / "LICENSE", engine / "Fathom-LICENSE")


def fetch_url(url: str, destination: BinaryIO) -> None:
    """Retry interrupted HTTPS transfers without weakening TLS verification."""
    request = urllib.request.Request(url, headers={"User-Agent": "Spot64-desktop-build"})
    for attempt in range(4):
        destination.seek(0)
        destination.truncate()
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                shutil.copyfileobj(response, destination)
            return
        except (OSError, http.client.HTTPException):
            if attempt == 3:
                raise
            time.sleep(2**attempt)


def download(url: str, destination: Path, expected: str) -> None:
    """Verify cached inputs too; only publish a complete, checked download."""
    if re.fullmatch(r"[0-9a-f]{64}", expected) is None:
        raise ValueError(f"Invalid SHA-256 pin: {destination.name}")
    if destination.is_file():
        with destination.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() == expected:
                return
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        with temporary.open("w+b") as output:
            fetch_url(url, output)
            output.seek(0)
            if hashlib.file_digest(output, "sha256").hexdigest() != expected:
                raise ValueError(f"SHA-256 mismatch: {destination.name}")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def python_notices() -> None:
    """Recover the exact managed interpreter's component notices on every OS."""
    import zstandard

    target = build_platform()
    build = (Path(sys.base_prefix) / "BUILD").read_text().strip()
    version = ".".join(str(value) for value in sys.version_info[:3])
    if re.fullmatch(r"[0-9]{8}", build) is None:
        raise ValueError("Managed Python has an invalid BUILD marker")
    name = (
        f"cpython-{version}+{build}-{target.python_target}-"
        f"{target.python_optimization}-full.tar.zst"
    )
    # Public release assets avoid GitHub API rate limits and require no token.
    base_url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{build}"
    checksums = io.BytesIO()
    fetch_url(f"{base_url}/SHA256SUMS", checksums)
    matches = [
        fields[0]
        for line in checksums.getvalue().decode("utf-8").splitlines()
        if len(fields := line.split()) == 2 and fields[1].removeprefix("*") == name
    ]
    if len(matches) != 1 or re.fullmatch(r"[0-9a-f]{64}", matches[0]) is None:
        raise ValueError(f"Python full archive has no unique SHA-256 digest: {name}")
    archive_path = STAGE / name
    download(f"{base_url}/{name}", archive_path, matches[0])
    output = STAGE / "python-licenses"
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir()
    count = 0
    with (
        archive_path.open("rb") as source,
        zstandard.ZstdDecompressor().stream_reader(source) as stream,
    ):
        with tarfile.open(fileobj=stream, mode="r|") as archive:
            for member in archive:
                if not member.isfile() or not member.name.startswith("python/licenses/"):
                    continue
                relative = Path(member.name).relative_to("python/licenses")
                if ".." in relative.parts:
                    raise ValueError("Unsafe Python license archive path")
                content = archive.extractfile(member)
                assert content is not None
                destination = output / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content.read())
                count += 1
    if not count:
        raise ValueError("Python full archive did not include component licenses")
    print(f"Python {version}+{build} component licenses: {count}", flush=True)


def normalize_rust_report(report: dict[str, Any], root: Path, cargo_home: Path) -> dict[str, Any]:
    """Replace only cargo-about's machine-local paths, preserving source and licence facts."""
    roots = ((cargo_home.resolve(), "/cargo"), (root.resolve(), "/spot64"))
    path_fields = {"manifest_path", "src_path", "source_path", "license_file", "readme", "path"}

    def normalize(value: Any, field: str = "") -> Any:
        if isinstance(value, dict):
            return {key: normalize(item, key) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item, field) for item in value]
        if not isinstance(value, str):
            return value
        for origin, label in roots:
            if (
                field in path_fields
                and (path := Path(value)).is_absolute()
                and path.is_relative_to(origin)
            ):
                return f"{label}/{path.relative_to(origin).as_posix()}"
            if field == "id":
                prefix = f"path+{origin.as_uri()}"
                if value.startswith((f"{prefix}/", f"{prefix}#")):
                    return f"path+file://{label}{value[len(prefix) :]}"
        return value

    normalized: dict[str, Any] = normalize(report)
    return normalized


def crate_key(package: dict[str, Any]) -> tuple[str, str, str]:
    return package["name"], package["version"], package.get("source") or ""


def rust_license_html(report: dict[str, Any], lock: dict[str, Any]) -> str:
    """Require a resolved expression and actual license text for every lock entry."""
    expected = {crate_key(package) for package in lock["package"]}
    declared = {
        crate_key(item["package"])
        for item in report["crates"]
        if item["license"].strip() and item["license"] not in ("NOASSERTION", "UNKNOWN")
    }
    covered = set()
    sections = []
    for license_entry in report["licenses"]:
        if not license_entry["text"].strip() or license_entry["id"] in (
            "",
            "NOASSERTION",
            "UNKNOWN",
        ):
            raise ValueError("Rust crate license text or SPDX identifier is unresolved")
        crates = sorted({crate_key(item["crate"]) for item in license_entry["used_by"]})
        covered.update(crates)
        users = "\n".join(
            f"<li>{html.escape(name)} {html.escape(version)}</li>" for name, version, _ in crates
        )
        sections.append(
            f"<section><h2>{html.escape(license_entry['id'])}</h2><ul>{users}</ul>"
            f"<pre>{html.escape(license_entry['text'])}</pre></section>"
        )
    if not expected or expected != declared or expected != covered:
        missing = sorted(expected - (declared & covered))
        unexpected = sorted((declared | covered) - expected)
        raise ValueError(
            f"Rust license coverage differs from Cargo.lock: missing={missing}, "
            f"unexpected={unexpected}"
        )
    inventory = "\n".join(
        f"<li>{html.escape(item['package']['name'])} "
        f"{html.escape(item['package']['version'])}: {html.escape(item['license'])}</li>"
        for item in report["crates"]
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        "<title>Spot64 Rust licenses</title>"
        "<style>pre{white-space:pre-wrap}body{max-width:80ch;margin:2rem auto}</style>"
        f"<h1>Rust crate licenses</h1><p>Generated by cargo-about {CARGO_ABOUT_VERSION}; "
        f"all {len(expected)} Cargo.lock packages verified, including build and "
        f"other-platform dependencies.</p><ul>{inventory}</ul>" + "\n".join(sections) + "</html>\n"
    )


def license_inventory_manifest(package: dict[str, Any], lock: dict[str, Any], source: Path) -> str:
    """Activate every locked crate for attribution, including unused optional crates."""
    lines = ["[package]"]
    for key in ("name", "version", "edition", "license"):
        lines.append(f"{key} = {json.dumps(package[key])}")
    lines.extend(
        [
            "[workspace]",
            "[[bin]]",
            f"name = {json.dumps(package['name'])}",
            f"path = {json.dumps(str(source))}",
            "[dependencies]",
        ]
    )
    for index, crate in enumerate(lock["package"]):
        if not crate.get("source"):
            if (crate["name"], crate["version"]) != (package["name"], package["version"]):
                raise ValueError("Unresolved local Rust license inventory package")
            continue
        if crate["source"] != "registry+https://github.com/rust-lang/crates.io-index":
            raise ValueError(f"Unsupported Rust license inventory source: {crate['source']}")
        lines.append(
            f"crate_{index} = {{ package = {json.dumps(crate['name'])}, "
            f"version = {json.dumps('=' + crate['version'])}, default-features = false }}"
        )
    return "\n".join(lines) + "\n"


def locked_inputs(lock: dict[str, Any]) -> set[tuple[str, str, str, str]]:
    return {(*crate_key(crate), crate.get("checksum", "")) for crate in lock["package"]}


def rust_notices() -> Path:
    """Pin the resolver and fail closed before staging any distribution resources."""
    version = subprocess.check_output(["cargo-about", "--version"], cwd=ROOT, text=True).strip()
    if version != f"cargo-about {CARGO_ABOUT_VERSION}":
        raise ValueError(f"Install cargo-about {CARGO_ABOUT_VERSION} with --locked")
    shell = ROOT / "apps" / "spot64-desktop" / "src-tauri"
    output = STAGE / "rust-notices"
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir()
    lock_path = shell / "Cargo.lock"
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    package = tomllib.loads((shell / "Cargo.toml").read_text(encoding="utf-8"))["package"]
    # cargo-about follows activated features, but Cargo.lock also records optional
    # crates that are not compiled. A metadata-only inventory activates all pins.
    # It never builds or changes the application's manifest or lockfile.
    inventory = STAGE / "rust-license-inventory"
    shutil.rmtree(inventory, ignore_errors=True)
    inventory.mkdir()
    manifest = inventory / "Cargo.toml"
    manifest.write_text(
        license_inventory_manifest(package, lock, shell / "src" / "main.rs"), encoding="utf-8"
    )
    shutil.copy2(lock_path, inventory / "Cargo.lock")
    subprocess.run(
        ["cargo", "metadata", "--format-version", "1", "--manifest-path", str(manifest)],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    inventory_lock = tomllib.loads((inventory / "Cargo.lock").read_text(encoding="utf-8"))
    if locked_inputs(lock) != locked_inputs(inventory_lock):
        raise ValueError("Rust license inventory changed the locked source/checksum inputs")
    report_path = output / "rust-licenses.json"
    run(
        "cargo-about",
        "generate",
        "--locked",
        "--workspace",
        "--fail",
        "--format",
        "json",
        "--manifest-path",
        str(manifest),
        "--config",
        str(shell / "about.toml"),
        "--output-file",
        str(report_path),
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    (output / "rust-licenses.html").write_text(rust_license_html(report, lock), encoding="utf-8")
    normalized = normalize_rust_report(
        report, ROOT, Path(os.environ.get("CARGO_HOME", str(Path.home() / ".cargo")))
    )
    report_path.write_text(
        json.dumps(normalized, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return output


def clean_frozen_metadata(server: Path) -> None:
    """Drop the install records that describe the build machine from the frozen copy.

    Our own packages lose their editable-install records. A third-party RECORD loses only the
    rows of files outside the package folder, such as command-line scripts: the app doesn't have
    them, and a script's hash depends on the checkout path. The rest of the metadata, including
    licence and version information, stays as it is.
    """
    for name in ("spot64", "chess_lesson_spec"):
        for metadata in (server / "_internal").glob(f"{name}-*.dist-info"):
            for file in ("RECORD", "direct_url.json", "uv_cache.json"):
                (metadata / file).unlink(missing_ok=True)
    for record in (server / "_internal").glob("*.dist-info/RECORD"):
        rows = record.read_bytes().splitlines(keepends=True)
        record.write_bytes(b"".join(row for row in rows if not row.startswith(b"../")))


def sort_base_library(server: Path) -> None:
    """Order base_library.zip by name: PyInstaller's own order can change between builds."""
    library = server / "_internal" / "base_library.zip"
    with zipfile.ZipFile(library) as archive:
        entries = [(info, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(library, "w") as archive:
        for info, content in sorted(entries, key=lambda entry: entry[0].filename):
            archive.writestr(info, content)


def main() -> None:
    target = build_platform()
    web = ROOT / "apps" / "spot64-web" / "dist" / "THIRD_PARTY_LICENSES.md"
    if not web.is_file():
        raise SystemExit("Build the web client first to include THIRD_PARTY_LICENSES.md")
    public = ROOT / "apps" / "spot64-web" / "public"
    for name in FONT_LICENSES:
        if not (public / "fonts" / name).is_file():
            raise SystemExit(f"Bundled font license missing: {name}")
    tools = [target.make, target.compiler_binary, target.cxx, "cargo-about"]
    if sys.platform == "darwin":
        tools.append("xcode-select")
    for tool in tools:
        if shutil.which(tool) is None:
            raise SystemExit(f"Required build tool missing: {tool}")
    if sys.platform == "darwin":
        run("xcode-select", "-p")
    elif sys.platform == "win32":
        require_windows_compiler()
    STAGE.mkdir(parents=True, exist_ok=True)
    toolchain = build_toolchain(target)
    dockerfile = (ROOT / "Dockerfile").read_text()
    pins = pinned_engine_files(dockerfile)
    for engine_name, files in pins.items():
        (STAGE / engine_name).mkdir(exist_ok=True)
        for name, url, digest in files:
            download(url, STAGE / engine_name / name, digest)
    source = STAGE / "source"
    shutil.rmtree(source, ignore_errors=True)
    source.mkdir()
    # Everything that accompanies each executable: pinned inputs, built files, licences.
    staged = {engine_name: [name for name, _, _ in files] for engine_name, files in pins.items()}
    for name in ("stockfish", "stockfish11"):
        staged[name] += build_stockfish(target, STAGE / name, source, pins[name])
    build_caissa(target, STAGE / "caissa", source)
    build_arasan(target, STAGE / "arasan", source, dockerfile)
    staged["caissa"] += [f"caissa{target.suffix}", "LICENSE", "Fathom-LICENSE"]
    staged["arasan"] += [f"arasan{target.suffix}", ARASAN_NETWORK, "LICENSE", "Fathom-LICENSE"]
    python_notices()
    rust = rust_notices()
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "spot64-server.spec")
    # Stage only complete build outputs; no system interpreter or PATH engine is needed at runtime.
    RESOURCES.mkdir(parents=True, exist_ok=True)
    for name in ("spot64-server", *staged, "engines", "notices"):
        shutil.rmtree(RESOURCES / name, ignore_errors=True)
    shutil.copytree(ROOT / "dist" / "spot64-server", RESOURCES / "spot64-server")
    clean_frozen_metadata(RESOURCES / "spot64-server")
    sort_base_library(RESOURCES / "spot64-server")
    for engine_name, names in staged.items():
        engine_resources = RESOURCES / (
            "stockfish" if engine_name == "stockfish11" else engine_name
        )
        engine_resources.mkdir(exist_ok=True)
        for name in names:
            shutil.copy2(STAGE / engine_name / name, engine_resources / name)
    profiles = RESOURCES / "engines"
    profiles.mkdir()
    for engine_name in BUNDLED_PROFILES:
        container = ROOT / "config" / "engines" / "container" / f"{engine_name}.toml"
        (profiles / f"{engine_name}.toml").write_text(
            desktop_profile(container.read_text(), f"{engine_name}/{engine_name}{target.suffix}")
        )
    notices = RESOURCES / "notices"
    notices.mkdir()
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / name, notices / name)
    shutil.copy2(web, notices / "WEB_THIRD_PARTY_LICENSES.md")
    for name in ("rust-licenses.html", "rust-licenses.json"):
        shutil.copy2(rust / name, notices / name)
    fonts = notices / "fonts"
    fonts.mkdir()
    for name in FONT_LICENSES:
        shutil.copy2(public / "fonts" / name, fonts / name)
    shutil.copy2(public / "lucide-LICENSE.txt", notices / "lucide-LICENSE.txt")
    print(f"Tauri resources ready: {RESOURCES}", flush=True)
    (STAGE / "toolchain.json").write_text(
        json.dumps(toolchain, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
