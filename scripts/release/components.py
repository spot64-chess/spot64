"""Write the component list of one platform's desktop build as CycloneDX 1.5 JSON.

Run on the build runner after `scripts/build-server.py` and the web build, with the build's
own managed interpreter, before or after Tauri's bundle step:

    uv run --no-sync python scripts/release/components.py PLATFORM OUTPUT

PLATFORM is `darwin-aarch64`, `windows-x86_64` or `linux-x86_64`. The list describes what the
installer ships: the frozen server's Python distributions and its interpreter, the Rust crates
of the desktop shell's licence inventory, the web client's bundled packages and assets, and
the engines with their networks and pinned sources. It reads files only; it never executes
anything from the build. The same inputs give the same bytes.
"""

from __future__ import annotations

import fnmatch
import hashlib
import importlib.util
import json
import re
import sys
import tomllib
import uuid
from collections.abc import Iterable
from email.parser import Parser
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
RESOURCES = Path("apps/spot64-desktop/resources")
WEB = Path("apps/spot64-web/dist")
PLATFORMS = {"darwin-aarch64": "", "windows-x86_64": ".exe", "linux-x86_64": ""}
LICENSE = "GPL-3.0-or-later"
# Engine name, version, licence (THIRD_PARTY_NOTICES.md) and source repository. The licence
# covers each engine's whole distribution, its networks included.
ENGINES = {
    "stockfish": (
        "Stockfish",
        "18",
        "GPL-3.0-or-later",
        "https://github.com/official-stockfish/Stockfish",
    ),
    "caissa": ("Caissa", "2.0", "MIT", "https://github.com/Witek902/Caissa"),
    "arasan": ("Arasan", "26.1", "MIT", "https://github.com/jdart1/arasan-chess"),
}
# Networks that ship beside an engine but come from inside its source archive.
INNER_NETWORKS = {"arasan": ("arasanv8-20261005.nnue",)}
FATHOM = ("fathom-", "Fathom", "MIT", "https://github.com/jdart1/Fathom")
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
    ("California pieces", "CC-BY-NC-SA-4.0", ("pieces/california/*",)),
    ("Maestro pieces", "CC-BY-NC-SA-4.0", ("pieces/maestro/*",)),
    ("Staunty pieces", "CC-BY-NC-SA-4.0", ("pieces/staunty/*",)),
    ("Chessnut pieces", "Apache-2.0", ("pieces/chessnut/*",)),
    ("Spatial pieces", "MIT", ("pieces/spatial/*",)),
    ("Firi pieces", "CC-BY-4.0", ("pieces/firi/*",)),
    ("mpchess pieces", "GPL-3.0-or-later", ("pieces/mpchess/*",)),
    ("Sophia pieces", "W3C", ("pieces/sophia/*",)),
    ("Notation figurines", "GPL-2.0-or-later", ("pieces/figurines/*",)),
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


def licenses(expression: str | None, name: str | None = None) -> list[dict[str, Any]]:
    if expression:
        return [{"expression": expression}]
    if name:
        return [{"license": {"name": name}}]
    return []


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


def interpreter() -> dict[str, Any]:
    """The managed CPython the frozen server was built with (python-build-standalone)."""
    marker = Path(sys.base_prefix) / "BUILD"
    if not marker.is_file():
        raise ValueError("Run with the build's managed Python (python-build-standalone)")
    build = marker.read_text(encoding="utf-8").strip()
    version = ".".join(str(part) for part in sys.version_info[:3])
    return {
        "type": "application",
        "name": "CPython",
        "version": version,
        "purl": f"pkg:generic/cpython@{version}?build={build}",
        "licenses": licenses("PSF-2.0"),
        "properties": [{"name": "spot64:python-build-standalone", "value": build}],
    }


def python_distributions(server: Path) -> list[dict[str, Any]]:
    """Every distribution whose metadata PyInstaller copied into the frozen server."""
    found = sorted(server.rglob("*.dist-info"))
    if not found:
        raise ValueError(f"No Python distribution metadata in {server}")
    components = []
    for directory in found:
        metadata = Parser().parsestr(
            (directory / "METADATA").read_text(encoding="utf-8"), headersonly=True
        )
        name, version = metadata["Name"], metadata["Version"]
        if not name or not version:
            raise ValueError(f"Incomplete metadata: {directory.name}")
        if name.lower() == "spot64":
            continue
        expression = metadata["License-Expression"]
        declared = (metadata["License"] or "").strip()
        classifiers = [
            value.split(" :: ")[-1]
            for value in metadata.get_all("Classifier") or []
            if value.startswith("License :: ")
        ]
        named = declared if declared and "\n" not in declared and len(declared) <= 80 else None
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:pypi/{re.sub(r'[-_.]+', '-', name).lower()}@{version}",
                "licenses": licenses(expression, named or (" OR ".join(classifiers) or None)),
            }
        )
    return components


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


def source_reference(url: str, digest: str) -> dict[str, Any]:
    return {"type": "distribution", "url": url, "hashes": [{"alg": "SHA-256", "content": digest}]}


def engines(
    resources: Path, suffix: str, pins: dict[str, list[tuple[str, str, str]]]
) -> list[dict[str, Any]]:
    """Each bundled engine with its executable, networks and SHA-256-pinned sources."""
    components = []
    for key, (name, version, expression, repository) in ENGINES.items():
        directory = resources / key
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
        references = [{"type": "vcs", "url": repository}] + [
            source_reference(url, digest)
            for file_name, url, digest in pins[key]
            if file_name.endswith(".tar.gz") and not file_name.startswith(FATHOM[0])
        ]
        components.append(
            {
                "type": "application",
                "name": name,
                "version": version,
                "licenses": licenses(expression),
                "hashes": hashes(executable),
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
    """Syzygy tablebase files packaged with the server (THIRD_PARTY_NOTICES.md names no licence)."""
    files = sorted(server.rglob("content/tablebases/*.rtb[wz]"))
    return [
        {"type": "file", "name": f"Syzygy {path.name}", "hashes": hashes(path)} for path in files
    ]


def component_list(root: Path, platform: str) -> dict[str, Any]:
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown platform: {platform}")
    version = release_version(root)
    resources = root / RESOURCES
    notices = resources / "notices"
    server = resources / "spot64-server"
    builder = build_server_module(root)
    pins = builder.pinned_engine_files((root / "Dockerfile").read_text(encoding="utf-8"))
    components = sorted(
        [
            interpreter(),
            *python_distributions(server),
            *rust_crates(notices, root / SHELL / "Cargo.lock"),
            *web_packages(notices),
            *engines(resources, PLATFORMS[platform], pins),
            *web_assets(root / WEB),
            *server_data(server),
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


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: components.py PLATFORM OUTPUT", file=sys.stderr)
        return 2
    platform, output = argv
    document = component_list(ROOT, platform)
    Path(output).write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
