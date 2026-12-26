"""Fail closed on incomplete artifacts, signature failures and mismatched versions."""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import preview
import pytest

SPEC = importlib.util.spec_from_file_location(
    "release_verify", Path(__file__).with_name("verify.py")
)
assert SPEC is not None and SPEC.loader is not None
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


def package(root: Path, version: str = "0.7.0") -> None:
    shell = root / verify.SHELL
    shell.mkdir(parents=True)
    (root / "pyproject.toml").write_text(f'[project]\nname = "spot64"\nversion = "{version}"\n')
    (root / "uv.lock").write_text(f'[[package]]\nname = "spot64"\nversion = "{version}"\n')
    (shell / "Cargo.toml").write_text(
        f'[package]\nname = "spot64-desktop"\nversion = "{version}"\n'
    )
    (shell / "Cargo.lock").write_text(
        f'[[package]]\nname = "spot64-desktop"\nversion = "{version}"\n'
    )
    (shell / "tauri.conf.json").write_text(
        json.dumps({"version": version, "plugins": {"updater": {"pubkey": "public-only"}}})
    )


def listing(version: str, platform: str) -> dict[str, Any]:
    """The smallest component list verify.py accepts for one platform."""
    digest = [{"alg": "SHA-256", "content": "0" * 64}]
    mit = [{"expression": "MIT"}]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:7aef875c-6422-5071-b028-46447db07fd0",
        "metadata": {
            "component": {
                "name": "Spot64",
                "version": version,
                "properties": [{"name": "spot64:platform", "value": platform}],
            }
        },
        "components": [
            *[
                {
                    "type": "application",
                    "name": name,
                    "version": "1",
                    "licenses": mit,
                    "hashes": digest,
                }
                for name in verify.ENGINES
            ],
            {
                "type": "library",
                "name": "chess",
                "version": "1",
                "purl": "pkg:pypi/chess@1",
                "licenses": mit,
            },
            {
                "type": "library",
                "name": "serde",
                "version": "1",
                "purl": "pkg:cargo/serde@1",
                "licenses": mit,
            },
            {
                "type": "library",
                "name": "react",
                "version": "1",
                "purl": "pkg:npm/react@1",
                "licenses": mit,
            },
            {
                "type": "file",
                "name": "Syzygy KQvK.rtbw",
                "properties": [
                    {"name": "spot64:server-path", "value": "content/tablebases/KQvK.rtbw"}
                ],
                "hashes": digest,
                "licenses": [{"license": {"name": "Freely redistributable tablebase data"}}],
            },
        ],
    }


def artifacts(root: Path, version: str = "0.7.0") -> Path:
    source = root / "input"
    for runner, (platform, pattern, installers) in verify.LAYOUT.items():
        folder = source / f"release-bundles-{runner}" / "bundle"
        folder.mkdir(parents=True)
        for item in (pattern, *installers):
            asset = folder / item.replace("*", "Spot64_0.7.0")
            asset.write_bytes(b"bundle")
            if item == pattern:
                asset.with_name(asset.name + ".sig").write_text("public signature")
        lists = source / f"release-bundles-{runner}" / "components"
        lists.mkdir()
        name = f"spot64-{version}-{platform}.cdx.json"
        (lists / name).write_text(json.dumps(listing(version, platform)))
    return source


def test_release_versions_and_tag_must_all_match(tmp_path: Path) -> None:
    package(tmp_path)
    assert verify.release_identity(tmp_path, "release", "v0.7.0") == ("0.7.0", "v0.7.0")
    with pytest.raises(ValueError, match="must match"):
        verify.release_identity(tmp_path, "release", "v0.8.0")
    for relative, content in (
        (Path("pyproject.toml"), '[project]\nversion = "0.6.1"\n'),
        (verify.SHELL / "Cargo.toml", '[package]\nversion = "0.0.0"\n'),
        (
            verify.SHELL / "Cargo.lock",
            '[[package]]\nname = "spot64-desktop"\nversion = "0.0.0"\n',
        ),
    ):
        path = tmp_path / relative
        previous = path.read_text()
        path.write_text(content)
        with pytest.raises(ValueError, match="must match"):
            verify.release_identity(tmp_path, "release", "v0.7.0")
        path.write_text(previous)


def test_preview_versions_and_tag_must_all_match(tmp_path: Path) -> None:
    package(tmp_path)
    tag = "v0.7.0-preview.20261203.2"
    preview.stamp(tmp_path, tag)
    assert verify.release_identity(tmp_path, "preview", tag) == (tag[1:], tag)
    assert 'version = "0.7.0.dev2026120302"' in (tmp_path / "uv.lock").read_text()
    with pytest.raises(ValueError, match="must match"):
        verify.release_identity(tmp_path, "preview", "v0.7.0-preview.20261203.1")
    for relative, correct, incorrect in (
        (Path("pyproject.toml"), preview.python_version(tag), "0.7.0.dev2026120301"),
        (verify.SHELL / "Cargo.toml", tag[1:], "0.7.0-preview.20261203.1"),
        (verify.SHELL / "Cargo.lock", tag[1:], "0.7.0-preview.20261203.1"),
    ):
        path = tmp_path / relative
        original = path.read_text()
        path.write_text(original.replace(correct, incorrect))
        with pytest.raises(ValueError, match="must match"):
            verify.release_identity(tmp_path, "preview", tag)
        path.write_text(original)


@pytest.mark.parametrize("version", ["0.7.0", "0.8.0"])
def test_a_preview_of_the_next_minor_version_stamps_main_carrying_a_released_version(
    tmp_path: Path, version: str
) -> None:
    package(tmp_path, "0.7.0")
    tag = f"v{version}-preview.20261204.1"
    preview.stamp(tmp_path, tag)
    assert verify.release_identity(tmp_path, "preview", tag) == (tag[1:], tag)
    assert f'version = "{version}.dev2026120401"' in (tmp_path / "uv.lock").read_text()


@pytest.mark.parametrize("tag", ["v0.7.1", "v0.7.10"])
def test_patch_preview_stamps_plain_semver_in_every_version_file(tmp_path: Path, tag: str) -> None:
    package(tmp_path, "0.7.0")
    preview.stamp(tmp_path, tag)
    assert verify.release_identity(tmp_path, "preview", tag) == (tag[1:], tag)
    assert f'version = "{tag[1:]}"' in (tmp_path / "uv.lock").read_text()


def test_a_preview_older_than_main_is_refused_before_any_file_changes(tmp_path: Path) -> None:
    package(tmp_path, "0.7.0")
    before = (tmp_path / "pyproject.toml").read_text()
    with pytest.raises(ValueError, match="older than the source"):
        preview.stamp(tmp_path, "v0.6.0-preview.20261204.1")
    assert (tmp_path / "pyproject.toml").read_text() == before


def test_dry_run_uses_shell_version_without_mutating_sources(tmp_path: Path) -> None:
    package(tmp_path, "0.0.0")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.6.1"\n')
    for event in ("pull_request", "workflow_dispatch"):
        assert verify.release_identity(tmp_path, event, "") == ("0.0.0", "v0.0.0")
    with pytest.raises(ValueError, match="Unsupported"):
        verify.release_identity(tmp_path, "push", "")


@pytest.mark.parametrize(
    "damage",
    ["signature", "bundle", "installer", "list", "second list", "extra", "duplicate", "symlink"],
)
def test_inventory_rejects_every_incomplete_or_unexpected_set(tmp_path: Path, damage: str) -> None:
    source = artifacts(tmp_path)
    bundle = next(source.rglob("*.app.tar.gz"))
    if damage == "signature":
        bundle.with_name(bundle.name + ".sig").unlink()
    elif damage == "bundle":
        bundle.unlink()
    elif damage == "installer":
        next(source.rglob("*.deb")).unlink()
    elif damage == "list":
        next(source.rglob("*linux-x86_64.cdx.json")).unlink()
    elif damage == "second list":
        (bundle.parent / "spot64-extra.cdx.json").write_text("{}")
    elif damage == "extra":
        (source / "unmatched.sig").write_text("extra")
    elif damage == "duplicate":
        (bundle.parent / "Other.app.tar.gz").write_bytes(b"duplicate")
    else:
        (source / "linked").symlink_to(bundle)
    with pytest.raises(ValueError):
        verify.artifact_inventory(source)


def test_inventory_requires_all_three_signed_platforms_installers_and_lists(
    tmp_path: Path,
) -> None:
    files, platforms, lists = verify.artifact_inventory(artifacts(tmp_path))
    assert len(files) == 11
    assert set(platforms) == set(lists) == {"darwin-aarch64", "windows-x86_64", "linux-x86_64"}
    assert lists["linux-x86_64"].name == "spot64-0.7.0-linux-x86_64.cdx.json"


def test_preview_inventory_rejects_deb(tmp_path: Path) -> None:
    source = artifacts(tmp_path)
    with pytest.raises(ValueError, match="Unexpected"):
        verify.artifact_inventory(source, preview=True)
    next(source.rglob("*.deb")).unlink()
    files, platforms, _ = verify.artifact_inventory(source, preview=True)
    assert len(files) == 10
    assert set(platforms) == {"darwin-aarch64", "windows-x86_64", "linux-x86_64"}


def test_component_list_names_this_release_platform_and_engines(tmp_path: Path) -> None:
    path = tmp_path / "spot64-0.7.0-linux-x86_64.cdx.json"
    path.write_text(json.dumps(listing("0.7.0", "linux-x86_64")))
    verify.verify_components(path, "0.7.0", "linux-x86_64")
    with pytest.raises(ValueError, match="Expected component list"):
        verify.verify_components(path, "0.7.1", "linux-x86_64")


def damaged_list(document: dict[str, Any], damage: str) -> None:
    subject = document["metadata"]["component"]
    parts = document["components"]
    if damage == "format":
        document["specVersion"] = "1.4"
    elif damage == "serial number":
        del document["serialNumber"]
    elif damage == "version":
        subject["version"] = "0.6.1"
    elif damage == "platform":
        subject["properties"] = [{"name": "spot64:platform", "value": "windows-x86_64"}]
    elif damage == "engine":
        document["components"] = [part for part in parts if part["name"] != "Caissa"]
    elif damage == "coaching sidecar":
        document["components"] = [part for part in parts if part["name"] != "Stockfish 11"]
    elif damage == "engine digest":
        parts[0]["hashes"] = [{"alg": "SHA-256", "content": "not a digest"}]
    elif damage == "two engines":
        parts.append(dict(parts[0]))
    elif damage == "package kind":
        document["components"] = [
            part for part in parts if not str(part.get("purl", "")).startswith("pkg:npm/")
        ]
    elif damage == "file licence":
        del parts[-1]["licenses"]
    else:
        del parts[3]["licenses"]


@pytest.mark.parametrize(
    "damage",
    [
        "format",
        "serial number",
        "version",
        "platform",
        "engine",
        "coaching sidecar",
        "engine digest",
        "two engines",
        "package kind",
        "licence",
        "file licence",
    ],
)
def test_component_list_rejects_every_mismatch(tmp_path: Path, damage: str) -> None:
    document = listing("0.7.0", "linux-x86_64")
    damaged_list(document, damage)
    path = tmp_path / "spot64-0.7.0-linux-x86_64.cdx.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError):
        verify.verify_components(path, "0.7.0", "linux-x86_64")


@pytest.mark.parametrize(
    ("component", "named"),
    [
        ({"type": "library", "name": "OpenBLAS"}, "OpenBLAS"),
        (
            {"type": "library", "name": "libc6", "purl": "pkg:deb/debian/libc6@2?arch=amd64"},
            "pkg:deb/debian/libc6@2",
        ),
        (
            {
                "type": "file",
                "name": "New font",
                "properties": [{"name": "spot64:web-path", "value": "fonts/new-*"}],
            },
            "New font",
        ),
        ({"type": "file", "name": "Syzygy KQvK.rtbw"}, "Syzygy KQvK.rtbw"),
        # Naming a covered file doesn't cover a library, and neither does the start of its name.
        (
            {
                "type": "library",
                "name": "OpenBLAS",
                "properties": [
                    {"name": "spot64:server-path", "value": "content/tablebases/KQvK.rtbw"}
                ],
            },
            "OpenBLAS",
        ),
        ({"type": "library", "name": "Fathom?other"}, "Fathom?other"),
    ],
)
def test_a_component_without_a_manifest_row_is_refused(
    tmp_path: Path, component: dict[str, Any], named: str
) -> None:
    document = listing("0.7.0", "linux-x86_64")
    licence = [{"expression": "MIT"}]
    document["components"].append({"version": "1", "licenses": licence, **component})
    path = tmp_path / "spot64-0.7.0-linux-x86_64.cdx.json"
    path.write_text(json.dumps(document))
    message = f"without a row in docs/licence-manifest.md: {named}"
    with pytest.raises(ValueError, match=re.escape(message) + "$"):
        verify.verify_components(path, "0.7.0", "linux-x86_64")


@pytest.mark.parametrize("value", ["../../*", "**", "fonts/**/*"])
def test_a_file_pattern_stays_inside_its_folder(value: str) -> None:
    font = {
        "type": "file",
        "name": "Font",
        "properties": [{"name": "spot64:web-path", "value": value}],
    }
    with pytest.raises(ValueError, match="Unsafe file pattern of Font"):
        verify.uncovered([font])


def test_every_file_of_an_asset_needs_a_row(tmp_path: Path) -> None:
    for name in ("one.woff2", "two.woff2"):
        font = tmp_path / "apps/spot64-web/public/fonts" / name
        font.parent.mkdir(parents=True, exist_ok=True)
        font.write_bytes(b"font")
    manifest = tmp_path / "docs/licence-manifest.md"
    manifest.parent.mkdir()
    fonts = {
        "type": "file",
        "name": "Font",
        "properties": [{"name": "spot64:web-path", "value": "fonts/*"}],
    }
    for files, missing in (("one.woff2", ["Font"]), ("*.woff2", [])):
        manifest.write_text(
            f"| Files | Asset |\n|---|---|\n| `apps/spot64-web/public/fonts/{files}` | Font |\n"
        )
        assert verify.uncovered([fonts], tmp_path) == missing


def test_every_list_entry_in_the_manifest_is_used() -> None:
    """A row that covers nothing would hide a renamed component."""
    entries, _ = verify.manifest_rows(verify.ROOT)
    assert {"pkg:pypi/*", "pkg:deb/ubuntu/*", "Microsoft Universal C Runtime"} <= set(entries)
    assert set(verify.ENGINES) <= set(entries)


@pytest.mark.parametrize("version", [None, "", " ", 1])
def test_non_file_component_requires_a_version(tmp_path: Path, version: Any) -> None:
    document = listing("0.7.0", "linux-x86_64")
    part = next(part for part in document["components"] if part["name"] == "chess")
    if version is None:
        del part["version"]
    else:
        part["version"] = version
    path = tmp_path / "spot64-0.7.0-linux-x86_64.cdx.json"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="names no version for: chess"):
        verify.verify_components(path, "0.7.0", "linux-x86_64")


def encoded_signature(comment: str) -> str:
    return base64.b64encode(
        f"untrusted comment: fixture\nc2ln\ntrusted comment: {comment}\nZ2xvYmFs\n".encode()
    ).decode()


def test_signature_verification_checks_crypto_before_trusting_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asset = tmp_path / "app.AppImage"
    asset.write_bytes(b"bundle")
    signature = encoded_signature("timestamp:1\tfile:app.AppImage\tversion:0.7.0")
    asset.with_name(asset.name + ".sig").write_text(signature)
    key = base64.b64encode(b"public key fixture").decode()
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "Signature verified", ""))
    monkeypatch.setattr(verify.subprocess, "run", run)
    assert verify.verify_signature(asset, key, "0.7.0") == signature
    assert run.call_args.args[0][:2] == ["minisign", "-Vm"]
    assert run.call_args.kwargs["check"] is True
    run.side_effect = subprocess.CalledProcessError(1, "minisign")
    with pytest.raises(subprocess.CalledProcessError):
        verify.verify_signature(asset, key, "0.7.0")


@pytest.mark.parametrize(
    "comment", ["timestamp:1", "version:0.6.1", "version:0.7.0\tversion:0.7.0"]
)
def test_missing_wrong_or_ambiguous_authenticated_versions_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, comment: str
) -> None:
    asset = tmp_path / "app.AppImage"
    asset.write_bytes(b"bundle")
    asset.with_name(asset.name + ".sig").write_text(encoded_signature(comment))
    monkeypatch.setattr(
        verify.subprocess,
        "run",
        Mock(return_value=subprocess.CompletedProcess([], 0, "Signature verified", "")),
    )
    with pytest.raises(ValueError, match="authenticate version"):
        verify.verify_signature(asset, base64.b64encode(b"public").decode(), "0.7.0")


def test_prepare_outputs_only_verified_assets_with_inline_signatures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package(tmp_path)
    source = artifacts(tmp_path)
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    monkeypatch.setenv("RELEASE_EVENT", "release")
    monkeypatch.setenv("RELEASE_TAG", "v0.7.0")
    monkeypatch.setenv("RELEASE_REPOSITORY", verify.REPOSITORY)
    monkeypatch.setenv("RELEASE_PUBLISHED_AT", "2026-11-15T00:00:00Z")
    verifier = Mock(return_value="verified inline signature")
    monkeypatch.setattr(verify, "verify_signature", verifier)
    output = tmp_path / "output"
    manifest = verify.prepare(source, output)
    assert verifier.call_count == 3
    assert len(list(output.iterdir())) == 12
    assert json.loads((output / "latest.json").read_text()) == manifest
    assert manifest["notes"].endswith("/releases/tag/v0.7.0")
    for platform in manifest["platforms"].values():
        assert platform["signature"] == "verified inline signature"
        assert "/releases/download/v0.7.0/" in platform["url"]
    verifier.side_effect = subprocess.CalledProcessError(1, "minisign")
    rejected = tmp_path / "rejected"
    with pytest.raises(subprocess.CalledProcessError):
        verify.prepare(source, rejected)
    assert not rejected.exists()


def test_production_trust_anchor_is_owner_supplied_public_key() -> None:
    config = json.loads((verify.ROOT / verify.SHELL / "tauri.conf.json").read_text())
    decoded = base64.b64decode(config["plugins"]["updater"]["pubkey"]).decode().splitlines()
    raw = base64.b64decode(decoded[1])
    assert raw[:2] == b"Ed"
    assert raw[2:10][::-1].hex().upper() == "A1BF33DC0D262D9E"
