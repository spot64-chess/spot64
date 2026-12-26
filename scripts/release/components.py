"""Write the component list of one platform's desktop build as CycloneDX 1.5 JSON.

Run on the build runner after `scripts/build-server.py`, the web build and Tauri's bundle
step, with the build's own managed interpreter and environment:

    uv run --no-sync python scripts/release/components.py PLATFORM DIRECTORY

PLATFORM is `darwin-aarch64`, `windows-x86_64` or `linux-x86_64`; the list is written to
DIRECTORY as `spot64-<version>-<platform>.cdx.json` (`list_name`). The list describes what the
installer ships: the frozen server's Python distributions (by their copied metadata and by the
code in its module archive), its interpreter with the libraries built into it, the Rust crates
of the desktop shell's licence inventory, the web client's bundled packages, service worker
code and assets, the engines with their networks and pinned sources, and on Linux the
distribution's libraries the installers bundle (from the AppImage's AppDir and the package
database), each with its copyright file, a link to its source and the licence texts it names.
It reads files only; it never executes anything from the build. The same inputs
give the same bytes.
"""

from __future__ import annotations

import fnmatch
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import re
import sys
import tarfile
import tomllib
import uuid
from collections.abc import Iterable
from email.message import Message
from email.parser import Parser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
RESOURCES = Path("apps/spot64-desktop/resources")
WEB = Path("apps/spot64-web/dist")
APPIMAGE = SHELL / "target" / "release" / "bundle" / "appimage"
# The Linux build runner's package database, for the system libraries an installer bundles.
DPKG = Path("/var/lib/dpkg")
DOCS = Path("/usr/share/doc")
# The full texts of common licences, which the packages' copyright files name by path.
COMMON_LICENCES = Path("/usr/share/common-licenses")
COMMON_LICENCE = re.compile(r"/usr/share/common-licenses/([\w.+-]*\w)")
OS_RELEASE = Path("/etc/os-release")
THIRTY_TWO_BIT = re.compile(r"/(lib32|libx32|i386-linux-gnu)/")
PLATFORMS = {"darwin-aarch64": "", "windows-x86_64": ".exe", "linux-x86_64": ""}
LICENSE = "GPL-3.0-or-later"
# Engine name, the tag prefix its pinned source archive's version follows, licence
# (THIRD_PARTY_NOTICES.md) and source repository. The licence covers each engine's whole
# distribution, its networks included.
ENGINES = {
    "stockfish": (
        "Stockfish",
        "sf_",
        "GPL-3.0-or-later",
        "https://github.com/official-stockfish/Stockfish",
    ),
    "stockfish11": (
        "Stockfish 11",
        "sf_",
        "GPL-3.0-or-later",
        "https://github.com/official-stockfish/Stockfish",
    ),
    "caissa": ("Caissa", "", "MIT", "https://github.com/Witek902/Caissa"),
    "arasan": ("Arasan", "v", "MIT", "https://github.com/jdart1/arasan-chess"),
}
# Networks that ship beside an engine but come from inside its source archive.
INNER_NETWORKS = {"arasan": ("arasanv8-20261005.nnue",)}
FATHOM = ("fathom-", "Fathom", "MIT", "https://github.com/jdart1/Fathom")
# The generator author permits redistributing its tablebase data, not arbitrary
# files with the same extensions. The shipped files are the manifest's bundled
# set, each verified against the mirror's SHA-256 and the author's checksums.
SYZYGY_TERMS = (
    "https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398"
    "/README.md#terms-of-use"
)
SYZYGY_SHA256 = {
    entry["name"]: entry["sha256"]
    for entry in json.loads(
        (ROOT / "src/spot64/content/tablebases/manifest.json").read_text(encoding="utf-8")
    )["files"]
    if entry["set"] == "bundled"
}
# The licence files python-build-standalone ships for the libraries it builds CPython with:
# display name, SPDX licence where the file is plainly that licence (else the shipped file is
# named), and the libraries each covers, as PYTHON.json names their links.
INTERPRETER_LIBRARIES: dict[str, tuple[str, str | None, tuple[str, ...]]] = {
    "bdb": ("Berkeley DB", None, ("db",)),
    "bzip2": ("bzip2", "bzip2-1.0.6", ("bz2",)),
    "expat": ("Expat", "MIT", ("expat",)),
    "libX11": ("libX11", None, ("X11",)),
    "libXau": ("libXau", None, ("Xau",)),
    "libedit": ("libedit", None, ("edit",)),
    "libffi": ("libffi", "MIT", ("ffi", "libffi-*")),
    "liblzma": ("liblzma", "0BSD", ("lzma",)),
    "libuuid": ("libuuid", None, ("uuid",)),
    "libxcb": ("libxcb", None, ("xcb",)),
    "mpdecimal": ("mpdecimal", "BSD-2-Clause", ("mpdec",)),
    "ncurses": ("ncurses", None, ("ncurses*", "panel*")),
    "openssl-1.1": ("OpenSSL", "OpenSSL", ("crypto", "ssl", "libcrypto-*", "libssl-*")),
    "openssl-3": ("OpenSSL", "Apache-2.0", ("crypto", "ssl", "libcrypto-*", "libssl-*")),
    "sqlite": ("SQLite", None, ("sqlite3",)),
    "tcl": ("Tcl/Tk", "TCL", ("tcl*", "tk*")),
    "tix": ("Tix", None, ("tix*",)),
    "zlib": ("zlib", "Zlib", ("z", "zlib*")),
    "zlib-ng": ("zlib-ng", "Zlib", ("z", "zlib*")),
    "zstd": ("zstd", None, ("zstd",)),
}
# Extensions CPython builds from its own copy of a library where PYTHON.json names no licence
# for them (Windows), with that library's licence keys; zlib is one of the two alternatives.
OWN_SOURCE_LIBRARIES = {
    "zlib": ("zlib", "zlib-ng"),
    "pyexpat": ("expat",),
    "_elementtree": ("expat",),
    "_decimal": ("mpdecimal",),
}
# Python distributions whose metadata states no SPDX expression, with their project's licence.
PYTHON_LICENSES = {"pyinstaller": "GPL-2.0-or-later WITH Bootloader-exception"}
# Windows: the DLLs PyInstaller copies beside the frozen server. The interpreter's own belong
# to CPython and the libraries listed with it; Microsoft's C and C++ runtimes are listed here.
INTERPRETER_DLLS = (
    "python3*.dll",
    "libcrypto-*.dll",
    "libssl-*.dll",
    "libffi-*.dll",
    "sqlite3.dll",
    "tcl*.dll",
    "tk*.dll",
    "zlib*.dll",
)
WINDOWS_RUNTIMES = (
    (
        "Microsoft Visual C++ Redistributable",
        "Microsoft Visual Studio distributable code terms",
        ("msvcp140*.dll", "vcruntime140*.dll"),
    ),
    (
        "Microsoft Universal C Runtime",
        "Microsoft Windows SDK distributable code terms",
        ("ucrtbase.dll", "api-ms-win-*.dll"),
    ),
)
# Modules PyInstaller itself adds to the frozen server's archive.
FREEZER_MODULES = re.compile(r"_sysconfigdata_[\w-]*|pyimod\d+_\w+|pyi_\w+")
# Workbox modules mark themselves in the service worker the web build generates.
WORKBOX = re.compile(r"workbox:([a-z-]+):[0-9.]+")
# Web client assets outside the package manager, as named in THIRD_PARTY_NOTICES.md (and, for
# the piece sets, apps/spot64-web/public/pieces/NOTICE.txt), with the shipped paths each covers.
ASSETS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Inter", "OFL-1.1", ("fonts/inter-*",)),
    ("Playfair Display", "OFL-1.1", ("fonts/playfair-display-*",)),
    ("Host Grotesk", "OFL-1.1", ("fonts/host-grotesk-*",)),
    ("JetBrains Mono", "OFL-1.1", ("fonts/jetbrains-mono*",)),
    ("Lucide interface icons", "ISC AND MIT", ("lucide-LICENSE.txt",)),
    ("Wooden Staunton pieces", "GPL-2.0-or-later", ("pieces/wood/*",)),
    ("Staunton (cburnett) pieces", "GPL-2.0-or-later", ("pieces/cburnett/*",)),
    ("Merida pieces", "GPL-2.0-or-later", ("pieces/merida/*",)),
    ("Chessnut pieces", "Apache-2.0", ("pieces/chessnut/*",)),
    ("Spatial pieces", "MIT", ("pieces/spatial/*",)),
    ("Firi pieces", "CC-BY-4.0", ("pieces/firi/*",)),
    ("mpchess pieces", "GPL-3.0-or-later", ("pieces/mpchess/*",)),
    ("Sophia pieces", "W3C", ("pieces/sophia/*",)),
    ("Notation figurines", "GPL-2.0-or-later", ("pieces/figurines/*",)),
    ("Satin Wood Staunton pieces", "GPL-3.0-or-later", ("pieces/satin-wood/*",)),
    ("Ivory and Charcoal Staunton pieces", "GPL-3.0-or-later", ("pieces/staunton-ivory/*",)),
    ("Porcelain and Navy Staunton pieces", "GPL-3.0-or-later", ("pieces/porcelain-and-navy/*",)),
    ("Maple and Mahogany Staunton pieces", "GPL-3.0-or-later", ("pieces/maple-and-mahogany/*",)),
    ("Deep Sea pieces", "GPL-3.0-or-later", ("pieces/deep-sea/*",)),
    ("Arcade Robots pieces", "GPL-3.0-or-later", ("pieces/arcade-robots/*",)),
    ("Material board textures", "CC0-1.0", ("boards/*", "textures/board-*")),
)
# Shipped web files that belong to a listed asset only through its notice, not its pattern.
ASSET_NOTICES = (
    "pieces/NOTICE.txt",
    "pieces/UPSTREAM-COPYING.txt",
    "pieces/*.txt",
    "fonts/*-OFL.txt",
)
WEB_HEADING = re.compile(r"## (\S+) - (\S+) \((.+)\)")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def hashes(*paths: Path) -> list[dict[str, str]]:
    return [{"alg": "SHA-256", "content": sha256(path)} for path in paths]


def licenses(expression: str | None, *names: str) -> list[dict[str, Any]]:
    """An SPDX expression, or else each named licence the metadata states, all of which apply."""
    if expression:
        return [{"expression": expression}]
    return [{"license": {"name": name}} for name in names]


def build_server_module(root: Path) -> Any:
    """`scripts/build-server.py`, for the Dockerfile pins it builds the engines from."""
    spec = importlib.util.spec_from_file_location(
        "build_server", root / "scripts" / "build-server.py"
    )
    if spec is None or spec.loader is None:
        raise ValueError("scripts/build-server.py cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release_version(root: Path) -> str:
    version = json.loads((root / SHELL / "tauri.conf.json").read_text(encoding="utf-8"))["version"]
    if not isinstance(version, str) or not version:
        raise ValueError("tauri.conf.json has no version")
    return version


def library_versions() -> dict[str, str]:
    """The versions of the libraries built into this interpreter that it reports itself."""
    import decimal
    import pyexpat
    import sqlite3
    import ssl
    import zlib

    # OPENSSL_VERSION_INFO cannot tell 3.5.0 from 3.5.9; the version string can.
    openssl = ssl.OPENSSL_VERSION.split()[1]
    return {
        "openssl-3" if openssl.startswith("3.") else "openssl-1.1": openssl,
        "sqlite": sqlite3.sqlite_version,
        "zlib-ng" if "zlib-ng" in zlib.ZLIB_RUNTIME_VERSION else "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "expat": pyexpat.EXPAT_VERSION.removeprefix("expat_"),
        "mpdecimal": str(getattr(decimal, "__libmpdec_version__")),
    }


def interpreter_build(stage: Path, version: str, build: str) -> dict[str, Any]:
    """PYTHON.json of the python-build-standalone archive build-server.py downloaded and
    verified for this interpreter: which extensions it builds in and which libraries each
    links, statically, dynamically or from the system."""
    archives = sorted(stage.glob(f"cpython-{version}+{build}-*-full.tar.zst"))
    if len(archives) != 1:
        raise ValueError(f"Expected build-server.py's CPython {version}+{build} archive")
    zstandard = importlib.import_module("zstandard")
    with (
        archives[0].open("rb") as source,
        zstandard.ZstdDecompressor().stream_reader(source) as stream,
        tarfile.open(fileobj=stream, mode="r|") as archive,
    ):
        for member in archive:
            if member.name == "python/PYTHON.json":
                content = archive.extractfile(member)
                if content is not None:
                    document = json.load(content)
                    if isinstance(document, dict):
                        return document
    raise ValueError(f"No PYTHON.json in {archives[0].name}")


def interpreter_libraries(
    build: dict[str, Any], shipped: set[str], reported: set[str]
) -> list[str]:
    """The licence keys of the libraries the frozen interpreter carries: those of every
    extension built into libpython or shipped as its own file, leaving out a library the
    extension only takes from the operating system. An extension PYTHON.json names no licence
    for is built from CPython's own copy of its library (Windows)."""
    keys: set[str] = set()
    for name, variants in build["build_info"]["extensions"].items():
        extension = variants[0]
        shared = extension.get("shared_lib")
        if shared and PurePosixPath(shared).name.lower() not in shipped:
            continue
        links = extension.get("links", [])
        system_only = all(link.get("system") or link.get("framework") for link in links)
        if not extension.get("license_paths"):
            keys.update(OWN_SOURCE_LIBRARIES.get(name, ()))
        for path in extension.get("license_paths", []):
            key = PurePosixPath(path).name.removeprefix("LICENSE.").removesuffix(".txt")
            if key not in INTERPRETER_LIBRARIES:
                raise ValueError(f"CPython extension {name} has an unknown licence file: {key}")
            covered = [
                link
                for link in links
                if any(fnmatch.fnmatchcase(link["name"], p) for p in INTERPRETER_LIBRARIES[key][2])
            ]
            # A library taken from the system: its own links are, or nothing names it and the
            # extension links nothing but system libraries.
            if covered and all(link.get("system") or link.get("framework") for link in covered):
                continue
            if not covered and links and system_only:
                continue
            keys.add(key)
    # An extension names both of two alternatives; the interpreter reports which it has.
    for alternatives in (("openssl-1.1", "openssl-3"), ("zlib", "zlib-ng")):
        if set(alternatives) <= keys:
            keys -= {key for key in alternatives if key not in reported}
    return sorted(keys)


def interpreter(server: Path, stage: Path) -> dict[str, Any]:
    """The managed CPython the frozen server was built with (python-build-standalone), with
    each library built into the parts of it the server ships."""
    marker = Path(sys.base_prefix) / "BUILD"
    if not marker.is_file():
        raise ValueError("Run with the build's managed Python (python-build-standalone)")
    build = marker.read_text(encoding="utf-8").strip()
    version = ".".join(str(part) for part in sys.version_info[:3])
    versions = library_versions()
    shipped = {path.name.lower() for path in server.rglob("*") if path.is_file()}
    build_info = interpreter_build(stage, version, build)
    parts = []
    for key in interpreter_libraries(build_info, shipped, set(versions)):
        name, expression, _ = INTERPRETER_LIBRARIES[key]
        part: dict[str, Any] = {"type": "library", "name": name}
        if key in versions:
            part["version"] = versions[key]
        notice = f"_internal/notices/python/components/LICENSE.{key}.txt"
        part["licenses"] = licenses(expression, f"See {notice} in the frozen server")
        parts.append(part)
    return {
        "type": "application",
        "name": "CPython",
        "version": version,
        "purl": f"pkg:generic/cpython@{version}?build={build}",
        "licenses": licenses("Python-2.0"),
        "properties": [{"name": "spot64:python-build-standalone", "value": build}],
        "components": parts,
    }


def normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def bundled_modules(executable: Path) -> set[str]:
    """The top-level modules in the frozen server's archive (PyInstaller's PYZ), which holds
    code whose distribution metadata PyInstaller does not copy."""
    readers = importlib.import_module("PyInstaller.archive.readers")
    archive = readers.CArchiveReader(str(executable))
    embedded = [name for name, entry in archive.toc.items() if entry[-1] == "z"]
    if len(embedded) != 1:
        raise ValueError(f"Expected one module archive in {executable}")
    return {str(name).split(".")[0] for name in archive.open_embedded_archive(embedded[0]).toc}


def python_component(metadata: Message) -> dict[str, Any]:
    name, version = metadata["Name"], metadata["Version"]
    if not name or not version:
        raise ValueError(f"Incomplete metadata: {name or '(no name)'}")
    declared = (metadata["License"] or "").strip()
    classifiers = [
        value.split(" :: ")[-1]
        for value in metadata.get_all("Classifier") or []
        if value.startswith("License :: ")
    ]
    # A multi-line License field is the licence text, not its name.
    names = [declared] if declared and "\n" not in declared else classifiers
    expression = metadata["License-Expression"] or PYTHON_LICENSES.get(normalized(name))
    return {
        "type": "library",
        "name": name,
        "version": version,
        "purl": f"pkg:pypi/{normalized(name)}@{version}",
        "licenses": licenses(expression, *names),
    }


def python_distributions(server: Path, executable: Path) -> list[dict[str, Any]]:
    """Every distribution whose metadata PyInstaller copied into the frozen server, and every
    distribution of this build's environment whose code is in the server's module archive."""
    found = sorted(server.rglob("*.dist-info"))
    if not found:
        raise ValueError(f"No Python distribution metadata in {server}")
    shipped: dict[str, Message] = {}
    for directory in found:
        metadata = Parser().parsestr(
            (directory / "METADATA").read_text(encoding="utf-8"), headersonly=True
        )
        shipped[normalized(metadata["Name"] or directory.name)] = metadata
    owners = importlib.metadata.packages_distributions()
    for module in sorted(bundled_modules(executable)):
        if module in sys.stdlib_module_names or FREEZER_MODULES.fullmatch(module):
            continue
        if module not in owners and normalized(module) not in shipped:
            raise ValueError(f"The frozen server's module {module} belongs to no distribution")
        for owner in owners.get(module, []):
            if normalized(owner) not in shipped:
                text = importlib.metadata.distribution(owner).read_text("METADATA") or ""
                shipped[normalized(owner)] = Parser().parsestr(text, headersonly=True)
    return [
        python_component(metadata) for key, metadata in sorted(shipped.items()) if key != "spot64"
    ]


def rust_crates(notices: Path, lock_path: Path) -> list[dict[str, Any]]:
    """The desktop shell's crates from the cargo-about inventory, with Cargo.lock checksums.

    The inventory covers every locked crate for every target, not only those compiled for
    this platform; build-server.py builds the shipped notices from the same inventory.
    """
    report = json.loads((notices / "rust-licenses.json").read_text(encoding="utf-8"))
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    checksums = {
        (package["name"], package["version"], package.get("source")): package.get("checksum")
        for package in lock["package"]
    }
    components = []
    for crate in report["crates"]:
        package = crate["package"]
        if package["source"] is None:
            continue  # The desktop shell itself is Spot64.
        checksum = checksums.get((package["name"], package["version"], package["source"]))
        component: dict[str, Any] = {
            "type": "library",
            "name": package["name"],
            "version": package["version"],
            "purl": f"pkg:cargo/{package['name']}@{package['version']}",
            "licenses": licenses(package["license"]),
        }
        if checksum:
            component["hashes"] = [{"alg": "SHA-256", "content": checksum}]
        components.append(component)
    if not components:
        raise ValueError("The Rust licence inventory lists no crates")
    return components


def web_packages(notices: Path) -> list[dict[str, Any]]:
    """The packages Vite bundled into the web client, from its generated licence list."""
    components = []
    for line in (notices / "WEB_THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith("## "):
            continue
        match = WEB_HEADING.fullmatch(line)
        if not match:
            raise ValueError(f"Unexpected web licence heading: {line}")
        name, version, expression = match.groups()
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:npm/{quote(name, safe='/')}@{version}",
                "licenses": licenses(expression),
            }
        )
    if not components:
        raise ValueError("The web client's licence list names no packages")
    return components


def service_worker_packages(root: Path, web: Path, listed: set[str]) -> list[dict[str, Any]]:
    """The Workbox packages whose code the web build put into the service worker. Vite's
    licence list does not name them; their versions and licences come from node_modules."""
    modules = {
        f"workbox-{match}"
        for path in sorted(web.rglob("*.js"))
        for match in WORKBOX.findall(path.read_text(encoding="utf-8", errors="replace"))
    }
    components = []
    for package in sorted(modules - listed):
        installed = sorted((root / "node_modules" / ".pnpm").glob(f"{package}@*"))
        if len(installed) != 1:
            raise ValueError(f"Expected one installed {package} for the service worker")
        manifest = json.loads(
            (installed[0] / "node_modules" / package / "package.json").read_text(encoding="utf-8")
        )
        components.append(
            {
                "type": "library",
                "name": package,
                "version": manifest["version"],
                "purl": f"pkg:npm/{package}@{manifest['version']}",
                "licenses": licenses(manifest["license"]),
            }
        )
    return components


def source_version(key: str, prefix: str, pins: list[tuple[str, str, str]]) -> str:
    """An engine's version, from the tag of the one source archive its build is pinned to."""
    archives = [
        file_name
        for file_name, _, _ in pins
        if file_name.endswith(".tar.gz") and not file_name.startswith(FATHOM[0])
    ]
    stem = f"{key}-{prefix}"
    if len(archives) != 1 or not archives[0].startswith(stem):
        raise ValueError(f"Expected one {stem}<version>.tar.gz source pin: {archives}")
    return archives[0].removeprefix(stem).removesuffix(".tar.gz")


def source_reference(url: str, digest: str) -> dict[str, Any]:
    return {"type": "distribution", "url": url, "hashes": [{"alg": "SHA-256", "content": digest}]}


def engines(
    resources: Path,
    suffix: str,
    pins: dict[str, list[tuple[str, str, str]]],
    appimage: Path | None = None,
) -> list[dict[str, Any]]:
    """Each bundled engine with its executable, networks and SHA-256-pinned sources."""
    components = []
    for key, (name, prefix, expression, repository) in ENGINES.items():
        directory = resources / ("stockfish" if key == "stockfish11" else key)
        executable = directory / f"{key}{suffix}"
        if not executable.is_file():
            raise ValueError(f"Missing bundled engine: {executable}")
        networks = [
            (file_name, url, digest)
            for file_name, url, digest in pins[key]
            if file_name.endswith((".nnue", ".pnn"))
        ]
        parts = [
            {"type": "file", "name": file_name, "hashes": hashes(directory / file_name)}
            for file_name in sorted(
                [file_name for file_name, _, _ in networks] + list(INNER_NETWORKS.get(key, ()))
            )
        ]
        binary_hash = hashes(executable)
        if appimage is not None:
            # The deb copies the staged bytes. Linuxdeploy can rewrite the ELF
            # library search path, so record the executable shipped in the AppImage too.
            installed = appimage / executable.relative_to(resources)
            installed_hash = hashes(installed)
            if installed_hash != binary_hash:
                parts.append(
                    {
                        "type": "file",
                        "name": installed.name,
                        "hashes": installed_hash,
                        "properties": [{"name": "spot64:installer", "value": "AppImage"}],
                    }
                )
        references = [{"type": "vcs", "url": repository}] + [
            source_reference(url, digest)
            for file_name, url, digest in pins[key]
            if file_name.endswith(".tar.gz") and not file_name.startswith(FATHOM[0])
        ]
        components.append(
            {
                "type": "application",
                "name": name,
                "version": source_version(directory.name, prefix, pins[key]),
                "licenses": licenses(expression),
                "hashes": binary_hash,
                "externalReferences": references,
                "components": parts,
            }
        )
        for file_name, url, digest in pins[key]:
            if file_name.startswith(FATHOM[0]) and file_name.endswith(".tar.gz"):
                commit = file_name.removeprefix(FATHOM[0]).removesuffix(".tar.gz")
                components.append(
                    {
                        "type": "library",
                        "name": FATHOM[1],
                        "version": commit,
                        "licenses": licenses(FATHOM[2]),
                        "externalReferences": [
                            {"type": "vcs", "url": FATHOM[3]},
                            source_reference(url, digest),
                        ],
                    }
                )
    return components


def matching(files: Iterable[str], patterns: Iterable[str]) -> list[str]:
    return sorted(path for path in files if any(fnmatch.fnmatchcase(path, p) for p in patterns))


def web_assets(web: Path) -> list[dict[str, Any]]:
    """The web client's separately licensed assets; every shipped font, piece and texture
    file must belong to one, so a new set cannot ship unlisted."""
    shipped = [path.relative_to(web).as_posix() for path in web.rglob("*") if path.is_file()]
    covered: set[str] = set(matching(shipped, ASSET_NOTICES))
    components = []
    for name, expression, patterns in ASSETS:
        files = matching(shipped, patterns)
        if not files:
            raise ValueError(f"{name} is listed but not in the web build")
        covered.update(files)
        components.append(
            {
                "type": "file",
                "name": name,
                "licenses": licenses(expression),
                "properties": [
                    {"name": "spot64:web-path", "value": pattern} for pattern in patterns
                ],
            }
        )
    guarded = matching(shipped, ("fonts/*", "pieces/*", "boards/*", "textures/board-*"))
    unlisted = sorted(set(guarded) - covered)
    if unlisted:
        raise ValueError(f"Shipped web assets with no listed licence: {', '.join(unlisted)}")
    return components


def server_data(server: Path) -> list[dict[str, Any]]:
    """The verified Syzygy data files and the author's non-SPDX redistribution terms."""
    components = []
    for path in sorted(server.rglob("content/tablebases/*.rtb[wz]")):
        digest = sha256(path)
        if SYZYGY_SHA256.get(path.name) != digest:
            raise ValueError(f"Syzygy tablebase {path.name} has no verified licence record")
        components.append(
            {
                "type": "file",
                "name": f"Syzygy {path.name}",
                "hashes": [{"alg": "SHA-256", "content": digest}],
                "properties": [
                    {"name": "spot64:server-path", "value": f"content/tablebases/{path.name}"}
                ],
                "licenses": [
                    {
                        "license": {
                            "name": (
                                "All tablebase files generated using this generator "
                                "may be freely redistributed."
                            ),
                            "url": SYZYGY_TERMS,
                        }
                    }
                ],
            }
        )
    return components


def version_resource_leaves(pe: Any, resource_index: int, error: str) -> list[tuple[int, int]]:
    """Check coverage of pefile's resource tree, including entries it may skip."""
    resource = pe.OPTIONAL_HEADER.DATA_DIRECTORY[resource_index]
    base = resource.VirtualAddress
    size = resource.Size
    if not base or size < 16 or len(pe.get_data(base, size)) != size:
        raise ValueError(error)

    def check_extent(offset: int, length: int) -> int:
        if offset < 0 or length <= 0 or offset + length > size:
            raise ValueError(error)
        file_offset: int = pe.get_offset_from_rva(base + offset)
        return file_offset

    def entries(directory: Any, offset: int) -> list[Any]:
        header = directory.struct
        count = header.NumberOfNamedEntries + header.NumberOfIdEntries
        if (
            header.get_file_offset() != check_extent(offset, 16 + 8 * count)
            or len(directory.entries) != count
        ):
            raise ValueError(error)
        for index, entry in enumerate(directory.entries):
            if entry.struct.get_file_offset() != check_extent(offset + 16 + 8 * index, 8):
                raise ValueError(error)
        result: list[Any] = directory.entries
        return result

    leaves: list[tuple[int, int]] = []
    for version in entries(pe.DIRECTORY_ENTRY_RESOURCE, 0):
        if version.struct.Name != 16:  # RT_VERSION
            continue
        names = entries(version.directory, version.struct.OffsetToDirectory)
        if not names:
            raise ValueError(error)
        for name in names:
            languages = entries(name.directory, name.struct.OffsetToDirectory)
            if not languages:
                raise ValueError(error)
            for language in languages:
                leaf = language.data.struct
                if leaf.get_file_offset() != check_extent(language.struct.OffsetToDirectory, 16):
                    raise ValueError(error)
                start = check_extent(leaf.OffsetToData - base, leaf.Size)
                leaves.append((start, leaf.Size))
    if len({start for start, _ in leaves}) != len(leaves):
        raise ValueError(error)
    return leaves


def dll_file_version(path: Path) -> str:
    """Read the shipped PE's numeric file version, not its product or host version."""
    pefile = importlib.import_module("pefile")
    error = f"Missing or malformed VS_FIXEDFILEINFO file version: {path.name}"
    try:
        with pefile.PE(str(path), fast_load=True) as pe:
            resource_index = pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]
            pe.parse_data_directories(directories=[resource_index])
            leaves = version_resource_leaves(pe, resource_index, error)
            headers = getattr(pe, "VS_VERSIONINFO", [])
            records = getattr(pe, "VS_FIXEDFILEINFO", [])
            if not leaves or len(leaves) != len(headers) or len(leaves) != len(records):
                raise ValueError(error)
            versions = set()
            for (start, size), header, record in zip(leaves, headers, records, strict=True):
                ms, ls = record.FileVersionMS, record.FileVersionLS
                if (
                    header.ValueLength != 52
                    or header.Type != 0
                    or not 92 <= header.Length <= size
                    or header.get_file_offset() != start
                    or record.get_file_offset() != start + 40
                    or record.Signature != 0xFEEF04BD
                    or record.StrucVersion != 0x00010000
                    or any(
                        type(value) is not int or not 0 <= value <= 0xFFFFFFFF for value in (ms, ls)
                    )
                ):
                    raise ValueError(error)
                versions.add(f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}")
            if len(versions) != 1:
                raise ValueError(error)
            return versions.pop()
    except (pefile.PEFormatError, AttributeError, IndexError) as exc:
        raise ValueError(error) from exc


def windows_runtimes(server: Path) -> list[dict[str, Any]]:
    """Windows: Microsoft's C and C++ runtime DLLs the frozen server carries, grouped by
    their actual file versions. A DLL that is neither the interpreter's nor a runtime's
    stops the list."""
    shipped = {path.name.lower(): path for path in (server / "_internal").glob("*.dll")}
    unknown = sorted(
        name
        for name in shipped
        if not matching([name], INTERPRETER_DLLS)
        and not any(matching([name], patterns) for _, _, patterns in WINDOWS_RUNTIMES)
    )
    if unknown:
        raise ValueError(f"DLLs beside the frozen server with no listed component: {unknown}")
    components = []
    for name, terms, patterns in WINDOWS_RUNTIMES:
        groups: dict[str, list[dict[str, Any]]] = {}
        for file in matching(shipped, patterns):
            path = shipped[file]
            version = dll_file_version(path)
            groups.setdefault(version, []).append(
                {
                    "type": "file",
                    "name": path.name,
                    "version": version,
                    "hashes": hashes(path),
                }
            )
        for version, files in sorted(groups.items()):
            components.append(
                {
                    "type": "library",
                    "name": name,
                    "version": version,
                    "licenses": licenses(None, terms),
                    "components": files,
                }
            )
    return components


def installed_packages() -> tuple[dict[str, set[tuple[str, str]]], dict[str, tuple[str, str]]]:
    """From the package database: the packages and paths installing each file name (32-bit
    library directories left out), and each installed package's version and architecture."""
    owners: dict[str, set[tuple[str, str]]] = {}
    for listing in (DPKG / "info").glob("*.list"):
        package = listing.stem.split(":")[0]
        for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
            if not THIRTY_TWO_BIT.search(line):
                owners.setdefault(PurePosixPath(line).name, set()).add((package, line))
    versions: dict[str, tuple[str, str]] = {}
    status = (DPKG / "status").read_text(encoding="utf-8", errors="replace")
    for stanza in status.split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in stanza.splitlines() if re.match(r"[A-Z][\w-]*: ", line)
        )
        if fields.get("Status") == "install ok installed":
            versions[fields["Package"]] = (fields["Version"], fields["Architecture"])
    return owners, versions


def text_licence(name: str, text: str) -> dict[str, Any]:
    return {"license": {"name": name, "text": {"contentType": "text/plain", "content": text}}}


def debian_licences(package: str, distribution: str) -> tuple[list[dict[str, Any]], str]:
    """The licences a package's machine-readable copyright file names, then that file, whose
    text is also returned. A package without the file can't be passed on."""
    copyright_file = DOCS / package / "copyright"
    if not copyright_file.is_file():
        raise ValueError(f"{package} has no copyright file: {copyright_file}")
    text = copyright_file.read_text(encoding="utf-8", errors="replace")
    names: list[str] = []
    if text.startswith("Format:"):
        for line in text.splitlines():
            value = line.removeprefix("License:").strip()
            if line.startswith("License:") and value and value not in names:
                names.append(value)
    return [
        *licenses(None, *names),
        text_licence(f"{copyright_file} in {distribution}", text),
    ], text


def common_licences(texts: Iterable[str]) -> list[dict[str, Any]]:
    """The full text of each common licence that these copyright files name by path."""
    named = {name for text in texts for name in COMMON_LICENCE.findall(text)}
    # Some packages write GPL-2.0 for Ubuntu's file GPL-2.
    names = {
        name if (COMMON_LICENCES / name).is_file() else name.removesuffix(".0") for name in named
    }
    missing = sorted(name for name in names if not (COMMON_LICENCES / name).is_file())
    if missing:
        raise ValueError(f"No text in {COMMON_LICENCES} for: {', '.join(missing)}")
    return [
        {
            "type": "file",
            "name": f"/usr/share/common-licenses/{name}",
            "hashes": hashes(path := COMMON_LICENCES / name),
            "licenses": [text_licence(name, path.read_text(encoding="utf-8", errors="replace"))],
        }
        for name in sorted(names)
    ]


def is_elf(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(4) == b"\x7fELF"


def owning_package(owners: dict[str, set[tuple[str, str]]], relative: PurePosixPath) -> str:
    """The one package installing a bundled file, matched on the longest tail of its path in
    the installer (a GTK module keeps its gtk-3.0 directory, a library only its name)."""
    candidates = owners.get(relative.name, set())
    for depth in range(len(relative.parts), 0, -1):
        tail = "/" + "/".join(relative.parts[-depth:])
        packages = {package for package, path in candidates if path.endswith(tail)}
        if len(packages) == 1:
            return packages.pop()
        if packages:
            raise ValueError(f"{relative} belongs to {len(packages)} installed packages, not one")
    raise ValueError(f"{relative} belongs to no installed package")


def appimage_resources(root: Path) -> Path:
    appdirs = sorted((root / APPIMAGE).glob("*.AppDir"))
    if len(appdirs) != 1:
        raise ValueError(f"Expected one AppImage AppDir in {root / APPIMAGE}")
    resources = [path.parent for path in appdirs[0].glob("usr/lib/*/spot64-server")]
    if len(resources) != 1:
        raise ValueError(f"Expected the desktop resources once in {appdirs[0]}")
    return resources[0]


def system_libraries(appimage: Path, server: Path) -> list[dict[str, Any]]:
    """Linux: the distribution's libraries an installer bundles, by package. The frozen server
    carries a few (the C++ runtime) in both installers; the AppImage also carries the desktop
    shell's (WebKitGTK, GTK and what they load), which the .deb takes from the system."""
    shipped: list[tuple[Path, bool]] = [
        (path, False)
        for path in sorted((server / "_internal").glob("*.so*"))
        if path.is_file() and not path.name.startswith("libpython")
    ]
    shipped += [
        (path, True)
        for path in sorted(appimage.parent.rglob("*"))
        if path.is_file()
        and not path.is_symlink()
        and appimage not in path.parents
        and is_elf(path)
    ]
    fields = dict(
        line.split("=", 1)
        for line in OS_RELEASE.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    distro, release = fields["ID"].strip('"'), fields["VERSION_ID"].strip('"')
    archive = f"https://launchpad.net/{distro}/{fields['VERSION_CODENAME']}"
    owners, versions = installed_packages()
    appimage_only: dict[str, bool] = {}
    for path, in_appimage in shipped:
        base = appimage.parent if in_appimage else path.parent
        package = owning_package(owners, PurePosixPath(path.relative_to(base).as_posix()))
        appimage_only[package] = appimage_only.get(package, True) and in_appimage
    components = []
    texts = []
    for package, only in sorted(appimage_only.items()):
        version, architecture = versions[package]
        package_licences, text = debian_licences(package, f"{distro} {release}")
        texts.append(text)
        component: dict[str, Any] = {
            "type": "library",
            "name": package,
            "version": version,
            "purl": f"pkg:deb/{distro}/{quote(package, safe='')}@{quote(version, safe='')}"
            f"?arch={architecture}&distro={distro}-{release}",
            "licenses": package_licences,
            "externalReferences": [
                {
                    "type": "distribution",
                    "url": f"{archive}/{architecture}/{package}/{quote(version, safe=':+~')}",
                    "comment": "The package, with a link to its exact source",
                }
            ],
        }
        if only:
            component["properties"] = [{"name": "spot64:installer", "value": "AppImage"}]
        components.append(component)
    return [*components, *common_licences(texts)]


def component_list(root: Path, platform: str) -> dict[str, Any]:
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown platform: {platform}")
    version = release_version(root)
    resources = root / RESOURCES
    notices = resources / "notices"
    server = resources / "spot64-server"
    builder = build_server_module(root)
    stage = Path(builder.STAGE)
    toolchain = json.loads((stage / "toolchain.json").read_text(encoding="utf-8"))
    if (
        not isinstance(toolchain, dict)
        or not toolchain
        or any(not isinstance(value, str) or not value for value in toolchain.values())
    ):
        raise ValueError("Incomplete build toolchain identities")
    pins = builder.pinned_engine_files((root / "Dockerfile").read_text(encoding="utf-8"))
    web = web_packages(notices)
    appimage = appimage_resources(root) if platform == "linux-x86_64" else None
    components = sorted(
        [
            interpreter(server, stage),
            *python_distributions(server, server / f"spot64-server{PLATFORMS[platform]}"),
            *rust_crates(notices, root / SHELL / "Cargo.lock"),
            *web,
            *service_worker_packages(root, root / WEB, {item["name"] for item in web}),
            *engines(resources, PLATFORMS[platform], pins, appimage),
            *web_assets(root / WEB),
            *server_data(server),
            *(system_libraries(appimage, server) if appimage is not None else []),
            *(windows_runtimes(server) if platform == "windows-x86_64" else []),
        ],
        key=lambda item: (item.get("purl", ""), item["name"], item.get("version", "")),
    )
    body = {
        "metadata": {
            "component": {
                "type": "application",
                "name": "Spot64",
                "version": version,
                "purl": f"pkg:github/spot64-chess/spot64@v{version}",
                "licenses": licenses(LICENSE),
                "properties": [{"name": "spot64:platform", "value": platform}],
            },
            "properties": [
                {"name": f"spot64:build:{name}", "value": value}
                for name, value in sorted(toolchain.items())
            ],
        },
        "components": components,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"https://github.com/spot64-chess/spot64#{canonical}")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        **body,
    }


def list_name(version: str, platform: str) -> str:
    """The release asset name of a platform's component list; verify.py expects it."""
    return f"spot64-{version}-{platform}.cdx.json"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: components.py PLATFORM DIRECTORY", file=sys.stderr)
        return 2
    platform, directory = argv
    document = component_list(ROOT, platform)
    output = Path(directory) / list_name(document["metadata"]["component"]["version"], platform)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {output}: {len(document['components'])} components")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
