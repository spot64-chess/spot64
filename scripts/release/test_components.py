"""The component list names what an installer ships, and refuses to leave anything out."""

from __future__ import annotations

import copy
import hashlib
import importlib.metadata
import io
import json
import struct
import sys
import tarfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import components
import pytest

PINS = {
    "stockfish": [
        ("stockfish-sf_18.tar.gz", "https://example.test/sf_18", "a" * 64),
        ("nn-one.nnue", "https://example.test/nn-one", "b" * 64),
    ],
    "stockfish11": [("stockfish-sf_11.tar.gz", "https://example.test/sf_11", "1" * 64)],
    "caissa": [
        ("caissa-2.0.tar.gz", "https://example.test/caissa", "c" * 64),
        ("eval.pnn", "https://example.test/eval", "d" * 64),
    ],
    "arasan": [
        ("arasan-v26.1.tar.gz", "https://example.test/arasan", "e" * 64),
        ("fathom-c9c6fef0.tar.gz", "https://example.test/fathom", "f" * 64),
    ],
}
METADATA = {
    "spot64-0.9.0": "Name: spot64\nVersion: 0.9.0\nLicense-Expression: GPL-3.0-or-later\n",
    "fastapi-0.1.0": "Name: fastapi\nVersion: 0.1.0\nLicense-Expression: MIT\n",
    "Mako-1.3.0": "Name: Mako\nVersion: 1.3.0\nLicense: MIT\n",
    "fsrs-6.3.3": (
        "Name: fsrs\nVersion: 6.3.3\nClassifier: License :: OSI Approved :: MIT License\n"
    ),
    "pyinstaller-6.22.3": (
        "Name: pyinstaller\nVersion: 6.22.3\nLicense: GPLv2-or-later with a special exception "
        "which allows to use PyInstaller to build and distribute non-free programs\n"
    ),
}
# Code in the server's module archive whose metadata only the build environment has.
ENVIRONMENT = {
    "rich": (
        "Name: rich\nVersion: 15.0.0\nClassifier: License :: OSI Approved :: MIT License\n"
        "Classifier: License :: OSI Approved :: Apache Software License\n"
    ),
}
MODULES = {
    "fastapi",
    "mako",
    "rich",
    "spot64",
    "json",
    "pyimod01_archive",
    "_sysconfigdata__linux_x86_64-linux-gnu",
}
# python-build-standalone's PYTHON.json, trimmed: built-in OpenSSL (with both licence files it
# names), zlib from the system, and two extensions built as their own files.
BUILD_INFO: dict[str, Any] = {
    "build_info": {
        "extensions": {
            "_ssl": [
                {
                    "license_paths": [
                        "licenses/LICENSE.openssl-1.1.txt",
                        "licenses/LICENSE.openssl-3.txt",
                    ],
                    "links": [
                        {"name": "crypto", "path_static": "build/lib/libcrypto.a"},
                        {"name": "ssl", "path_static": "build/lib/libssl.a"},
                    ],
                }
            ],
            "zlib": [
                {
                    "license_paths": ["licenses/LICENSE.zlib.txt"],
                    "links": [{"name": "z", "system": True}],
                }
            ],
            "_dbm": [
                {
                    "license_paths": ["licenses/LICENSE.bdb.txt"],
                    "links": [{"name": "db", "path_static": "build/lib/libdb.a"}],
                    "shared_lib": "install/lib/python3.12/lib-dynload/_dbm.cpython-312-darwin.so",
                }
            ],
            "_bz2": [
                {
                    "license_paths": ["licenses/LICENSE.bzip2.txt"],
                    "links": [],
                    "shared_lib": "install/DLLs/_bz2.pyd",
                }
            ],
        }
    }
}
WEB_LICENSES = (
    "# Licenses\n\nThe app bundles dependencies which contain the following licenses:\n\n"
    "## @tauri-apps/api - 2.12.4 (Apache-2.0 OR MIT)\n\nApache License\n\n"
    "## chessground - 9.2.1 (GPL-3.0-or-later)\n\nGPL\n\n"
    "## workbox-window - 7.4.1 (MIT)\n\nMIT\n"
)
ELF = b"\x7fELF binary"
DPKG_STATUS = (
    "Package: libstdc++6\nStatus: install ok installed\nArchitecture: amd64\n"
    "Version: 12.3.0-1ubuntu1~22.04\n\n"
    "Package: libwebkit2gtk-4.1-0\nStatus: install ok installed\nArchitecture: amd64\n"
    "Version: 2.48.7-0ubuntu0.22.04.1\nDescription: Web content engine\n more text: here\n"
)


def write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def checkout(root: Path, suffix: str = "") -> None:
    """A repository after the web build and build-server.py, for one platform."""
    write(root / components.SHELL / "tauri.conf.json", '{"version": "0.9.0-preview.20261207.1"}')
    write(
        root / components.SHELL / "Cargo.lock",
        'version = 4\n\n[[package]]\nname = "spot64-desktop"\nversion = "0.9.0"\n\n'
        '[[package]]\nname = "serde"\nversion = "1.0.0"\n'
        'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        f'checksum = "{"9" * 64}"\n',
    )
    resources = root / components.RESOURCES
    crates = [
        {
            "package": {
                "name": "spot64-desktop",
                "version": "0.9.0",
                "source": None,
                "license": "GPL-3.0-or-later",
            }
        },
        {
            "package": {
                "name": "serde",
                "version": "1.0.0",
                "source": "registry+https://github.com/rust-lang/crates.io-index",
                "license": "MIT OR Apache-2.0",
            }
        },
    ]
    write(resources / "notices" / "rust-licenses.json", json.dumps({"crates": crates}))
    write(resources / "notices" / "WEB_THIRD_PARTY_LICENSES.md", WEB_LICENSES)
    internal = resources / "spot64-server" / "_internal"
    for directory, metadata in METADATA.items():
        write(internal / f"{directory}.dist-info" / "METADATA", metadata)
    for table in (components.ROOT / "src/spot64/content/tablebases").glob("*.rtb[wz]"):
        write(internal / "spot64/content/tablebases" / table.name, table.read_bytes())
    write(internal / "libstdc++.so.6", ELF)
    write(internal / "libpython3.12.so.1.0", ELF)
    for engine in components.ENGINES:
        folder = "stockfish" if engine == "stockfish11" else engine
        write(resources / folder / f"{engine}{suffix}", f"{engine} binary".encode())
    write(resources / "stockfish" / "nn-one.nnue", b"net one")
    write(resources / "caissa" / "eval.pnn", b"caissa net")
    write(resources / "arasan" / "arasanv8-20261005.nnue", b"arasan net")
    web = root / components.WEB
    for name, _, patterns in components.ASSETS:
        for pattern in patterns:
            write(web / pattern.replace("*", "x.svg"), name)
    write(web / "pieces" / "NOTICE.txt", "notice")
    write(web / "index.html", "<html></html>")
    write(web / "workbox-1a2b.js", 'self["workbox:core:7.4.0"];self["workbox:window:7.4.0"]')
    package = root / "node_modules" / ".pnpm" / "workbox-core@7.4.1" / "node_modules"
    write(package / "workbox-core" / "package.json", '{"version": "7.4.1", "license": "MIT"}')
    appdir = root / components.APPIMAGE / "Spot64.AppDir" / "usr" / "lib"
    write(appdir / "libwebkit2gtk-4.1.so.0", ELF)
    injected = appdir / "x86_64-linux-gnu" / "webkit2gtk-4.1" / "injected-bundle"
    write(injected / "libwebkit2gtkinjectedbundle.so", ELF)
    write(appdir / "gdk-pixbuf-2.0" / "loaders.cache", "not a library")
    write(appdir / "Spot64" / "spot64-server" / "_internal" / "libstdc++.so.6", ELF)
    for relative in (
        "stockfish/stockfish",
        "stockfish/stockfish11",
        "caissa/caissa",
        "arasan/arasan",
    ):
        write(appdir / "Spot64" / relative, b"AppImage " + relative.encode())


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    python = tmp_path / "python"
    write(python / "BUILD", "20261201\n")
    monkeypatch.setattr(sys, "base_prefix", str(python))
    monkeypatch.setattr(
        components,
        "build_server_module",
        lambda root: SimpleNamespace(
            pinned_engine_files=lambda dockerfile: PINS, STAGE=root / "build" / "server-inputs"
        ),
    )
    monkeypatch.setattr(components, "interpreter_build", lambda stage, version, build: BUILD_INFO)
    monkeypatch.setattr(components, "bundled_modules", lambda executable: set(MODULES))
    monkeypatch.setattr(
        importlib.metadata,
        "packages_distributions",
        lambda: {"fastapi": ["fastapi"], "mako": ["Mako"], "rich": ["rich"]},
    )
    monkeypatch.setattr(
        importlib.metadata,
        "distribution",
        lambda name: SimpleNamespace(read_text=lambda file: ENVIRONMENT[name]),
    )
    system = tmp_path / "system"
    write(system / "status", DPKG_STATUS)
    write(
        system / "info" / "libstdc++6:amd64.list",
        "/.\n/usr/lib/x86_64-linux-gnu/libstdc++.so.6\n",
    )
    # 32-bit and second-generation copies of the same names are not what the installer bundles.
    write(system / "info" / "lib32stdc++6.list", "/usr/lib32/libstdc++.so.6\n")
    bundle = "injected-bundle/libwebkit2gtkinjectedbundle.so"
    write(
        system / "info" / "libwebkit2gtk-4.1-0:amd64.list",
        "/usr/lib/x86_64-linux-gnu/libwebkit2gtk-4.1.so.0\n"
        f"/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/{bundle}\n",
    )
    write(
        system / "info" / "libwebkit2gtk-4.0-37:amd64.list",
        f"/usr/lib/x86_64-linux-gnu/webkit2gtk-4.0/{bundle}\n",
    )
    write(
        system / "doc" / "libstdc++6" / "copyright",
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n\n"
        "Files: *\nLicense: GPL-3+ with GCC exception\n\nFiles: doc/*\nLicense: GFDL-1.2\n\n"
        "License: GPL-3+ with GCC exception\n text\n",
    )
    write(
        system / "doc" / "libwebkit2gtk-4.1-0" / "copyright",
        "Free-form copyright text, see /usr/share/common-licenses/LGPL-2.\n"
        "Also /usr/share/common-licenses/LGPL-2 and /usr/share/common-licenses/LGPL-2.0.\n",
    )
    write(system / "common-licenses" / "LGPL-2", "GNU LIBRARY GENERAL PUBLIC LICENSE\n")
    write(system / "common-licenses" / "BSD", "Named by no package\n")
    write(system / "os-release", 'ID=ubuntu\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\n')
    monkeypatch.setattr(components, "DPKG", system)
    monkeypatch.setattr(components, "DOCS", system / "doc")
    monkeypatch.setattr(components, "COMMON_LICENCES", system / "common-licenses")
    monkeypatch.setattr(components, "OS_RELEASE", system / "os-release")
    repository = tmp_path / "repo"
    write(repository / "Dockerfile", "FROM scratch\n")
    write(
        repository / "build/server-inputs/toolchain.json",
        '{"uv": "uv 0.13.13", "python": "3.12.16", "rustc": "rustc 1.99.1"}',
    )
    checkout(repository)
    return repository


def named(document: dict[str, Any], name: str) -> dict[str, Any]:
    [component] = [item for item in document["components"] if item["name"] == name]
    assert isinstance(component, dict)
    return component


def test_lists_every_shipped_part_with_its_licence_version_and_digest(root: Path) -> None:
    document = components.component_list(root, "darwin-aarch64")
    assert document["bomFormat"] == "CycloneDX" and document["specVersion"] == "1.5"
    spot64 = document["metadata"]["component"]
    assert spot64["version"] == "0.9.0-preview.20261207.1"
    assert spot64["properties"] == [{"name": "spot64:platform", "value": "darwin-aarch64"}]
    assert document["metadata"]["properties"] == [
        {"name": "spot64:build:python", "value": "3.12.16"},
        {"name": "spot64:build:rustc", "value": "rustc 1.99.1"},
        {"name": "spot64:build:uv", "value": "uv 0.13.13"},
    ]
    names = {item["name"] for item in document["components"]}
    # Spot64 and its own desktop crate are the subject, not components of it.
    assert "spot64" not in names and "spot64-desktop" not in names
    assert named(document, "fastapi")["licenses"] == [{"expression": "MIT"}]
    assert named(document, "Mako")["licenses"] == [{"license": {"name": "MIT"}}]
    assert named(document, "fsrs")["licenses"] == [{"license": {"name": "MIT License"}}]
    assert named(document, "serde")["hashes"] == [{"alg": "SHA-256", "content": "9" * 64}]
    assert named(document, "@tauri-apps/api")["purl"] == "pkg:npm/%40tauri-apps/api@2.12.4"
    assert named(document, "Firi pieces")["licenses"] == [{"expression": "CC-BY-4.0"}]
    stockfish = named(document, "Stockfish")
    binary = root / components.RESOURCES / "stockfish" / "stockfish"
    assert stockfish["hashes"] == [
        {"alg": "SHA-256", "content": hashlib.sha256(binary.read_bytes()).hexdigest()}
    ]
    assert [part["name"] for part in stockfish["components"]] == ["nn-one.nnue"]
    assert {
        "type": "distribution",
        "url": "https://example.test/sf_18",
        "hashes": [{"alg": "SHA-256", "content": "a" * 64}],
    } in stockfish["externalReferences"]
    sidecar = named(document, "Stockfish 11")
    assert sidecar["version"] == "11"
    assert sidecar["licenses"] == [{"expression": "GPL-3.0-or-later"}]
    assert sidecar["components"] == []
    assert sidecar["hashes"] == [
        {"alg": "SHA-256", "content": hashlib.sha256(b"stockfish11 binary").hexdigest()}
    ]
    assert {
        "type": "distribution",
        "url": "https://example.test/sf_11",
        "hashes": [{"alg": "SHA-256", "content": "1" * 64}],
    } in sidecar["externalReferences"]
    # Arasan's network comes from inside its source archive, Fathom from its own pin.
    assert [part["name"] for part in named(document, "Arasan")["components"]] == [
        "arasanv8-20261005.nnue"
    ]
    assert named(document, "Fathom")["version"] == "c9c6fef0"
    assert named(document, "CPython")["purl"].endswith("?build=20261201")
    tables = [part for part in document["components"] if part["name"].startswith("Syzygy ")]
    # Every 3- and 4-piece table, results and distances: 35 materials.
    assert len(tables) == 70
    assert {"Syzygy KQvK.rtbw", "Syzygy KRvKP.rtbz", "Syzygy KPvKP.rtbw"} <= {
        part["name"] for part in tables
    }
    for part in tables:
        name = part["name"].removeprefix("Syzygy ")
        table = components.ROOT / "src/spot64/content/tablebases" / name
        assert part["hashes"] == [
            {"alg": "SHA-256", "content": hashlib.sha256(table.read_bytes()).hexdigest()}
        ]
        assert part["licenses"] == [
            {
                "license": {
                    "name": (
                        "All tablebase files generated using this generator "
                        "may be freely redistributed."
                    ),
                    "url": (
                        "https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398"
                        "/README.md#terms-of-use"
                    ),
                }
            }
        ]
        assert "version" not in part


@pytest.mark.parametrize("filename", ["KQvK.rtbw", "KRvK.rtbw"])
def test_unverified_tablebase_has_no_licence_record(tmp_path: Path, filename: str) -> None:
    write(tmp_path / "content/tablebases" / filename, b"unverified data")
    with pytest.raises(ValueError, match="no verified licence record"):
        components.server_data(tmp_path)


def test_lists_server_code_whose_metadata_was_not_copied(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = components.component_list(root, "darwin-aarch64")
    rich = named(document, "rich")
    assert rich["purl"] == "pkg:pypi/rich@15.0.0"
    # Two classifiers are two licences, not a choice the metadata never states.
    assert rich["licenses"] == [
        {"license": {"name": "MIT License"}},
        {"license": {"name": "Apache Software License"}},
    ]
    assert named(document, "pyinstaller")["licenses"] == [
        {"expression": "GPL-2.0-or-later WITH Bootloader-exception"}
    ]
    monkeypatch.setattr(components, "bundled_modules", lambda executable: MODULES | {"vendor"})
    with pytest.raises(ValueError, match="module vendor belongs to no distribution"):
        components.component_list(root, "darwin-aarch64")


def test_lists_the_libraries_the_shipped_interpreter_carries(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cpython = named(components.component_list(root, "darwin-aarch64"), "CPython")
    assert cpython["licenses"] == [{"expression": "Python-2.0"}]
    # zlib comes from the system, _dbm and _bz2 are files the server doesn't ship, and the
    # interpreter reports which OpenSSL it has.
    [openssl] = cpython["components"]
    assert openssl["name"] == "OpenSSL"
    assert openssl["licenses"] == [{"expression": "Apache-2.0"}]
    assert openssl["version"].startswith("3.")
    internal = root / components.RESOURCES / "spot64-server" / "_internal"
    write(internal / "_bz2.pyd", "extension")
    cpython = named(components.component_list(root, "darwin-aarch64"), "CPython")
    assert [part["name"] for part in cpython["components"]] == ["bzip2", "OpenSSL"]
    unknown = copy.deepcopy(BUILD_INFO)
    unknown["build_info"]["extensions"]["_bz2"][0]["license_paths"] = ["licenses/LICENSE.new.txt"]
    monkeypatch.setattr(components, "interpreter_build", lambda stage, version, build: unknown)
    with pytest.raises(ValueError, match="_bz2 has an unknown licence file: new"):
        components.component_list(root, "darwin-aarch64")


def test_windows_extensions_built_from_cpythons_own_sources() -> None:
    """Windows PYTHON.json names no licence for zlib, Expat or mpdecimal, which CPython builds
    from its own copies, and names libuuid for _uuid, which only calls the system's rpcrt4."""
    build = {
        "build_info": {
            "extensions": {
                "zlib": [{"links": []}],
                "pyexpat": [{"links": [], "shared_lib": "install/DLLs/pyexpat.pyd"}],
                "_decimal": [{"links": [], "shared_lib": "install/DLLs/_decimal.pyd"}],
                "_uuid": [
                    {
                        "license_paths": ["licenses/LICENSE.libuuid.txt"],
                        "links": [{"name": "rpcrt4", "system": True}],
                        "shared_lib": "install/DLLs/_uuid.pyd",
                    }
                ],
                "_ssl": [
                    {
                        "license_paths": ["licenses/LICENSE.openssl-3.txt"],
                        "links": [{"name": "libcrypto-3-x64", "path_dynamic": "x"}],
                        "shared_lib": "install/DLLs/_ssl.pyd",
                    }
                ],
            }
        }
    }
    shipped = {"pyexpat.pyd", "_decimal.pyd", "_uuid.pyd", "_ssl.pyd"}
    reported = {"openssl-3", "zlib", "expat", "mpdecimal", "sqlite"}
    assert components.interpreter_libraries(build, shipped, reported) == [
        "expat",
        "mpdecimal",
        "openssl-3",
        "zlib",
    ]


def test_reads_the_interpreter_build_from_build_servers_archive(tmp_path: Path) -> None:
    zstandard = importlib.import_module("zstandard")
    content = json.dumps(BUILD_INFO).encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        member = tarfile.TarInfo("python/PYTHON.json")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))
    name = "cpython-3.12.15+20261201-aarch64-apple-darwin-pgo+lto-full.tar.zst"
    write(tmp_path / name, zstandard.ZstdCompressor().compress(buffer.getvalue()))
    assert components.interpreter_build(tmp_path, "3.12.15", "20261201") == BUILD_INFO
    with pytest.raises(ValueError, match=r"CPython 3.12.16\+20261201 archive"):
        components.interpreter_build(tmp_path, "3.12.16", "20261201")


def test_lists_the_service_worker_packages_from_their_installs(root: Path) -> None:
    document = components.component_list(root, "darwin-aarch64")
    core = named(document, "workbox-core")
    assert (core["version"], core["licenses"]) == ("7.4.1", [{"expression": "MIT"}])
    assert named(document, "workbox-window")["version"] == "7.4.1"
    write(root / components.WEB / "sw.js", 'self["workbox:routing:7.4.0"]')
    with pytest.raises(ValueError, match="one installed workbox-routing"):
        components.component_list(root, "darwin-aarch64")


def test_engine_versions_follow_their_pinned_sources(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pins = {
        **PINS,
        "stockfish": [("stockfish-sf_19.tar.gz", "https://example.test/sf_19", "a" * 64)],
    }
    builder = SimpleNamespace(
        pinned_engine_files=lambda dockerfile: pins, STAGE=root / "build/server-inputs"
    )
    monkeypatch.setattr(components, "build_server_module", lambda root: builder)
    assert named(components.component_list(root, "darwin-aarch64"), "Stockfish")["version"] == "19"
    pins["stockfish"] = [("stockfish-master.zip", "https://example.test/master", "a" * 64)]
    with pytest.raises(ValueError, match="Expected one stockfish-sf_<version>.tar.gz"):
        components.component_list(root, "darwin-aarch64")


def test_linux_lists_the_system_libraries_each_installer_bundles(root: Path) -> None:
    document = components.component_list(root, "linux-x86_64")
    sidecar = named(document, "Stockfish 11")
    [appimage_binary] = sidecar["components"]
    assert appimage_binary == {
        "type": "file",
        "name": "stockfish11",
        "hashes": [
            {
                "alg": "SHA-256",
                "content": hashlib.sha256(b"AppImage stockfish/stockfish11").hexdigest(),
            }
        ],
        "properties": [{"name": "spot64:installer", "value": "AppImage"}],
    }
    assert appimage_binary["hashes"] != sidecar["hashes"]
    runtime = named(document, "libstdc++6")
    assert runtime["purl"] == (
        "pkg:deb/ubuntu/libstdc%2B%2B6@12.3.0-1ubuntu1~22.04?arch=amd64&distro=ubuntu-22.04"
    )
    assert runtime["version"] == "12.3.0-1ubuntu1~22.04"
    *names, own = runtime["licenses"]
    assert names == [
        {"license": {"name": "GPL-3+ with GCC exception"}},
        {"license": {"name": "GFDL-1.2"}},
    ]
    assert own["license"]["name"] == f"{components.DOCS}/libstdc++6/copyright in ubuntu 22.04"
    assert own["license"]["text"]["content"].startswith("Format: https://www.debian.org/")
    [source] = runtime["externalReferences"]
    assert source["url"] == (
        "https://launchpad.net/ubuntu/jammy/amd64/libstdc++6/12.3.0-1ubuntu1~22.04"
    )
    # The server's C++ runtime ships in both installers; WebKitGTK only in the AppImage.
    assert "properties" not in runtime
    webkit = named(document, "libwebkit2gtk-4.1-0")
    assert webkit["properties"] == [{"name": "spot64:installer", "value": "AppImage"}]
    [free_form] = webkit["licenses"]
    assert free_form["license"]["name"] == (
        f"{components.DOCS}/libwebkit2gtk-4.1-0/copyright in ubuntu 22.04"
    )
    assert free_form["license"]["text"]["content"].startswith("Free-form copyright text")
    # The common licence comes along once, also under its other name; one that nobody names doesn't.
    common = [item for item in document["components"] if "common-licenses" in item["name"]]
    assert [item["name"] for item in common] == ["/usr/share/common-licenses/LGPL-2"]
    assert common[0]["licenses"][0]["license"]["text"] == {
        "contentType": "text/plain",
        "content": "GNU LIBRARY GENERAL PUBLIC LICENSE\n",
    }
    assert "libpython3.12.so.1.0" not in {item["name"] for item in document["components"]}
    assert "libwebkit2gtk-4.0-37" not in {item["name"] for item in document["components"]}
    write(root / components.APPIMAGE / "Spot64.AppDir" / "usr" / "lib" / "libvendored.so", ELF)
    with pytest.raises(ValueError, match="libvendored.so belongs to no installed package"):
        components.component_list(root, "linux-x86_64")


def test_linux_refuses_a_library_without_its_copyright_file(root: Path) -> None:
    (components.DOCS / "libstdc++6" / "copyright").unlink()
    with pytest.raises(ValueError, match=r"libstdc\+\+6 has no copyright file"):
        components.component_list(root, "linux-x86_64")


def test_linux_refuses_a_licence_text_that_is_missing(root: Path) -> None:
    (components.COMMON_LICENCES / "LGPL-2").unlink()
    with pytest.raises(ValueError, match=r"No text in .*common-licenses for: LGPL-2$"):
        components.component_list(root, "linux-x86_64")


def test_the_same_build_gives_the_same_list_and_a_changed_engine_a_new_one(root: Path) -> None:
    first = components.component_list(root, "linux-x86_64")
    assert components.component_list(root, "linux-x86_64") == first
    write(root / components.RESOURCES / "caissa" / "caissa", b"rebuilt")
    second = components.component_list(root, "linux-x86_64")
    assert second["serialNumber"] != first["serialNumber"]
    assert named(second, "Caissa")["hashes"] != named(first, "Caissa")["hashes"]


def test_windows_needs_the_windows_engines(root: Path) -> None:
    with pytest.raises(ValueError, match=r"Missing bundled engine: .*stockfish\.exe"):
        components.component_list(root, "windows-x86_64")
    checkout(root, ".exe")
    assert named(components.component_list(root, "windows-x86_64"), "Stockfish")["hashes"]


def fixed_info(major: int, minor: int, build: int, revision: int) -> SimpleNamespace:
    return SimpleNamespace(
        Signature=0xFEEF04BD,
        StrucVersion=0x00010000,
        FileVersionMS=(major << 16) | minor,
        FileVersionLS=(build << 16) | revision,
        ProductVersionMS=0,
        ProductVersionLS=0,
    )


def fake_pefile(monkeypatch: pytest.MonkeyPatch, records: dict[str, list[SimpleNamespace]]) -> None:
    def open_pe(path: str, *, fast_load: bool) -> Any:
        fixed = records[Path(path).name]
        for i, record in enumerate(fixed):
            record.get_file_offset = lambda i=i: 1000 + i * 100 + 40
        return nullcontext(
            SimpleNamespace(
                VS_VERSIONINFO=[
                    SimpleNamespace(
                        ValueLength=52,
                        Type=0,
                        Length=92,
                        get_file_offset=lambda i=i: 1000 + i * 100,
                    )
                    for i in range(len(fixed))
                ],
                VS_FIXEDFILEINFO=fixed,
                parse_data_directories=lambda **kwargs: None,
            )
        )

    monkeypatch.setitem(
        sys.modules,
        "pefile",
        SimpleNamespace(
            PE=open_pe,
            DIRECTORY_ENTRY={"IMAGE_DIRECTORY_ENTRY_RESOURCE": 2},
            PEFormatError=ValueError,
        ),
    )
    monkeypatch.setattr(
        components,
        "version_resource_leaves",
        lambda pe, *args: [(1000 + i * 100, 92) for i in range(len(pe.VS_FIXEDFILEINFO))],
    )


def test_windows_lists_the_microsoft_runtimes_beside_the_server(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout(root, ".exe")
    internal = root / components.RESOURCES / "spot64-server" / "_internal"
    runtime_files = {
        "VCRUNTIME140.dll": (14, 40, 33810, 0),
        "MSVCP140.dll": (14, 44, 35211, 0),
        "VCRUNTIME140_1.dll": (14, 44, 35211, 0),
        "ucrtbase.dll": (10, 0, 26100, 1742),
        "api-ms-win-core-file-l1-1-0.dll": (10, 0, 26100, 1742),
    }
    for name in ("python312.dll", "libssl-3-x64.dll", *runtime_files):
        write(internal / name, name)
    fake_pefile(
        monkeypatch, {name: [fixed_info(*version)] for name, version in runtime_files.items()}
    )
    document = components.component_list(root, "windows-x86_64")
    expected = {
        ("Microsoft Visual C++ Redistributable", "14.40.33810.0"): ["VCRUNTIME140.dll"],
        ("Microsoft Visual C++ Redistributable", "14.44.35211.0"): [
            "MSVCP140.dll",
            "VCRUNTIME140_1.dll",
        ],
        ("Microsoft Universal C Runtime", "10.0.26100.1742"): [
            "api-ms-win-core-file-l1-1-0.dll",
            "ucrtbase.dll",
        ],
    }
    runtimes = {
        (part["name"], part["version"]): part
        for part in document["components"]
        if part["name"].startswith("Microsoft ")
    }
    assert runtimes.keys() == expected.keys()
    for key, names in expected.items():
        runtime = runtimes[key]
        terms = (
            "Microsoft Visual Studio distributable code terms"
            if key[0] == "Microsoft Visual C++ Redistributable"
            else "Microsoft Windows SDK distributable code terms"
        )
        assert runtime["licenses"] == [{"license": {"name": terms}}]
        assert runtime["components"] == [
            {
                "type": "file",
                "name": name,
                "version": key[1],
                "hashes": [
                    {"alg": "SHA-256", "content": hashlib.sha256(name.encode()).hexdigest()}
                ],
            }
            for name in names
        ]
    write(internal / "vendor.dll", "unknown")
    with pytest.raises(ValueError, match=r"no listed component: \['vendor.dll'\]"):
        components.component_list(root, "windows-x86_64")


@pytest.mark.parametrize("damage", ["missing", "signature", "word", "conflicting"])
def test_windows_refuses_missing_or_malformed_file_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    name = "VCRUNTIME140.dll"
    write(tmp_path / "_internal" / name, b"runtime")
    records = [fixed_info(14, 44, 35211, 0)]
    if damage == "missing":
        records.clear()
    elif damage == "signature":
        records[0].Signature = 0
    elif damage == "word":
        records[0].FileVersionLS = -1
    else:
        records.append(fixed_info(14, 40, 33810, 0))
    fake_pefile(monkeypatch, {name: records})
    with pytest.raises(ValueError, match=f"Missing or malformed VS_FIXEDFILEINFO.*{name}"):
        components.windows_runtimes(tmp_path)


def version_resource_pe() -> bytearray:
    """A minimal PE32 resource-only fixture with two language leaves, no executable code."""
    data = bytearray(1024)
    struct.pack_into("<2s", data, 0, b"MZ")
    struct.pack_into("<I", data, 60, 64)
    struct.pack_into("<4sHHIIIHH", data, 64, b"PE\0\0", 0x14C, 1, 0, 0, 0, 224, 0x2102)
    optional = 88
    struct.pack_into("<H", data, optional, 0x10B)
    struct.pack_into("<III", data, optional + 28, 0x400000, 4096, 512)
    struct.pack_into("<II", data, optional + 56, 8192, 512)
    struct.pack_into("<I", data, optional + 92, 16)
    struct.pack_into("<II", data, optional + 112, 4096, 512)
    struct.pack_into(
        "<8sIIIIIIHHI", data, 312, b".rsrc", 512, 4096, 512, 512, 0, 0, 0, 0, 0x40000040
    )
    # Resource type / name / language directories and the two data descriptors.
    for offset, count in ((0, 1), (24, 1), (48, 2)):
        struct.pack_into("<IIHHHH", data, 512 + offset, 0, 0, 0, 0, 0, count)
    for offset, key, target in (
        (16, 16, 0x80000018),
        (40, 1, 0x80000030),
        (64, 1033, 80),
        (72, 1036, 96),
    ):
        struct.pack_into("<II", data, 512 + offset, key, target)
    for descriptor, payload in ((80, 128), (96, 256)):
        struct.pack_into("<IIII", data, 512 + descriptor, 4096 + payload, 96, 0, 0)
        start = 512 + payload
        struct.pack_into("<HHH", data, start, 96, 52, 0)
        key_bytes = "VS_VERSION_INFO\0".encode("utf-16-le")
        data[start + 6 : start + 6 + len(key_bytes)] = key_bytes
        struct.pack_into(
            "<13I", data, start + 40, 0xFEEF04BD, 0x10000, 0x000E002C, 0x898B0000, *([0] * 9)
        )
    return data


@pytest.mark.parametrize(
    ("offset", "fmt", "value"),
    [
        (640, "<H", 65535),  # header extends beyond resource data
        (596, "<I", 92),  # data descriptor shorter than the header's declared length
        (204, "<I", 300),  # data directory excludes the second version payload
        (774, "<H", ord("X")),  # second leaf's malformed key is skipped by pefile
        (588, "<I", 0x7FFFFFFF),  # second language's data descriptor is skipped
    ],
)
def test_windows_rejects_inconsistent_version_resource_extents(
    tmp_path: Path, offset: int, fmt: str, value: int
) -> None:
    pytest.importorskip("pefile")
    path = tmp_path / "VCRUNTIME140.dll"
    data = version_resource_pe()
    path.write_bytes(data)
    assert components.dll_file_version(path) == "14.44.35211.0"
    struct.pack_into(fmt, data, offset, value)
    path.write_bytes(data)
    with pytest.raises(ValueError, match="Missing or malformed VS_FIXEDFILEINFO"):
        components.dll_file_version(path)


def test_refuses_a_shipped_asset_without_a_listed_licence(root: Path) -> None:
    write(root / components.WEB / "pieces" / "newset" / "wK.svg", "<svg/>")
    with pytest.raises(ValueError, match="pieces/newset/wK.svg"):
        components.component_list(root, "darwin-aarch64")


def test_lists_every_piece_set_the_web_client_ships() -> None:
    public = components.ROOT / "apps" / "spot64-web" / "public"
    sets = {path.name for path in (public / "pieces").iterdir() if path.is_dir()}
    listed = {
        pattern.split("/")[1]
        for _, _, patterns in components.ASSETS
        for pattern in patterns
        if pattern.startswith("pieces/")
    }
    assert sets <= listed


def test_lists_no_asset_with_a_non_commercial_licence() -> None:
    assert not [name for name, licence, _ in components.ASSETS if "-NC" in licence]


def test_refuses_a_listed_asset_the_build_does_not_ship(root: Path) -> None:
    (root / components.WEB / "pieces" / "sophia" / "x.svg").unlink()
    with pytest.raises(ValueError, match="Sophia pieces is listed but not in the web build"):
        components.component_list(root, "darwin-aarch64")


def test_refuses_a_web_licence_heading_it_cannot_read(root: Path) -> None:
    notices = root / components.RESOURCES / "notices" / "WEB_THIRD_PARTY_LICENSES.md"
    notices.write_text(WEB_LICENSES + "## react 19.2.7 MIT\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected web licence heading: ## react 19.2.7 MIT"):
        components.component_list(root, "darwin-aarch64")


def test_refuses_an_unknown_platform(root: Path) -> None:
    with pytest.raises(ValueError, match="Unknown platform: darwin-x86_64"):
        components.component_list(root, "darwin-x86_64")


def test_writes_the_list_from_the_command_line(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(components, "ROOT", root)
    assert components.main(["linux-x86_64", str(tmp_path / "lists")]) == 0
    output = tmp_path / "lists" / "spot64-0.9.0-preview.20261207.1-linux-x86_64.cdx.json"
    assert json.loads(output.read_text())["metadata"]["component"]["name"] == "Spot64"
    assert components.main(["linux-x86_64"]) == 2
