# Licence manifest

This page says which licence covers each kind of file Spot64 ships, and what you must do when you pass that file on. It is a summary to find your way: the full licence texts and notices linked in the last column are what counts. Sources, versions and checksums are in [Third-party notices](../THIRD_PARTY_NOTICES.md).

Spot64 as a whole is licensed under the [GNU General Public License v3.0](../LICENSE). An asset below keeps its own licence, inside Spot64 and outside it.

No file below is limited to non-commercial use, and a test fails when one is added with such a licence.

The bundled engines, fonts, artwork and data are in the desktop installers and the Docker image. `tests/unit/test_licence_manifest.py` fails when a bundled file or engine has no row here ([Adding an asset](#adding-an-asset)).

## Software

| Asset | Licence | What you must do | Full text | In the component list |
|---|---|---|---|---|
| Spot64: the server, web client, desktop app and `packages/chess-lesson-spec` | GPL-3.0-or-later | Keep the notices, pass on the licence and offer the source, with your changes under the same licence | [LICENSE](../LICENSE) | — |
| Factor code ported from the Stockfish Evaluation Guide | GPL-3.0 | As for Spot64 | [Notices](../THIRD_PARTY_NOTICES.md#stockfish-evaluation-guide) | — |
| Python and the Python packages in `uv.lock` | The licence of each package | Keep the licence files that come with each package | [Docker image](../THIRD_PARTY_NOTICES.md#other-software-in-the-local-docker-image), [desktop app](../THIRD_PARTY_NOTICES.md#other-software-in-the-macos-apple-silicon-app) | `pkg:pypi/*`, `pkg:generic/cpython@*` |
| JavaScript packages in the web client, from `pnpm-lock.yaml` | The licence of each package | Keep `THIRD_PARTY_LICENSES.md`, which the web build writes | [Notices](../THIRD_PARTY_NOTICES.md#other-software-in-the-local-docker-image) | `pkg:npm/*` |
| Rust crates in the desktop app, from `Cargo.lock` | The licence of each crate | Keep `notices/rust-licenses.html`, which the desktop build writes | [Notices](../THIRD_PARTY_NOTICES.md#other-software-in-the-macos-apple-silicon-app) | `pkg:cargo/*` |
| Debian packages in the Docker image | The licence of each package | Keep `/usr/share/doc/<package>/copyright` | [Notices](../THIRD_PARTY_NOTICES.md#other-software-in-the-local-docker-image) | — |

## System libraries in the installers

These files come from the operating system's makers, not from this repository. The [component list](#component-lists) on each release page names every one with its version.

| Installer | Asset | Licence | What you must do | Full text | In the component list |
|---|---|---|---|---|---|
| Linux AppImage | Libraries from Ubuntu 22.04 packages, among them GTK, WebKitGTK, GStreamer and GLib | The licence of each package: about half are under the LGPL, most others under MIT, BSD or similar licences | Keep `usr/share/doc/<package>/copyright` in the AppImage. For LGPL and GPL packages, also pass on the licence and the package's source, or say where to get that exact version. Don't stop anyone from replacing an LGPL library | [Notices](../THIRD_PARTY_NOTICES.md#system-libraries-in-the-linux-installers) | `pkg:deb/ubuntu/*`, `/usr/share/common-licenses/*` |
| Linux AppImage and Debian package | GCC's runtime libraries, `libgcc-s1` and `libstdc++6` | GPL-3.0-or-later with the GCC Runtime Library Exception | Pass on the licence with its exception, and the source or where to get it | [Notices](../THIRD_PARTY_NOTICES.md#system-libraries-in-the-linux-installers) | `pkg:deb/ubuntu/libgcc-s1@*`, `pkg:deb/ubuntu/libstdc%2B%2B6@*` |
| Windows installer | Microsoft's Universal C Runtime and Visual C++ runtime | Microsoft's terms for distributable code, not a free software licence | Pass them on unchanged, only as part of Spot64 and only for Windows. Keep Microsoft's notices, and pass them on under terms that protect these files at least as much as Microsoft's | [Notices](../THIRD_PARTY_NOTICES.md#microsoft-runtimes-in-the-windows-installer) | `Microsoft Universal C Runtime`, `Microsoft Visual C++ Redistributable` |

## Engines

Each engine is a separate program that Spot64 starts. Its source archive and licence sit beside it in the installers and the Docker image; keep them together.

| Program | Asset | Licence | What you must do | Full text | In the component list |
|---|---|---|---|---|---|
| `stockfish` | Stockfish 18 and its two networks | GPL-3.0-or-later | Pass on the licence and the source archive | [Notices](../THIRD_PARTY_NOTICES.md#stockfish) | `Stockfish` |
| `stockfish11` | Stockfish 11 | GPL-3.0-or-later | Pass on the licence and the source archive | [Notices](../THIRD_PARTY_NOTICES.md#stockfish-11-coaching-sidecar) | `Stockfish 11` |
| `caissa` | Caissa 2.0, its network and Fathom | MIT | Keep the copyright and licence notices | [Notices](../THIRD_PARTY_NOTICES.md#caissa) | `Caissa`, `Fathom` |
| `arasan` | Arasan 26.1, its network and Fathom | MIT | Keep the copyright and licence notices | [Notices](../THIRD_PARTY_NOTICES.md#arasan) | `Arasan`, `Fathom` |

## Fonts

| Files | Asset | Licence | What you must do | Full text |
|---|---|---|---|---|
| `apps/spot64-web/public/fonts/inter-*` | Inter | OFL-1.1 | Keep the copyright and licence with the font, and don't sell the font on its own | [Licence](../apps/spot64-web/public/fonts/inter-OFL.txt) |
| `apps/spot64-web/public/fonts/playfair-display-*` | Playfair Display | OFL-1.1 | As for Inter; a modified font must not be called "Playfair Display" | [Licence](../apps/spot64-web/public/fonts/playfair-display-OFL.txt) |
| `apps/spot64-web/public/fonts/host-grotesk-*` | Host Grotesk | OFL-1.1 | As for Inter | [Licence](../apps/spot64-web/public/fonts/host-grotesk-OFL.txt) |
| `apps/spot64-web/public/fonts/jetbrains-mono*` | JetBrains Mono | OFL-1.1 | As for Inter | [Licence](../apps/spot64-web/public/fonts/jetbrains-mono-OFL.txt) |

## Icons and logo

| Files | Asset | Licence | What you must do | Full text |
|---|---|---|---|---|
| `apps/spot64-web/public/lucide-LICENSE.txt` | Lucide interface icons, drawn inside the web client's code | ISC, and MIT for the icons from Feather | Keep the copyright and licence notices | [Licence](../apps/spot64-web/public/lucide-LICENSE.txt) |
| `apps/spot64-web/public/favicon.svg`, `apps/spot64-web/public/logo.svg`, `apps/spot64-web/public/apple-touch-icon.png`, `apps/spot64-web/public/pwa-*.png`, `apps/spot64-desktop/src-tauri/icons/*.*`, `apps/spot64-desktop/src-tauri/icons/source/*` | The Spot64 logo and app icons | GPL-3.0-or-later | As for Spot64. The licence covers the drawing, not the use of the logo as a name for your own build | [LICENSE](../LICENSE) |
| `apps/spot64-web/public/first-paint.js` | The script that sets the colours before the first frame | GPL-3.0-or-later | Keep the licence with it | [LICENSE](../LICENSE) |
| `apps/spot64-web/public/licenses.html` | The licences page of the app | GPL-3.0-or-later | Keep the page with the files it describes | [LICENSE](../LICENSE) |

## Piece artwork

Classic Staunton (`cburnett`) on Walnut and maple is the default. The [in-app licences page](../apps/spot64-web/public/licenses.html#board-artwork) describes the board artwork and tournament standards.

`pieces/NOTICE.txt` names every author, source and change, and `pieces/UPSTREAM-COPYING.txt` is a copy of the Lichess licence list, which also names work that Spot64 doesn't include. Keep both with the pieces.

| Files | Asset | Licence | What you must do | Full text |
|---|---|---|---|---|
| `apps/spot64-web/public/pieces/satin-wood/*`, `apps/spot64-web/public/pieces/staunton-ivory/*`, `apps/spot64-web/public/pieces/porcelain-and-navy/*`, `apps/spot64-web/public/pieces/maple-and-mahogany/*`, `apps/spot64-web/public/pieces/deep-sea/*`, `apps/spot64-web/public/pieces/arcade-robots/*` | Original Spot64 sets | GPL-3.0-or-later | As for Spot64 | [LICENSE](../LICENSE) |
| `apps/spot64-web/public/pieces/cburnett/*`, `apps/spot64-web/public/pieces/wood/*`, `apps/spot64-web/public/pieces/figurines/*` | Classic Staunton by Colin M.L. Burnett, and Spot64's Wooden Staunton and notation figurines made from it | GPL-2.0-or-later | Keep the notices, say what you changed, and pass on the licence and the SVG files | [Licence](../apps/spot64-web/public/pieces/GPL-2.0.txt) |
| `apps/spot64-web/public/pieces/merida/*` | Merida by Armando Hernandez Marroquin | GPL-2.0-or-later | As for the row above | [Licence](../apps/spot64-web/public/pieces/GPL-2.0.txt) |
| `apps/spot64-web/public/pieces/mpchess/*` | mpchess by Maxime Chupin | GPL-3.0-or-later | As for Spot64 | [Licence](../apps/spot64-web/public/pieces/mpchess/LICENSE.txt) |
| `apps/spot64-web/public/pieces/firi/*` | Firi by James Faure | CC-BY-4.0 | Name the author, link the licence and say what you changed | [Licence](../apps/spot64-web/public/pieces/CC-BY-4.0.txt) |
| `apps/spot64-web/public/pieces/chessnut/*` | Chessnut by Alexis Luengas | Apache-2.0 | Pass on the licence, keep the notices and mark the files you changed | [Licence](../apps/spot64-web/public/pieces/chessnut/LICENSE.txt) |
| `apps/spot64-web/public/pieces/spatial/*` | Spatial by Maurizio Monge | MIT | Keep the copyright and licence notice | [Licence](../apps/spot64-web/public/pieces/spatial/LICENSE.txt) |
| `apps/spot64-web/public/pieces/sophia/*` | Sophia by the GNOME Chess authors, after Max Froumentin | W3C Software Notice and License | Keep the full notice, and say what you changed and when | [Licence](../apps/spot64-web/public/pieces/sophia/COPYING.html) |
| `apps/spot64-web/public/pieces/*.txt` | The licence texts and notices of the sets | As each text says | Keep them with the pieces | [Notice](../apps/spot64-web/public/pieces/NOTICE.txt) |

## Board and interface textures

| Files | Asset | Licence | What you must do | Full text |
|---|---|---|---|---|
| `apps/spot64-web/public/boards/*`, `apps/spot64-web/public/textures/board-*.webp` | Wood and stone boards and their previews, from Poly Haven and ambientCG photographs | CC0-1.0 | Nothing | [Notice](../apps/spot64-web/public/boards/NOTICE.txt) |
| `apps/spot64-web/public/textures/wood-walnut.svg` | Board frame texture by Sydney Lewis | GPL-3.0-or-later | As for Spot64 | [Notices](../THIRD_PARTY_NOTICES.md#interface-wood-textures) |

## Datasets and chess content

| Files | Asset | Licence | What you must do | Full text |
|---|---|---|---|---|
| `src/spot64/content/tablebases/*.rtbw`, `src/spot64/content/tablebases/*.rtbz` | Syzygy endgame tables for 3 and 4 pieces | No SPDX licence; the generator's author allows free redistribution | Nothing | [Notices](../THIRD_PARTY_NOTICES.md#syzygy-3--and-4-piece-tablebase-data) |
| `src/spot64/learning/foundations-path.json` | The Foundations path | CC0-1.0 | Nothing | [`licence` in the file](../src/spot64/learning/foundations-path.json) |
| `src/spot64/content/transfer_probes.json` | 240 positions for the blind transfer test, from the Lichess puzzle database | CC0-1.0 | Nothing | [Notices](../THIRD_PARTY_NOTICES.md#lichess-puzzle-database) |
| `src/spot64/explanations/motifs/positional_motifs.md`, `src/spot64/explanations/motifs/tactical_motifs.md` | Catalogue of 243 chess motifs by Sydney Lewis | GPL-3.0-or-later | As for Spot64 | [LICENSE](../LICENSE) |
| `src/spot64/content/tablebases/manifest.json`, `src/spot64/explanations/reviewed-fit.json`, `src/spot64/learning/concept-graph.json` | Table checksums, the explanation fit and the concept graph | GPL-3.0-or-later | As for Spot64 | [LICENSE](../LICENSE) |

Some content is part of the server's Python code and carries its licence in each item: the curated openings, endgames and tactics are CC0-1.0. In **Famous games**, the score is in the public domain and Spot64's study of it is GPL-3.0-or-later.

## Downloaded by the player

These are not in any Spot64 installer or image. The player's own computer downloads them from their publisher, so their terms matter to you only if you pass them on.

| Asset | Licence | What you must do | Full text |
|---|---|---|---|
| Gemma 4 E4B narrator model | Apache-2.0 | Pass on the licence, keep the notices and mark the files you changed | [Notices](../THIRD_PARTY_NOTICES.md#gemma-4-e4b-narrator-model-downloaded-by-the-user-not-bundled) |
| Syzygy endgame tables for 5 pieces | No SPDX licence; the generator's author allows free redistribution | Nothing | [Notices](../THIRD_PARTY_NOTICES.md#syzygy-five-piece-tablebase-data-downloaded-by-the-user-not-bundled) |
| Lichess puzzle database | CC0-1.0 | Nothing | [Notices](../THIRD_PARTY_NOTICES.md#lichess-puzzle-database) |

Community lesson packs carry the licence their author wrote in the file. [Maia weights](maia.md) and other engines that a player installs keep their own publishers' terms.

## Component lists

Every release publishes a list of what each desktop installer contains, `spot64-<version>-<platform>.cdx.json`. **In the component list** says which entries a row covers, by package address or name; `*` stands for anything, and a dash means that the asset isn't an entry of its own. Entries for fonts, artwork and endgame tables name their files, which the **Files** column covers. Parts listed inside an entry, such as the libraries in Python, belong to its row. The release stops when a list has an entry that no row covers.

The Linux list also holds the licence texts: each Ubuntu package's copyright file, the full texts that these files point to, and a link to the package's exact source.

## Adding an asset

1. Check that its licence lets Spot64 ship it and allows commercial use, and keep the licence text beside it.
2. Add its source, version, checksum and notice to [Third-party notices](../THIRD_PARTY_NOTICES.md), and to the app's licences page (`apps/spot64-web/public/licenses.html`) if the web client serves it.
3. Add a row here, or extend one. **Files** holds paths from the repository root in backticks, where `*` stands for any part of one name.
4. If it is a new kind of entry in the component lists, name it under **In the component list**.

`uv run pytest tests/unit/test_licence_manifest.py` names every bundled file without a row, and every row without a file.
