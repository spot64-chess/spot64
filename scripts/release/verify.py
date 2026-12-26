"""Verify Tauri artifacts on a secret-free runner before creating release assets.

Uses minisign 0.11 (Ubuntu 24.04 package 0.11-1), including its authenticated
trusted-comment check. Never imports or executes anything from the artifacts.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from urllib.parse import quote

from components import list_name
from preview import python_version

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
REPOSITORY = "spot64-chess/spot64"
# One signed updater artifact per platform; macOS/Linux also have manual installers.
LAYOUT = {
    "macos-15": ("darwin-aarch64", "*.app.tar.gz", ("*.dmg",)),
    "windows-latest": ("windows-x86_64", "*-setup.exe", ()),
    "ubuntu-22.04": ("linux-x86_64", "*.AppImage", ("*.deb",)),
}
# Every component list must carry these engines with the SHA-256 of their shipped executable.
ENGINES = ("Arasan", "Caissa", "Stockfish", "Stockfish 11")
PACKAGE_KINDS = ("pkg:pypi/", "pkg:cargo/", "pkg:npm/")
# Where the files are that a component names in one of these properties (components.py).
FILE_ROOTS = {"spot64:web-path": "apps/spot64-web/public", "spot64:server-path": "src/spot64"}
SHA256 = re.compile(r"[0-9a-f]{64}")
# actions/attest takes a CycloneDX document only if it has a serial number.
SERIAL = re.compile(r"urn:uuid:[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def release_identity(root: Path, event: str, tag: str) -> tuple[str, str]:
    config = json.loads((root / SHELL / "tauri.conf.json").read_text(encoding="utf-8"))
    version = config["version"]
    if not isinstance(version, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
        r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?",
        version,
    ):
        raise ValueError("Invalid Tauri version")
    if event in {"release", "preview"}:
        python = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        crate = tomllib.loads((root / SHELL / "Cargo.toml").read_text(encoding="utf-8"))
        lock = tomllib.loads((root / SHELL / "Cargo.lock").read_text(encoding="utf-8"))
        locked = [p["version"] for p in lock["package"] if p["name"] == "spot64-desktop"]
        if (
            tag != f"v{version}"
            or python["project"]["version"]
            != (python_version(tag) if event == "preview" else version)
            or crate["package"]["version"] != version
            or locked != [version]
        ):
            raise ValueError("Release tag, Python, Tauri, crate and lock versions must match")
    elif event in {"pull_request", "workflow_dispatch"}:
        # Before release preparation, shell 0.0.0 and Python may intentionally differ.
        # Do not modify package versions, create a tag or publish anything for a dry run.
        tag = f"v{version}"
    else:
        raise ValueError("Unsupported release workflow event")
    return version, tag


def artifact_inventory(
    source: Path, *, preview: bool = False
) -> tuple[list[Path], dict[str, Path], dict[str, Path]]:
    """Every expected file once and nothing else: per platform, the signed updater bundle,
    its manual installers and its component list (scripts/release/components.py)."""
    files = []
    for path in source.rglob("*"):
        if path.is_symlink():
            raise ValueError("Release artifacts must not contain symlinks")
        if path.is_file():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", path.name):
                raise ValueError("Unsafe release asset filename")
            files.append(path)
    selected: list[Path] = []
    platforms = {}
    lists = {}
    for runner, (platform, bundle_pattern, installers) in LAYOUT.items():
        directory = source / f"release-bundles-{runner}"
        if preview and platform == "linux-x86_64":
            installers = ()
        for pattern in (bundle_pattern, *installers):
            matches = [path for path in directory.rglob(pattern) if path.is_file()]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one {platform} {pattern}")
            asset = matches[0]
            selected.append(asset)
            if pattern == bundle_pattern:
                signature = asset.with_name(asset.name + ".sig")
                if not signature.is_file():
                    raise ValueError(f"Missing signature for {asset.name}")
                selected.append(signature)
                platforms[platform] = asset
        matches = [path for path in directory.rglob("*.cdx.json") if path.is_file()]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {platform} component list")
        selected.append(matches[0])
        lists[platform] = matches[0]
    if set(selected) != set(files) or len({path.name for path in files}) != len(files):
        raise ValueError("Unexpected, duplicate or unmatched release artifacts")
    return selected, platforms, lists


def manifest_rows(root: Path) -> tuple[list[str], list[str]]:
    """What the rows of docs/licence-manifest.md cover: entries of a component list, by their
    package URL or name, and files of the repository. Both are patterns in backticks."""
    entries: list[str] = []
    files: list[str] = []
    text = (root / "docs" / "licence-manifest.md").read_text(encoding="utf-8")
    for table in re.findall(r"(?:^\|.*\n)+", text, re.MULTILINE):
        header, _, *rows = (
            [cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines()
        )
        for row in rows:
            cells = dict(zip(header, row, strict=True))
            entries += re.findall(r"`([^`]+)`", cells.get("In the component list", ""))
            files += re.findall(r"`([^`]+)`", cells.get("Files", ""))
    return entries, files


def uncovered(components: list[dict[str, Any]], root: Path = ROOT) -> list[str]:
    """The components that no row of the licence manifest covers. A web asset or data file
    needs a row for each of its files."""
    entries, patterns = manifest_rows(root)
    listed = {path for pattern in patterns for path in root.glob(pattern)}
    missing = []
    for component in components:
        purl = component.get("purl")
        identity = str(purl).split("?")[0] if purl else str(component["name"])
        if any(fnmatchcase(identity, entry) for entry in entries):
            continue
        shipped = []
        if component.get("type") == "file" and not purl:
            for item in component.get("properties", []):
                if item["name"] in FILE_ROOTS:
                    if {"..", "**"}.intersection(Path(item["value"]).parts):
                        raise ValueError(f"Unsafe file pattern of {identity}: {item['value']}")
                    shipped.append(set((root / FILE_ROOTS[item["name"]]).glob(item["value"])))
        if not shipped or not all(paths and paths <= listed for paths in shipped):
            missing.append(identity)
    return missing


def verify_components(path: Path, version: str, platform: str) -> None:
    """A platform's component list names this release and platform, lists packages of every
    kind, gives each top-level component a licence and non-file component a version, and
    carries each engine with its digest. The licence manifest covers every top-level component."""
    if path.name != list_name(version, platform):
        raise ValueError(f"Expected component list {list_name(version, platform)}: {path.name}")
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path.name} is not a JSON object")
    subject = document.get("metadata", {}).get("component", {})
    if (
        (document.get("bomFormat"), document.get("specVersion")) != ("CycloneDX", "1.5")
        or not SERIAL.fullmatch(str(document.get("serialNumber", "")))
        or (subject.get("name"), subject.get("version")) != ("Spot64", version)
        or {"name": "spot64:platform", "value": platform} not in subject.get("properties", [])
    ):
        raise ValueError(f"{path.name} is not a CycloneDX 1.5 list of Spot64 {version} {platform}")
    parts = document.get("components", [])
    for name in ENGINES:
        found = [part for part in parts if part.get("name") == name]
        digests = [
            item.get("content", "")
            for item in (found[0].get("hashes", []) if len(found) == 1 else [])
            if item.get("alg") == "SHA-256"
        ]
        if len(digests) != 1 or not SHA256.fullmatch(digests[0]):
            raise ValueError(f"{path.name} lacks the {name} engine with its SHA-256 digest")
    for kind in PACKAGE_KINDS:
        if not any(str(part.get("purl", "")).startswith(kind) for part in parts):
            raise ValueError(f"{path.name} lists no {kind} components")
    unlicensed = sorted(str(part.get("name")) for part in parts if not part.get("licenses"))
    if unlicensed:
        raise ValueError(f"{path.name} names no licence for: {', '.join(unlicensed)}")
    unversioned = sorted(
        str(part.get("name"))
        for part in parts
        if part.get("type") != "file"
        and (not isinstance(part.get("version"), str) or not part["version"].strip())
    )
    if unversioned:
        raise ValueError(f"{path.name} names no version for: {', '.join(unversioned)}")
    missing = uncovered(parts)
    if missing:
        raise ValueError(
            f"{path.name} names components without a row in docs/licence-manifest.md: "
            f"{', '.join(missing)}"
        )


def verify_signature(asset: Path, public_key: str, version: str) -> str:
    encoded = asset.with_name(asset.name + ".sig").read_text(encoding="utf-8").strip()
    signature = base64.b64decode(encoded, validate=True).decode("utf-8")
    key = base64.b64decode(public_key, validate=True).decode("utf-8")
    with tempfile.TemporaryDirectory(prefix="spot64-public-verification-") as temporary:
        directory = Path(temporary)
        (directory / "public.key").write_text(key, encoding="utf-8")
        (directory / "artifact.minisig").write_text(signature, encoding="utf-8")
        result = subprocess.run(
            [
                "minisign",
                "-Vm",
                str(asset.resolve()),
                "-p",
                str(directory / "public.key"),
                "-x",
                str(directory / "artifact.minisig"),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    # Only inspect the trusted comment AFTER minisign checks both signatures.
    lines = signature.splitlines()
    if len(lines) != 4 or not lines[2].startswith("trusted comment: "):
        raise ValueError("Invalid minisign trusted comment")
    versions = [
        field.removeprefix("version:")
        for field in lines[2].removeprefix("trusted comment: ").split("\t")
        if field.startswith("version:")
    ]
    if versions != [version]:
        raise ValueError(f"Signature does not authenticate version {version}: {asset.name}")
    print(result.stdout.strip())
    print(f"Verified {asset.name}; authenticated version {version}", flush=True)
    return encoded


def prepare(source: Path, output: Path) -> dict[str, object]:
    version, tag = release_identity(ROOT, os.environ["RELEASE_EVENT"], os.getenv("RELEASE_TAG", ""))
    if os.environ["RELEASE_REPOSITORY"] != REPOSITORY:
        raise ValueError("Unexpected release repository")
    files, bundles, lists = artifact_inventory(
        source, preview=os.environ["RELEASE_EVENT"] == "preview"
    )
    for platform, component_list in lists.items():
        verify_components(component_list, version, platform)
    config = json.loads((ROOT / SHELL / "tauri.conf.json").read_text(encoding="utf-8"))
    public_key = config["plugins"]["updater"]["pubkey"]
    platforms = {}
    for platform, asset in bundles.items():
        signature = verify_signature(asset, public_key, version)
        platforms[platform] = {
            "url": f"https://github.com/{REPOSITORY}/releases/download/{quote(tag, safe='')}/"
            f"{quote(asset.name, safe='')}",
            "signature": signature,
        }
    published = os.getenv("RELEASE_PUBLISHED_AT")
    if os.environ["RELEASE_EVENT"] == "release" and not published:
        raise ValueError("Published release timestamp is required")
    pub_date = published or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
    manifest: dict[str, object] = {
        "version": version,
        "notes": f"https://github.com/{REPOSITORY}/releases/tag/{quote(tag, safe='')}",
        "pub_date": pub_date,
        "platforms": platforms,
    }
    # No output is admitted until ALL signatures, versions and inventory checks pass.
    output.mkdir(exist_ok=False)
    for path in files:
        shutil.copyfile(path, output / path.name)
    content = json.dumps(manifest, indent=2) + "\n"
    (output / "latest.json").write_text(content, encoding="utf-8")
    print(f"Event: {os.environ['RELEASE_EVENT']}; version: {version}; tag: {tag}")
    print(content)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as report:
            report.write(
                f"### Verified release assets ({os.environ['RELEASE_EVENT']})\n\n"
                "All three updater signatures and authenticated versions verified against "
                "the committed production public key, and each platform's component list "
                "names this version and carries every bundled engine.\n\n"
                f"```json\n{content}```\n"
            )
    return manifest


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
