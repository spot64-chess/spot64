# Get started

## Install the desktop app

The unified desktop app opens Spot64 in one window, without a browser tab. It bundles Python and four engines, including Stockfish 11 for coaching: a fresh install analyses with Stockfish 18 and plays the bot levels with Arasan; an existing install keeps the engines it has ([which engines an install uses](engines.md#which-engines-an-install-uses)). No developer tools or separate engine are needed.

**Download the installer for your platform from the [latest published Spot64 release](https://github.com/spot64-chess/spot64/releases/latest).** [Desktop CI](https://github.com/spot64-chess/spot64/actions/workflows/desktop.yml) artifacts are test builds, not release installers.


| Platform | Release asset | Install and open |
| --- | --- | --- |
| **macOS Apple silicon (arm64)** | `.dmg` | Open the disk image, drag **Spot64** into **Applications**, eject the image and launch Spot64 from Applications. |
| **Windows x64** | `-setup.exe` | Run the installer, then launch Spot64 from the Start menu. Installation is for your current user, without administrator rights. |
| **Linux x64 — AppImage** | `.AppImage` | Make the downloaded AppImage executable, then run it from your download folder. Requires FUSE support; otherwise use the Debian package. |
| **Linux x64 — Debian/Ubuntu** | `.deb` | [Install the downloaded package with `apt`](user-guide.md#install-on-your-os), then launch Spot64 from the application menu. |

See [Open an unsigned installer safely](#open-an-unsigned-installer-safely) before the first launch on macOS or Windows.

The desktop app includes signed in-app updates: **Settings → Downloads → Updates** checks GitHub Releases, downloads in the background by default, and waits for **Restart to update**. It never restarts automatically. Linux `.deb` installs do not check for updates; the panel links to the release download instead. See the [updates guide](user-guide.md#updates).

## Open an unsigned installer safely

Spot64 is a free project with one developer, and it does not pay for Apple Developer ID or Windows code-signing certificates. The macOS app is ad-hoc signed and not notarized. The Windows installer has no Authenticode signature. Your operating system therefore cannot confirm who built the download and warns you on first launch. These warnings do not mean the app is harmful, but they also do not tell you it is safe. The steps below confirm that your file is exactly the one published on the Spot64 release, not a corrupted or swapped copy; whether to trust that release is still your decision.

**1. Download only from the [Spot64 releases page](https://github.com/spot64-chess/spot64/releases/latest).** Other mirrors, Desktop CI artifacts and files sent to you by someone else are not release installers.

**2. Check the file's SHA-256 against the release.** GitHub lists a `sha256:` digest for every release file. With the [GitHub CLI](https://cli.github.com/), print the latest release's digests with `gh release view --repo spot64-chess/spot64 --json assets --jq '.assets[] | [.digest, .name] | @tsv'`. Hash your download with the command below. Then compare its output with the hex after `sha256:` for the same file name. Every character must match; letter case does not matter.

- macOS: `shasum -a 256 ~/Downloads/Spot64_*_aarch64.dmg`
- Windows (PowerShell): `Get-FileHash $HOME\Downloads\Spot64_*_x64-setup.exe -Algorithm SHA256 | Format-List Path,Hash`
- Linux AppImage: `sha256sum ~/Downloads/Spot64_*_amd64.AppImage`
- Linux Debian/Ubuntu: `sha256sum ~/Downloads/Spot64_*_amd64.deb`

If the values differ, delete the file and download it again. Do not open a file whose digest does not match.

Releases that include a component list per platform (`spot64-<version>-<platform>.cdx.json`) also carry GitHub attestations. With the GitHub CLI, `gh attestation verify <your file> -R spot64-chess/spot64 --signer-workflow spot64-chess/spot64/.github/workflows/release.yml` checks the file's digest and Release workflow signer. For releases with a selected-build-source attestation, also verify that the signed build commit matches the release tag. See [Check where a release came from](release-testing.md#check-where-a-release-came-from), which also explains how to rebuild a release yourself.

**3. macOS: allow Spot64 once.**

1. Drag Spot64 to **Applications** and open it. macOS refuses because it cannot verify the developer. Choose **Done**, not **Move to Trash**.
2. Open **System Settings → Privacy & Security**. Under **Security**, select **Open Anyway** next to the Spot64 message. The button appears for about an hour after the blocked launch; open Spot64 again if it is missing.
3. Confirm **Open Anyway** and enter your login password. macOS remembers this exception for Spot64.

Since macOS 15, Control-click → **Open** no longer bypasses this check; use **Open Anyway**. If the **Open Anyway** button never appears, you can instead remove the download flag from this one app in Terminal: `xattr -dr com.apple.quarantine /Applications/Spot64.app`. On a Mac managed by your work or school, ask its administrator rather than working around their settings. Never turn Gatekeeper off for the whole Mac with `spctl --master-disable` or similar. **If macOS says Spot64 is damaged or will damage your computer, stop.** That is not the unsigned-developer warning. Delete the file and download it again, then check the digest.

**4. Windows: get past SmartScreen.**

- If **Windows protected your PC** appears, select **More info**, check that the file name is the one you verified, then select **Run anyway**.
- Alternatively, before running the installer, right-click it, choose **Properties**, tick **Unblock** and select **OK**. This removes the downloaded-from-the-internet mark from that one file.
- **Smart App Control** blocks unsigned apps that it has no reputation data for, and it offers no per-app exception. If it blocks the installer, the only way to run Spot64 is to turn Smart App Control off in **Windows Security → App & browser control → Smart App Control settings**. That removes its protection for every app, so decide whether the trade-off is acceptable for your PC before you change it.

**5. Linux needs no bypass.** AppImages and `.deb` packages carry no platform signature to check; verify the digest as in step 2.

**After installation, updates are verified for you.** On macOS, Windows and the AppImage, **Settings → Downloads → Updates** installs an update only if its signature matches Spot64's update key (key id `A1BF33DC0D262D9E`, listed in [SECURITY.md](../SECURITY.md)). This is separate from operating-system code signing. The `.deb` package does not update itself. Whenever you install a version by downloading it yourself, including every `.deb` update, repeat steps 1, 2 and the step for your system.

## Build the macOS app (Apple silicon)

You can also build the unified desktop app locally.
It opens one window with the whole client, not a browser tab or a status window.
You need Xcode Command Line Tools, Rust, uv with managed Python 3.12+, Node.js 26+ and pnpm 10.33.3:

```sh
uv sync --locked --group build --python-preference only-managed
pnpm install --frozen-lockfile
cargo install cargo-about --version 0.8.2 --locked
pnpm --dir apps/spot64-web build
uv run --no-sync python scripts/build-server.py
SPOT64_UPDATER_DRY_RUN=1 pnpm --dir apps/spot64-desktop tauri build --config src-tauri/tauri.bundle.conf.json --bundles app
open apps/spot64-desktop/src-tauri/target/release/bundle/macos/Spot64.app
```

The build bundles Python, Stockfish 18, Stockfish 11, Caissa 2.0 and Arasan 26.1, their networks and their licences/source; runtime needs no developer tools or system Stockfish. It is **unsigned and not notarized** (ad-hoc signing only). If macOS blocks a trusted build, use **System Settings → Privacy & Security → Open Anyway**; never disable Gatekeeper globally.

This is an explicit development dry run: it skips the production public-key guard and cannot consume production updates. The published installers use the production updater key; never use the test-only updater overlay for a release.

Quit with **⌘Q**, the application menu or by closing the window; another launch focuses the existing window. Data and logs live in `~/Library/Application Support/org.spot64.desktop`. The fixed shell origin keeps your player signed in even when the loopback server port changes; retain the app's local storage as well as its database. Older desktop data is not migrated.

In **Settings → Downloads**, use **Puzzle library** to download puzzles or **Import a puzzle file** to add a local file. Manage app updates in **Settings → Downloads → Updates**. Browser and container installation below is unchanged. See the [user guide](user-guide.md) and [third-party notices](../THIRD_PARTY_NOTICES.md).

## Docker

No local Python, Node or Stockfish needed:

```sh
docker build -t spot64 .
docker run --name spot64 -p 127.0.0.1:8001:8001 -v spot64-data:/data spot64
```

Open `http://127.0.0.1:8001`. The image supports Linux amd64 and arm64, bundles Stockfish 18, Stockfish 11, Caissa 2.0 and Arasan 26.1, runs as a non-root user and keeps its database in the `spot64-data` volume. Fresh installations analyse with Stockfish 18 and play the bot ladder with Arasan. Stop with Ctrl-C and resume with `docker start -a spot64`; your games survive as long as you reuse the volume.

## From source

You need [uv](https://docs.astral.sh/uv/), Python 3.12+, Node.js 26+, [pnpm](https://pnpm.io/installation) 10.33.3, and Stockfish 18+ available as `stockfish` on your `PATH`.

```sh
git clone https://github.com/spot64-chess/spot64.git
cd Spot64
uv sync --locked
pnpm --dir apps/spot64-web install --frozen-lockfile
pnpm --dir apps/spot64-web build
uv run spot64-cli serve
```

This serves the app and API at `http://127.0.0.1:8001` and opens your browser. Use `--no-browser` to skip that, or `--port 8061` for another port. Spot64 binds to loopback by default (`--host` changes the address); it is not a hardened LAN or hosted deployment. To keep the database somewhere specific:

```sh
SPOT64_DATABASE_URL="sqlite:////absolute/path/to/spot64.db" uv run spot64-cli serve
```

## Your first session

1. Spot64 opens on the **Play** board. Change **Bot level** if you like, then select **Start game**. Your name is optional: add it in **Settings → You → Your name**.

   ![Play a bot opens on the starting board with Bot level, Start game, Play as and Time control beside it.](../assets/screenshot-play-setup.png)

2. When the game ends, select **Review this game** to open it in **Review**. You can also use **Review → Import games** for a Lichess/Chess.com username or PGN. Let analysis finish, then choose a mistake and retry it.
3. Open **Train** for a lesson or **Safe or blunder**, or start **Practise this win** from **Review tools (⋯)** in an eligible review. **Your progress**, on Today, shows your accuracy, ratings and patterns; a figure with too little behind it says **Not enough games yet**.
4. Explore **Library** for repertoires and community packs. Use **Settings → About → Send feedback** to preview a GitHub issue draft; Spot64 sends nothing itself.

Puzzles need a one-time import of the free [Lichess puzzle database](https://database.lichess.org/#puzzles) (CC0). Nothing is downloaded automatically:

```sh
uv run spot64-cli puzzles import --download --json
```

The download is about 310 MB. See [Import a puzzle catalog](how-it-works.md#import-a-puzzle-catalog) for local files, Docker and filters. In the desktop app, open **Settings → Downloads → Puzzle library** to download, or **Import a puzzle file** to add a local file.

## Development

`scripts/run.sh` starts the development setup: the API on `http://127.0.0.1:8001` and the hot-reloading Vite client on `http://127.0.0.1:5173`. The API does not reload, so restart the script after Python changes. `scripts/check.sh` runs the full local gate (Ruff, mypy, pytest, the web build and tests, Playwright, and the UI layout checks); it needs `stockfish` on `PATH`, Playwright's Chromium (`pnpm --dir apps/spot64-web exec playwright install chromium`), and ports 5173 and 8064 free.

## Optional extras

- **Maia weights.** Spot64 never bundles, downloads or hosts Maia weights. If you have the right to use a checkpoint, follow the [Maia guide](maia.md).
- **Local wording.** Opt into an installed Ollama model in **Settings → Downloads → Local explanations**. It can reword new explanations, not change engine verdicts; unavailable or rejected wording falls back to built-in templates. See [the recommended model and how to install it](how-it-works.md#the-recommended-narrator-model) and the [privacy boundary](user-guide.md#optional-local-explanation-wording).
