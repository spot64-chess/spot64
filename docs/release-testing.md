# Testing a release candidate

This is the **Test** step of [rule 32](../CONTRIBUTING.md#pull-requests-ci-and-releases) for the **Stable** channel. After Tom publishes an owner-annotated `vX.Y.Z` tag from `release/X.Y` as a GitHub pre-release, each tester installs it on their machines and works through this list. Tom also runs the integration test. A version is promoted to Stable only when every machine below reports it clean. Automatic **Preview** builds (numeric patch tags after Stable 0.3.0; earlier tags use `vX.Y.Z-preview.YYYYMMDD.N`) skip this list: CI decides whether they ship.

Testers get the candidate either way:

- **In the app:** tick **Settings → Downloads → Get Preview builds**; the app checks at once. Preview players receive a version's release candidates, because `X.Y.Z` is newer than every `X.Y.Z-preview` build. While such a candidate is being tested, no Preview builds are published, so Preview players stay on the candidate until it is promoted to Stable, even though `main` already carries the next version. Once a Preview build of the next version is out, a later patch candidate of a Stable version is older than it, so install that candidate by hand.
- **By hand:** download it from its release page, `https://github.com/spot64-chess/spot64/releases/tag/vX.Y.Z`. Use this for the `.deb`, which never updates itself, and for a first install.

## Who tests where

| Machine | Tester | Installers |
|---|---|---|
| `mac` | Tom | `.dmg` |
| `linux-5090` | Sydney | `.AppImage`, then `.deb` |
| `windows-4080` | Sydney | `-setup.exe` |
| `mac-old` | Tom, when it can run the build | `.dmg` |

## Tracking

When he publishes the release candidate, Tom opens an issue titled `Test vX.Y.Z` on the [Spot64 board](https://github.com/orgs/spot64-chess/projects/1). It has one checkbox per machine and links to this page.

- Each tester comments one line per machine: `vX.Y.Z on <machine>: clean`, or `vX.Y.Z on <machine>: #N, #M` listing the defects found.
- Every defect is its own issue, labelled `bug`, with the version, machine, installer, steps, what happened and what should have happened. Attach `logs/server.log` from the data directory only after reading it for anything private.
- A fix merges into `main` through a normal pull request, and a second pull request cherry-picks it, including its `[Unreleased]` change log line, onto `release/X.Y` ([rule 32](../CONTRIBUTING.md#pull-requests-ci-and-releases)). Tom prepares the next patch version's change log section against the previous promoted Stable and starts an empty `[Unreleased]` (rule 30). The patch version is published from `release/X.Y` as a new release candidate and tested again from the top of this list. The failed candidate keeps its version and stays a GitHub pre-release.

Consolidate the recorded checks and release tracking links using the advisory [release receipt](release-receipt.md), without replacing this acceptance procedure.

## On every machine

Work in order, and stop at the first step that blocks the rest. A step that needs the network says so.

1. **Download and check.** Download the installer from the release candidate's page and compare its SHA-256 digest with the one shown on that page ([how](getting-started.md#open-an-unsigned-installer-safely)). A tester who received the candidate in the app skips the download but installs the `.deb` by hand on `linux-5090`.
2. **Install** as the [user guide](user-guide.md#install-on-your-os) describes for your OS. Note every warning the OS shows and whether the guide's steps got you past it.
3. **First run.** One Spot64 window opens, centred, on the **Play** board. Check that **Start game** is available without filling in a form. **Settings → About → Version** shows version `X.Y.Z`. Minimise the window, then launch again; the same window comes forward.
4. **Play.** Play an untimed game against level 3: take back a pair of moves, use all three hint steps, make a premove while the bot thinks, then resign. Start a timed game, check that both clocks run, and resign it.
5. **Review.** Both games appear under **Review**, and their analysis finishes. Open one: accuracy, the win-probability graph and your mistakes show, and a lesson retry accepts a correct move.
6. **Import games** (network). Import 10 games by a Lichess username, then 5 by a Chess.com username. New and duplicate counts are reported, and analysis finishes for every game.
7. **Train.** Complete one Daily Training lesson. **Profile** then shows the updated skill.
8. **Puzzles** (network). Choose **Download puzzles**, navigate away and back while it runs, and let it finish. Solve one daily puzzle and miss one on purpose. The miss goes into the review schedule, not under **Your mistakes**, which lists game lessons only: reopen **Puzzles** after a minute or two, and its overdue review count has gone up by one.
9. **Analysis Board.** Engine lines appear. **Explain lines** gives an explanation, and the position health panel shows both sides.
10. **Library.** Open a famous game, and import a short repertoire PGN under **Library → Your repertoires** and practise one decision from it.
11. **Settings.** Change the piece set and the board, turn on move sounds, and choose **Send feedback → Open GitHub issue**: your browser opens the prefilled form. Don't submit it.
12. **Relaunch.** Resize and move the window, then quit from the app menu. Reopen Spot64: the window, games, progress and settings are still there. Repeat maximised and full screen.
13. **Logs.** **Settings → About → Desktop log** opens the log. Check that it contains no tracebacks.

On `linux-5090` only, with Ollama running and the [recommended narrator model](how-it-works.md#the-recommended-narrator-model) installed: turn on optional local wording in **Settings → Downloads → Local explanations**, analyse a new game, and check that its explanations use the model's wording rather than the built-in template.

## From the second release on

Also test the upgrade, on an install that is still on Stable (**Get Preview builds** cleared, so it hasn't already received the candidate). Install the candidate over the previous Stable release after that release has run at least once, then check:

- **Settings → About → Version** shows the new version.
- `backups/` in the data directory holds a `spot64-*-before-X.Y.Z-*.db` copy.
- Earlier games and progress are still there, and the bot answers a move.

After promotion, Tom checks the in-app update from the previous Stable release on his Mac, with **Get Preview builds** cleared: **Settings → Downloads → Check for updates** shows an offer without requesting the installer. Choose **Update**, then **Restart to update**. Only the last action may install the verified package. A cancelled download drops the partial response and returns to the offer.

## Switching channels

On `mac`, for every release, check both directions:

- **Stable to Preview:** tick **Get Preview builds**. The app checks at once and offers the newest Preview build, or the candidate.
- **Preview to Stable:** clear the box while a Preview build newer than Stable is installed. The app offers nothing and says it stays on that build until a Stable release passes it. It never installs an older version.

## Tom's integration test

- `scripts/check.sh` with every section passes on the commit that `vX.Y.Z` tags.
- On that commit, CI's desktop jobs (the smoke test and installer builds on all three OSes, including the signed-update test), which every push to `release/X.Y` runs, and the Release workflow run for the tag are all green.
- The release page has every installer, update bundle and `.sig` file, a component list `spot64-X.Y.Z-<platform>.cdx.json` for each of the three platforms, and `latest.json`, and `latest.json` names version `X.Y.Z`.
- Both the default provenance and the selected-build-source attestation pass for each installer, as [Check where a release came from](#check-where-a-release-came-from) describes.

### Reproduce the local signed-updater check

The Desktop workflow also runs a self-contained acceptance check against real
installed test apps, without a GitHub release or production signing credentials.
It builds two fixture versions (`0.6.1` and `0.6.2`), generates an ephemeral
test-only signing key and binds the fixture feed to loopback. The installed app
uses a separate test bundle identifier and an explicitly selected temporary data
directory. Use a disposable checkout on a dedicated test machine or VM, not a
machine with a running Spot64 instance. In particular, the Windows NSIS and
Linux `.deb` checks perform OS-level installs; use disposable Windows and Linux
machines without a real Spot64 installation.

Install the OS build prerequisites and tool versions from the
[Desktop workflow](../.github/workflows/desktop.yml), then run from the disposable
checkout:

```sh
uv sync --frozen --all-groups --python-preference only-managed
pnpm install --frozen-lockfile
cargo install cargo-about --version 0.8.2 --locked
pnpm --dir apps/spot64-web build
uv run --no-sync python scripts/build-server.py
uv run --no-sync python scripts/desktop-update-e2e.py
```

On headless Linux, replace the final command with the workflow's
`xvfb-run -a -s '-screen 0 1440x1000x24' dbus-run-session -- uv run --no-sync python scripts/desktop-update-e2e.py`.
The test installs its fixture `.deb` with `sudo dpkg -i` to check that self-update
is unavailable for that package.

The acceptance receipts in `build/desktop-evidence/update/` cover:

- Correctly signed upgrade with progress, explicit restart, new running version,
  retained fixture player and database backup.
- Modified bundle, invalid signature and mismatched signed version rejection.
- Missing `latest.json` (HTTP 404) and malformed JSON (HTTP 200) on the local
  feed. Each check must reach the real native updater and Settings must report
  failure; the installed executable, fixture player and version remain intact,
  no download starts and no upgrade backup is created.
- After restoring valid current-version metadata, relaunch the same unchanged
  installation and check again: the native updater and Settings report up to
  date, with the same player. This proves recovery on a subsequent launch,
  not an in-process retry.
- The `.deb` reports self-update unavailable with its manual download link.

Run the applicable checks on macOS arm64, Windows x64 and Linux x64. The local
fixture keys and metadata do not replace the production-key verification,
installer checks or manual release-candidate checks above.

## Offline game and puzzle import checks

With the development dependencies already installed, run from the source checkout:

```sh
uv run --offline --no-sync pytest -q tests/integration/test_online_import_api.py \
    tests/unit/test_puzzle_import.py tests/unit/test_puzzle_import_job.py -k loopback
```

These tests use synthetic games and a small compressed puzzle CSV, with a scripted HTTP
service bound to `127.0.0.1` on a free port. No provider account, actual player data or
external credentials are needed. The game import tests call the authenticated API and
real Lichess and Chess.com adapters, using an isolated HTTP client directed at the loopback service. Chess.com
history pages are fetched newest-first; Lichess returns a bounded PGN stream rather
than multiple pages. The puzzle tests exercise the desktop import API and the operator
CLI using the real downloader and importer with isolated catalog databases and files.
They cover rate limits, interrupted bodies, streamed replies, invalid responses,
explicit retry, persisted results, duplicate suppression and temporary-file cleanup.

These checks do not contact live providers, exercise DNS/TLS or provider authentication,
measure production rate-limit or availability behavior, download the full puzzle database,
run downstream game analysis or exercise the installed desktop UI. They supplement but
do not replace the network and manual release checks above.

## Check where a release came from

Each release lists its components per platform in `spot64-X.Y.Z-<platform>.cdx.json` (CycloneDX 1.5), for `darwin-aarch64`, `windows-x86_64` and `linux-x86_64`. Before publishing, the Release workflow verifies every installer, update bundle and component list, then records GitHub attestations for them. Releases without component lists were published before this and have no attestations.

With the [GitHub CLI](https://cli.github.com/), check a downloaded file:

```sh
gh attestation verify Spot64_X.Y.Z_aarch64.dmg -R spot64-chess/spot64 \
  --signer-workflow spot64-chess/spot64/.github/workflows/release.yml
```

This verifies the file's digest and the Release workflow that signed it. The default SLSA source commit identifies the workflow trigger; the Preview gate can select a different commit to build. It is not sufficient for checking the build source.

For releases with the `build-source/v1` predicate, fetch the named immutable release tag from the official repository (not the rolling `preview` tag). From a current Spot64 source checkout, run:

```sh
tag=vX.Y.Z  # legacy Preview tags also accept vX.Y.Z-preview.YYYYMMDD.N
git fetch https://github.com/spot64-chess/spot64.git tag "$tag"
python3 scripts/release/source_provenance.py verify Spot64_X.Y.Z_aarch64.dmg "$tag"
```

The command verifies the artifact digest and Release workflow signer with GitHub CLI, then requires the signed selected-build commit and tag to match the fetched tag and its commit. If the tag is absent, the custom attestation is missing (older releases), or the claim does not match, verification fails. Use both commands for each installer, update bundle and component list.

To check that a component list was attested for an installer, add `--predicate-type https://cyclonedx.org/bom`:

```sh
gh attestation verify Spot64_X.Y.Z_aarch64.dmg -R spot64-chess/spot64 \
  --signer-workflow spot64-chess/spot64/.github/workflows/release.yml \
  --predicate-type https://cyclonedx.org/bom
```

| Platform | Its component list covers |
|---|---|
| `darwin-aarch64` | `.dmg`, `.app.tar.gz` |
| `windows-x86_64` | `-setup.exe` |
| `linux-x86_64` | `.AppImage`, `.deb`; libraries only the AppImage bundles carry the property `spot64:installer` = `AppImage` |

## Rebuild a release

A rebuild checks that a release contains what its tag's source builds. The goal ([#163](https://github.com/spot64-chess/spot64/issues/163), decision (a)) is identical *unsigned* contents: the rebuilt app's files hash the same as the release's, and every known difference is listed. Installer bytes are not compared; DMG, NSIS and AppImage packaging and signing are not deterministic.

With the release's tools, a rebuild has the same files, byte for byte, whatever folder it is built in. Two rebuilds at different paths on GitHub's runners matched completely on macOS (675 files), Windows (764) and Linux (1,074). A rebuild with another compiler or SDK differs only in the native files listed below: 17 of 675 on a Mac with Xcode 27.3 against a runner's Xcode 16.4 ([#170](https://github.com/spot64-chess/spot64/issues/170)).

**1. Use the release's tools.** The Release workflow (`.github/workflows/release.yml`) builds on GitHub's `macos-15`, `windows-latest` and `ubuntu-22.04` runners with:

| Tool | Version |
|---|---|
| Rust | 1.99.1 |
| Node.js and pnpm | 26 and 10.33.3 |
| `cargo-about` | 0.8.2 (`cargo install cargo-about --version 0.8.2 --locked`) |
| uv | 0.13.13 for the managed release and Desktop installer build |
| CPython | 3.12.16 for the managed release build; the exact `python-build-standalone` build is recorded in the `CPython` component's `spot64:python-build-standalone` property and in the interpreter's `BUILD` file |
| Linux | `libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev patchelf libfuse2` |
| Windows | MSYS2 with `mingw-w64-ucrt-x86_64-gcc` and `mingw-w64-ucrt-x86_64-make`, its `ucrt64/bin` on `PATH`, and Git Bash for the commands below |

These are the packaging pins. The general source/test matrix can still use any Python 3.12 patch: the hosted `actions/setup-python` manifest does not yet carry 3.12.16 on every platform. The component list's `metadata.properties` records the actual build inputs (`spot64:build:*`), including uv, Python and its build, Rust and LLVM, Node/pnpm, cargo-about, native engine compiler, runner image when available, and the operating system's SDK/toolchain observations. On Windows the installed SDK set and default MSVC toolset are observations, not proof of the linker selected by rustc. For historical tags, use the versions in that tag's workflow and release evidence.

**2. Build from the release's own tag:** both Stable and automatic Preview releases use `vX.Y.Z` after the 0.3.0 cutover; older Preview tags use `vX.Y.Z-preview.YYYYMMDD.N`. An automatic numeric Preview has a `spot64-preview` reservation in its tag annotation and release notes. For any automatic Preview, also run the stamp line with that tag, as the Release workflow does; skip it for a Stable candidate or release. Use `--bundles app` on macOS, `nsis` on Windows and `appimage` on Linux, where the Release workflow also sets `NO_STRIP=true` and `APPIMAGE_EXTRACT_AND_RUN=1`. No signing key is needed.

```sh
git clone https://github.com/spot64-chess/spot64 && cd spot64 && git checkout <release tag>
source scripts/release/build-env.sh
uv run --no-project --python-preference only-managed python scripts/release/preview.py stamp <release tag>
export SPOT64_BUILD_CHANNEL=preview  # automatic Preview only; omit for a Stable build
uv sync --frozen --all-groups --python-preference only-managed
pnpm install --frozen-lockfile
pnpm --dir apps/spot64-web build
uv run --no-sync python scripts/build-server.py
pnpm --dir apps/spot64-desktop tauri build --ci --config src-tauri/tauri.bundle.conf.json --bundles app
```

The shared build settings choose the packaging Python patch, derive `SOURCE_DATE_EPOCH` from the selected commit (before Preview stamping), set `PYTHONHASHSEED=0`, remap checkout and Cargo-home paths in Rust code, and tell the linker to leave out the time (Windows) and the object files' paths (macOS). PyInstaller honors the epoch for its Windows PE timestamp; its base-library zip has fixed entry timestamps, and `scripts/build-server.py` sorts its entries. Caissa is built without debug information, which would hold the checkout path. For old tags before this script was introduced, skip the `source` line and use the historical toolchain. The frozen copy omits the two local packages' editable-install records and normalizes the cargo-about report's checkout and registry paths, while retaining package versions, source identities and licence texts. Third-party metadata is kept, except the `RECORD` rows of files outside the package folder, such as command-line scripts, which the app doesn't have.

**3. Compare the component lists.** `uv run --no-sync python scripts/release/components.py <platform> rebuilt-list` writes the rebuild's list. Its components, versions and licences must equal the release's. Only digests of native files may differ, for the reasons below, and so may CPython's parts and, on Linux, the system packages' versions when the rebuild's interpreter or packages aren't the release's:

```sh
diff <(jq -S '[.components[] | {name, version, licenses}]' spot64-X.Y.Z-<platform>.cdx.json) \
  <(jq -S '[.components[] | {name, version, licenses}]' rebuilt-list/spot64-X.Y.Z-<platform>.cdx.json)
```

**4. Unpack both and compare the files.** Check the release file's digest first ([how](getting-started.md#open-an-unsigned-installer-safely)).

| Platform | Unpack the release | Rebuilt files |
|---|---|---|
| macOS | `mkdir released && tar -xzf Spot64_*.app.tar.gz -C released` | `apps/spot64-desktop/src-tauri/target/release/bundle/macos/Spot64.app` |
| Windows | `7z x Spot64_*_x64-setup.exe -oreleased` (7-Zip unpacks the installer without running it) | the same command on `target/release/bundle/nsis/*-setup.exe`, into `rebuilt` |
| Linux | `chmod +x Spot64_*.AppImage && ./Spot64_*.AppImage --appimage-extract` (this runs the AppImage's own unpacker and writes `squashfs-root`) | `apps/spot64-desktop/src-tauri/target/release/bundle/appimage/Spot64.AppDir` |

Then compare, for example on macOS:

```sh
uv run --no-sync python scripts/release/compare.py released/Spot64.app \
  apps/spot64-desktop/src-tauri/target/release/bundle/macos/Spot64.app
```

It prints every file that differs or exists on one side only, with its reason, then a count. A known difference may only change a file's bytes: a missing or extra file, or a symlink to another target, is never one. In the patterns below, `*` stands for part of one file or folder name. It exits 0 when every difference is a known one, and 1 when any is not: report that as a `bug` with the release, platform and the files it names. Use the script from the release's own tag, because older releases have more known differences.

**Known differences** (the list in `scripts/release/compare.py`), when the rebuild's compiler, SDK or system packages aren't the release's:

| Difference | Files | Why |
|---|---|---|
| Native code | the desktop program and the engines | Built by the build machine's compiler and SDK. |
| macOS signing | the frozen server's program, `libpython3.*.dylib`, `*-darwin.so` | PyInstaller signs them again with the build machine's tools. |
| Signature | `_CodeSignature/CodeResources` | Covers the digests of the files above. |
| System libraries | the AppImage's GTK, WebKit and other system libraries, `libgcc_s` and `libstdc++`; on Windows `ucrtbase.dll`, `api-ms-win-*.dll`, `MSVCP140.dll` and `VCRUNTIME140*.dll` | Copied from the build machine's packages or Windows SDK. |

The component list's `metadata.properties` records the release's compiler, SDK and runner image, so you can tell whether a difference can have this cause. **A known difference is not a checked one:** the script can't tell a harmless change in these files from a harmful one. With the release's own tools there should be none, so to check these files too, rebuild on the runner image the component list names and expect `0 known exceptions`.

Everything else must match: the notices, the engines' networks, the tablebases, the Python interpreter and packages (apart from the signing above), and their metadata and licence files. The web client and the server's Python code are inside the desktop program and the server's program. The component list in step 3 names their parts but doesn't compare their code.
