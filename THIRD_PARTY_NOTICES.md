# Third-Party Notices

This project uses the following third-party software:

## python-chess
- **License**: GPL-3.0-or-later
- **Usage**: Backend chess logic and PGN parsing.

## FSRS
- **Version**: `fsrs==6.3.3`, pinned in `pyproject.toml` and `uv.lock`.
- **License**: MIT.
- **Source**: https://pypi.org/project/fsrs/6.3.3/.
- **Usage**: Local lesson and puzzle review scheduling. Only the runtime dependency is installed; no optimizer or PyTorch extra. The installed distribution retains its upstream licence, reproduced here:

```text
MIT License

Copyright (c) 2022 Open Spaced Repetition

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Stockfish
- **License**: GPL-3.0-or-later
- **Usage**: Chess engine analysis and computer opponents. The Docker image builds unmodified Stockfish 18 from the official `sf_18` tag (commit `cb3d4ee9b47d0c5aae855b12379378ea1439675c`) for generic x86-64 or ARMv8.
- **Source**: https://github.com/official-stockfish/Stockfish/tree/sf_18. The Dockerfile verifies the source archive's SHA-256 (`22a195567e3493e7c9ca8bf8fa2339f4ffc876384849ac8a417ff4b919607e7b`) and the full SHA-256 of each embedded Stockfish NNUE network before building.
- **Redistribution**: The image includes the corresponding source archive, `Copying.txt` and both original networks in `/usr/share/doc/stockfish/`, alongside the executable at `/usr/local/bin/stockfish`. The source archive contains the upstream build scripts; reproduce the binary with `make -C src build ARCH=x86-64 COMP=gcc` or `ARCH=armv8` after placing the included networks in `src/`. These are Stockfish networks, not Maia weights.

## Stockfish 11 coaching sidecar

Spot64 distributes the classical Stockfish 11 engine under GPL-3.0-or-later. The
Linux image and desktop builds verify the official `sf_11` source archive against
SHA-256 `802261cc601b67bed00c0ef7d21e2125959630f0852a06db9fc9bd74f440b199`
and compile the unmodified source. [Upstream archive](https://codeload.github.com/official-stockfish/Stockfish/tar.gz/refs/tags/sf_11)

The image installs `/usr/local/bin/stockfish11` and ships `stockfish-sf_11.tar.gz`
and `Copying.txt` in `/usr/share/doc/stockfish11/`. Desktop releases place
`stockfish11` (`stockfish11.exe` on Windows), the same archive and its licence
(`stockfish11-Copying.txt`) in the `stockfish/` resource directory.

Pass `SOURCE_DATE_EPOCH=1579308277` to make on every platform to reproduce the
embedded date from the `sf_11` commit. On x86-64, build with
`make -C src build SOURCE_DATE_EPOCH=1579308277 ARCH=x86-64 COMP=gcc`. The Windows
build uses `COMP=mingw COMPCXX=g++ EXTRALDFLAGS=-Wl,--subsystem,windows`.
For Linux arm64 and Apple silicon, use `ARCH=general-64` with
`CXXFLAGS="-std=c++11 -O3 -DNDEBUG -DIS_64BIT -DNO_PREFETCH -fno-exceptions"`
and `LDFLAGS=-pthread`. Use `COMP=clang` on macOS.

## Caissa
- **Version**: Caissa 2.0, the official `2.0` tag (commit `bb725799e9b19ebdaa0d584f5433fc1c3019e349`), unmodified.
- **License**: MIT, code and network. Copyright (c) 2021 Michał Witanowski.
- **Usage**: Bundled analysis engine. Its network is embedded in the executable.
- **Source**: https://github.com/Witek902/Caissa/tree/2.0, archive https://codeload.github.com/Witek902/Caissa/tar.gz/refs/tags/2.0, SHA-256 `c3ac41d0b8c2a9c9cd5259c2a50b63bd01fb470ffc85afef7691fe67a5b5e4c7`.
- **Network**: `eval-ml-8-152B-spsa.pnn` from the Caissa-Nets release https://github.com/Witek902/Caissa-Nets/releases/tag/eval-ml-8-152B-spsa, SHA-256 `ee9f6bbb0ef6cd1f38a13cf095340968c2ad18d0fa1359d493043e61acc829fa`. Licence: MIT, https://github.com/Witek902/Caissa-Nets/blob/8098255ee7b6608d9698ce0c725b743c74ab2f9b/LICENSE (SHA-256 `ae652b1e02d00d2392d416b83ad71397e5ea91117ffd22aa6829ff22b71a71a4`; same text and copyright as below).
- **Included code**: Fathom Syzygy tablebase probing (`src/backend/syzygy`, MIT; Copyright (c) 2013-2018 Ronald de Man, (c) 2015 basil00, (c) 2016-2020 Jon Dart; licence in `src/backend/syzygy/LICENSE`). `src/backend/incbin.h` is Dale Weiler's incbin, released upstream under the Unlicense (public domain); the copy carries no notice of its own.
- **Build**: the Dockerfile and `scripts/build-server.py` verify all three SHA-256 values, place the network at `data/neuralNets/eval-ml-8-152B-spsa.pnn` and run `make -C src sse4 CC=g++ VERSION=2.0 EVALFILE=../data/neuralNets/eval-ml-8-152B-spsa.pnn` (x86-64: Linux, and MinGW on Windows). On ARMv8 the target is `neon`. On macOS the compiler is `CC=clang++`, and `FLAGS` is the makefile's own without the GCC-only `-flto-partition=one` and `-fno-exceptions`, which clang rejects (Caissa's CMake build for clang uses neither). The desktop builds also set `LIBS` to `-lpthread -g0` (on Windows `-pthread -Wl,--subsystem,windows -g0`), so the program holds no debug information. The source is unmodified on every platform.
- **Redistribution**: the Docker image has the executable at `/usr/local/bin/caissa` and the source archive, the network, `LICENSE`, `Fathom-LICENSE` and `Caissa-Nets-LICENSE` in `/usr/share/doc/caissa/`. The desktop apps carry the same files in the `caissa/` resource folder.

```text
MIT License

Copyright (c) 2021 Michał Witanowski

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Arasan
- **Version**: Arasan 26.1, the official `v26.1` tag (commit `0c0bebd04b5e5b99560cfd0998fd1cc48a97f8a9`), unmodified except two preprocessor guards in the Windows build (below).
- **License**: the Arasan licence, an MIT licence covering the `src`, `book`, `doc`, `prj`, `tests` and `network` directories. Copyright 1994-2026 by Jon Dart.
- **Usage**: Bundled bot-ladder engine, through `UCI_LimitStrength`/`UCI_Elo`. No opening book is bundled.
- **Source**: https://github.com/jdart1/arasan-chess/tree/v26.1, archive https://codeload.github.com/jdart1/arasan-chess/tar.gz/refs/tags/v26.1, SHA-256 `7fd33137fc70a5ef27ef9022e941a2139da8a28b2a115657129be4acf9bbd7e1`.
- **Network**: `network/arasanv8-20261005.nnue` from that archive, SHA-256 `1f98bc6c1ac615646d66d409e138225c56765ad0c1065f1ce20a22a56c631927`, loaded at runtime from the executable's directory.
- **Included code**: the `src/syzygy` submodule, Fathom (https://github.com/jdart1/Fathom, commit `c9c6fef0dddc05d2e242c183acf5833149ab676d`, MIT; Copyright (c) 2013-2018 Ronald de Man, (c) 2015 basil00, (c) 2016-2025 Jon Dart). The tag archive has no submodules, so the build downloads https://codeload.github.com/jdart1/Fathom/tar.gz/c9c6fef0dddc05d2e242c183acf5833149ab676d (SHA-256 `ba4553045d796f0521a8554ef21bad44b20fd4a7657eb08ff85d17c9f27ff8ac`, shipped as `fathom-c9c6fef0.tar.gz`) and extracts it into `src/syzygy`.
- **Build**: the Dockerfile runs `make -C src -j2 CC=g++ BUILD_TYPE=modern LDFLAGS="-Ofast -fno-rtti -fno-enforce-eh-specs -DNDEBUG"` (`BUILD_TYPE=neon` on ARMv8); that `LDFLAGS` is the Makefile's own without `-fuse-ld=gold`. `scripts/build-server.py` compiles the Makefile's `ARASANX_SOURCES` with the same flags in one compiler call: g++ (MinGW g++ on Windows, linked statically) at the `modern` SSE4.1/POPCNT level, clang++ with the NEON flags on macOS. Arasan 26.1 supports Windows only with MSVC, so for MinGW the script changes two guards in the extracted source and nothing else: in `src/globals.cpp`, `#elif !defined(_MSC_VER)` before the POSIX headers becomes `#elif !defined(_WIN32)` (the `getrlimit` code that needs `<sys/resource.h>` is already `#ifndef _WIN32`); in `src/types.h`, the `_aligned_malloc`/`_aligned_free` branch is taken for `__MINGW32__` as well as `_MSC_VER`. The shipped `arasan-v26.1.tar.gz` is the unmodified upstream archive; the two edits are `ARASAN_MINGW_EDITS` in `scripts/build-server.py`.
- **Redistribution**: the Docker image has the executable and network in `/usr/local/lib/arasan/` and both source archives, `LICENSE` and `Fathom-LICENSE` in `/usr/share/doc/arasan/`. The desktop apps carry the same files in the `arasan/` resource folder.

```text
Copyright 1994-2026 by Jon Dart

 Permission is hereby granted, free of charge, to any person obtaining
 a copy of this software and associated documentation files (the
 "Software"), to deal in the Software without restriction, including
 without limitation the rights to use, copy, modify, merge, publish,
 distribute, sublicense, and/or sell copies of the Software, and to
 permit persons to whom the Software is furnished to do so, subject to
 the following conditions:

 The above copyright notice and this permission notice shall be
 included in all copies or substantial portions of the Software.

 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
 EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
 MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
 NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS
 BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
 ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
 CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 SOFTWARE.
```

## Fathom (Syzygy tablebase probing, in Caissa and Arasan)

```text
The MIT License (MIT)

Copyright (c) 2013-2018 Ronald de Man
Copyright (c) 2015 basil00
Copyright (c) 2016-2025 by Jon Dart

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Caissa's copy (`src/backend/syzygy/LICENSE`) has the same text with "Copyright (c) 2016-2020 by Jon Dart". Each copy ships next to its engine as `Fathom-LICENSE`.

## Stockfish Evaluation Guide
- **Author**: hxim (with one commit by Martin Bennedik), https://github.com/hxim/Stockfish-Evaluation-Guide.
- **License**: GPL-3.0 (`Copying.txt` in the guide repository).
- **Version ported**: commit `63ff375bb5a8b7b2e4f965c3a3de7698fef7616c` (2024-12-07).
- **Usage**: `src/spot64/explanations/factors/` is a Python port of the guide's 125 evaluation functions (the Stockfish 12-era classical evaluation, in 13 groups). The port keeps the guide's function names, groups, tables and arithmetic. The parity harness `tests/helpers/factors/seg_harness.cjs` runs the guide's original JavaScript under Node to produce the committed reference values; the guide itself is not redistributed.

## Chessground
- **License**: GPL-3.0-or-later
- **Usage**: Frontend chessboard component.

## Inter
- **License**: SIL Open Font License 1.1 (OFL-1.1).
- **Copyright**: The Inter Project Authors; see the unmodified upstream notice in `apps/spot64-web/public/fonts/inter-OFL.txt`.
- **Source**: https://github.com/rsms/inter (version 4.001).
- **Bundled file**: `apps/spot64-web/public/fonts/inter-latin-wght-normal.woff2`, the unmodified Google Fonts v20 Latin variable subset, upright weights 100–900. Downloaded from `https://fonts.gstatic.com/s/inter/v20/UcC73FwrK3iLTeHuS_nVMrMxCp50SjIa1ZL7.woff2`, SHA-256 `3100e775e8616cd2611beecfa23a4263d7037586789b43f035236a2e6fbd4c62`.
- **Original license source**: https://github.com/google/fonts/blob/main/ofl/inter/OFL.txt.
- **Usage**: Bundled interface text, served locally and precached for offline use.

## Playfair Display
- **License**: SIL Open Font License 1.1 (OFL-1.1), Reserved Font Name "Playfair Display".
- **Copyright**: The Playfair Display Project Authors; see the unmodified upstream notice in `apps/spot64-web/public/fonts/playfair-display-OFL.txt`.
- **Source**: https://github.com/clauseggers/Playfair-Display (version 1.203).
- **Bundled file**: `apps/spot64-web/public/fonts/playfair-display-latin-wght-normal.woff2`, the unmodified Google Fonts v40 Latin variable subset, upright weights 400–900. Downloaded from `https://fonts.gstatic.com/s/playfairdisplay/v40/nuFiD-vYSZviVYUb_rj3ij__anPXDTzYgA.woff2`, SHA-256 `e0c764a8e9e1cce92163c55bac4b2ad6cd4cf8c696ce2289ab5c41565e65b7e2`.
- **Original license source**: https://github.com/google/fonts/blob/main/ofl/playfairdisplay/OFL.txt.
- **Usage**: Bundled headings, served locally and precached for offline use.

## Host Grotesk
- **License**: SIL Open Font License 1.1 (OFL-1.1).
- **Copyright**: The Host Grotesk Project Authors; see the unmodified upstream notice in `apps/spot64-web/public/fonts/host-grotesk-OFL.txt`.
- **Source**: https://github.com/Element-Type/HostGrotesk (release 1.002); Google Fonts distribution https://fonts.google.com/specimen/Host+Grotesk.
- **Bundled files**: `apps/spot64-web/public/fonts/host-grotesk-latin.woff2` and `host-grotesk-latin-ext.woff2`, unmodified Google Fonts v5 variable WOFF2 subsets, upright weights 300–800. Downloaded from `https://fonts.gstatic.com/s/hostgrotesk/v5/co3BmWBnlCJ3U42vbbfdwMjZpFjm.woff2` and `https://fonts.gstatic.com/s/hostgrotesk/v5/co3BmWBnlCJ3U42vbbfdwMjZqljm0U0.woff2`.
- **Original license source**: https://github.com/google/fonts/blob/fa826bb2a3e26df8c1bee99351fc0d039aeed7d2/ofl/hostgrotesk/OFL.txt.
- **Usage**: Bundled interface typography, served locally and precached for offline use. No runtime requests to Google Fonts. The wordmark in `assets/banner.svg` and the tagline in `assets/social-preview.png` are Host Grotesk glyphs converted to outlines.

## JetBrains Mono
- **License**: SIL Open Font License 1.1 (OFL-1.1).
- **Copyright**: The JetBrains Mono Project Authors; see the unmodified upstream notice in `apps/spot64-web/public/fonts/jetbrains-mono-OFL.txt`.
- **Source**: https://github.com/JetBrains/JetBrainsMono/tree/19371302b95d218af43299bce79ddbddd0bc364d.
- **Bundled file**: `apps/spot64-web/public/fonts/jetbrains-mono.woff2`, the unmodified upstream `fonts/webfonts/JetBrainsMono[wght].woff2`, upright variable weights 100–800.
- **Original license source**: https://github.com/JetBrains/JetBrainsMono/blob/19371302b95d218af43299bce79ddbddd0bc364d/OFL.txt.
- **Usage**: Bundled notation, evaluations, ratings and clocks; served locally and precached for offline use.

## Lucide interface icons
- **License**: ISC; Feather-derived icons additionally retain the MIT notice.
- **Copyright**: (c) 2022 Lucide Contributors. The bundled upstream licence also retains its current (c) 2026 Lucide Icons and Contributors notice and the Feather (c) 2013-present Cole Bemis notice.
- **Source**: https://lucide.dev/license and https://github.com/lucide-icons/lucide.
- **Usage**: Inline interface paths in the web client's navigation; no package or runtime network dependency.
- **Full original notices**: `apps/spot64-web/public/lucide-LICENSE.txt`, served locally and linked from `licenses.html`.

```text
ISC License

Copyright (c) 2022 Lucide Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

## Chess piece artwork
- **Usage**: Board piece graphics in the web client, selected under **Settings → Board → Piece set**. Original Spot64 artwork uses GPL-3.0-or-later. Third-party artwork retains its original licences.
- **Full attribution and licence texts**: `apps/spot64-web/public/pieces/NOTICE.txt`, served locally and linked from `licenses.html`.
- **Changes (2026-12-01)**: Spot64 translated the viewBox origins of board piece SVGs where needed to centre them in their squares without rescaling or changing the drawing. Each changed file carries a dated notice and retains its set's original licence.
- **Changes (2026-12-25)**: Spot64 added a light silhouette rim to the six black Classic Staunton (`cburnett`) SVGs.

### Wooden Staunton and the notation figurines
- The README banner (`assets/banner.svg` and the derived `assets/social-preview.png`) and the five board diagrams in `benchmarks/narrator/voice/results/vlm/` (`P1-greedy-knight.svg`, `P2-boxed-king.svg`, `P3-back-rank.svg`, `P4-fork.svg` and `P5-shut-bishop.svg`) also embed Burnett’s piece drawings under GPL-2.0-or-later. The banner adds a light rim to the black silhouettes and crops the bundled CC0 walnut and maple board texture.
- **Author of the original**: Colin M.L. Burnett (https://en.wikipedia.org/wiki/User:Cburnett).
- **License**: GPL-2.0-or-later. Full text: `apps/spot64-web/public/pieces/GPL-2.0.txt`.
- **Source**: the bundled cburnett set, https://github.com/lichess-org/lila/tree/47948db658a1678d14e97d41c1bcf82958e70ded/public/piece/cburnett.
- **Bundled files, modified by Spot64 on 2026-11-29**: `apps/spot64-web/public/pieces/wood/{w,b}{K,Q,R,B,N,P}.svg` (wood gradients, grain lines, thinner outlines, a light rim and a soft shadow) and `apps/spot64-web/public/pieces/figurines/{K,Q,R,B,N,P}.svg` (outlines only, with heavier lines, for figurine notation). Each file states its source, change and date in an XML comment.

### mpchess
- **Author**: Maxime Chupin.
- **License**: GPL-3.0-or-later. Full text: `apps/spot64-web/public/pieces/mpchess/LICENSE.txt`.
- **Source**: https://github.com/lichess-org/lila/tree/47948db658a1678d14e97d41c1bcf82958e70ded/public/piece/mpchess (licence listed in lila `COPYING.md`); upstream https://github.com/chupinmaxime/mpchess-pieces at `720f6e050b4ee9b6e68f1ef5d89330a44850d54e`.
- **Bundled files**: `apps/spot64-web/public/pieces/mpchess/{w,b}{K,Q,R,B,N,P}.svg`.

### Sophia (GNOME Chess "simple" pieces)
- **Authors**: the GNOME Chess authors, based on original work by Max Froumentin (`ChessSophia.svg`, W3C).
- **License**: W3C Software Notice and License (GPL-compatible). Copyright (c) 1994-2002 World Wide Web Consortium, (Massachusetts Institute of Technology, Institut National de Recherche en Informatique et en Automatique, Keio University). All Rights Reserved. http://www.w3.org/Consortium/Legal/. Full notice: `apps/spot64-web/public/pieces/sophia/COPYING.html`.
- **Source**: https://gitlab.gnome.org/GNOME/gnome-chess/-/tree/de63bdec5cf9f0770890086262e6a127d5c4a619/data/pieces/simple.
- **Bundled files**: `apps/spot64-web/public/pieces/sophia/{w,b}{K,Q,R,B,N,P}.svg`. Files renamed on 2026-11-25 from `whiteKing.svg` … `blackPawn.svg`.

## Interface wood textures
- **Author**: Sydney Lewis, who drew them for karchess.in.
- **License**: contributed to Spot64 under GPL-3.0-or-later.
- **Files**: the board frame texture `apps/spot64-web/public/textures/wood-walnut.svg`.

## Material board textures
- **License**: CC0-1.0 (public domain dedication), https://creativecommons.org/publicdomain/zero/1.0/. Compatible with GPL-3.0-or-later.
- **Usage**: Wood and stone boards under **Settings → Board → Board palette**. Only albedo (colour) maps are used; no roughness, normal, specular or gloss maps, so the boards stay matte.
- **Build**: `uv run scripts/build-board-textures.py` downloads each source listed in `scripts/board-textures.toml`, verifies its SHA-256, and writes `apps/spot64-web/public/boards/{id}.avif` and `{id}.webp`. Each square is a separate crop, rotated and scaled to the board's colours; the source pixels are otherwise unmodified.
- **Derived pictures**: `apps/spot64-web/public/textures/board-{ebony-boxwood,granite,mahogany-maple,marble,rosewood-boxwood,walnut-maple}.webp` are small crops of the boards, used as previews in Settings. They are CC0-1.0 too.
- **Bundled notice**: `apps/spot64-web/public/boards/NOTICE.txt`, linked from `licenses.html`.
- **Sources**:
  - Granite 002 A (ambientCG (Lennart Demes)), CC0-1.0: https://ambientcg.com/view?id=Granite002A (file https://ambientcg.com/get?file=Granite002A_2K-JPG.zip, colour map SHA-256 `20830cc40b04ef173e5ff176204711aa31d20f9503d9c04bed8758e9a1c90018`). Used in: Grey and blue granite.
  - Granite 005 A (ambientCG (Lennart Demes)), CC0-1.0: https://ambientcg.com/view?id=Granite005A (file https://ambientcg.com/get?file=Granite005A_2K-JPG.zip, colour map SHA-256 `39a19c22c82177ba7883d27ed4c810b089f679c36d88820c5aa65943f260f55c`). Used in: Grey and blue granite.
  - Marble 005 (ambientCG (Lennart Demes)), CC0-1.0: https://ambientcg.com/view?id=Marble005 (file https://ambientcg.com/get?file=Marble005_4K-JPG.zip, colour map SHA-256 `a14b9d20bcaa8beb7c4a40558338004626a062ac311dbb14c910899eb17bf826`). Used in: White and black marble.
  - Marble 006 (ambientCG (Lennart Demes)), CC0-1.0: https://ambientcg.com/view?id=Marble006 (file https://ambientcg.com/get?file=Marble006_4K-JPG.zip, colour map SHA-256 `ec05915901eb74f0cdffc8ba34154edede63bd7238363cfb965e7dcbd52891fe`). Used in: White and black marble.
  - Angli Veneer (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/angli_veneer (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/angli_veneer/angli_veneer_diff_4k.jpg, colour map SHA-256 `94d8285a6d3230a6a90d30de7d5262dfbf01a163a2064b9fc734c37cd55159ea`). Used in: Rosewood and boxwood, Ebony and boxwood.
  - Flamed Black Veneer (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/flamed_black_veneer (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/flamed_black_veneer/flamed_black_veneer_diff_4k.jpg, colour map SHA-256 `0fb467edb7d51b1dfb290d2b3d72608026c35c9a2fcac15246b7c039cf641e29`). Used in: Ebony and boxwood.
  - Rosewood Veneer1 (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/rosewood_veneer1 (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/rosewood_veneer1/rosewood_veneer1_diff_4k.jpg, colour map SHA-256 `84518fafb00a903e80887f5df2df28c1386110ac692ff7f549b9470735d4da4b`). Used in: Rosewood and boxwood.
  - Sapele Veneer (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/sapele_veneer (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/sapele_veneer/sapele_veneer_diff_4k.jpg, colour map SHA-256 `99869bfe49452608917cc649b4fe1962c2b70c682126e92a36b84cb0370738e3`). Used in: Mahogany and maple.
  - Walnut Veneer (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/walnut_veneer (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/walnut_veneer/walnut_veneer_diff_4k.jpg, colour map SHA-256 `10e83615504c2d2a8f5a8665ab0d36f550b0ab2a60c6188dc9a317a65e7362ec`). Used in: Walnut and maple.
  - White Maple Veneer (Jenelle van Heerden), CC0-1.0: https://polyhaven.com/a/white_maple_veneer (file https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/white_maple_veneer/white_maple_veneer_diff_4k.jpg, colour map SHA-256 `f5c5788ed517c5801999c62d4e5397765eaec04360155793694292dd1aa9af7c`). Used in: Walnut and maple, Mahogany and maple.

## Syzygy 3- and 4-piece tablebase data
- **Redistribution terms**: Ronald de Man's [generator README, Terms of use](https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398/README.md#terms-of-use) states: “All tablebase files generated using this generator may be freely redistributed.” The author also states that those files are free of copyright under US and EU law. The data has no declared SPDX licence identifier; the generator code's GPL is a separate licence.
- **Source**: the [Lichess standard tablebase mirror](https://tablebase.lichess.ovh/tables/standard/), directories `3-4-5-wdl/` and `3-4-5-dtz/`. `KQvK` and `KPvK` were first downloaded from `http://tablebase.sesse.net/syzygy/3-4-5/` on 2026-07-14 and are byte-for-byte the same files; the other 66 were downloaded on 2026-12-17.
- **Usage**: exact results of positions with up to four pieces (`src/spot64/providers/engine/tablebase.py`), including the offline check of the curated endgame catalog.
- **Files**: all 70 results (`.rtbw`) and distance (`.rtbz`) files for the 35 materials with three or four pieces, in `src/spot64/content/tablebases/`. Each file's size, SHA-256 and embedded checksum are pinned in that directory's `manifest.json` (entries with `"set": "bundled"`).
- **Verification**: every file's SHA-256 matches the mirror's [published list](https://tablebase.lichess.ovh/tables/standard/sha256), and its embedded checksum (the file's last 16 bytes) matches the generator author's pinned [WDL](https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398/checksums/wdl345.txt) and [DTZ](https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398/checksums/dtz345.txt) checksum lists. Spot64 checks all three values again before opening any table. The separate 2013 MD5 list differs and is not evidence for the shipped bytes.

## Syzygy five-piece tablebase data (downloaded by the user, not bundled)
- **Redistribution terms**: the same [generator terms](https://github.com/syzygy1/tb/blob/0bb8aeee525f364bb750f96df312a1a7c9b54398/README.md#terms-of-use) as the bundled tables above; the data may be freely redistributed and has no declared SPDX licence identifier.
- **Source**: the [Lichess standard tablebase mirror](https://tablebase.lichess.ovh/tables/standard/), directories `3-4-5-wdl/` and `3-4-5-dtz/`.
- **Usage**: exact results of positions with five pieces. The player downloads the data in **Settings → Downloads → Endgame tables** or installs it by hand. No Spot64 image, installer or repository contains these 220 results and distance files.
- **Verification**: SHA-256 values come from the mirror's [published list](https://tablebase.lichess.ovh/tables/standard/sha256), and embedded checksums come from the generator author's pinned WDL and DTZ lists linked above. The `"set": "download"` entries in `src/spot64/content/tablebases/manifest.json` pin the names, sizes and both checksums. Spot64 checks all three values before keeping a download.

## Gemma 4 E4B narrator model (downloaded by the user, not bundled)
- **License**: Apache-2.0, as recorded in the file's GGUF metadata (`general.license`), which links Google's [Gemma 4 licence](https://ai.google.dev/gemma/docs/gemma_4_license).
- **Source**: `gemma-4-E4B-it-Q3_K_M.gguf` from https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF at revision `bfc15c382204943c3a8fff0c750b94ae2364d7a3`, SHA-256 `0980898d0e7d9c75cea05141bf4010393312101ef6cf5b31f8197e0de18655f4`. A Q3_K_M quantisation by Unsloth of [google/gemma-4-E4B-it](https://huggingface.co/google/gemma-4-E4B-it).
- **Usage**: the default local narrator model. The player downloads it with `spot64-cli narrator install` or by hand ([user guide](docs/user-guide.md#the-recommended-narrator-model)) and registers it with their own Ollama. No Spot64 image, app or repository contains the weights.

## Other software in the local Docker image

- **Spot64**: GPL-3.0-or-later; license and these notices are in `/usr/share/doc/spot64/`.
- **Python**: PSF license and included third-party notices, available under `/usr/local/lib/python3.12/`. The runtime uses the official Python 3.12 Debian Bookworm slim image.
- **Debian runtime packages**: Individual licenses and copyright notices are under `/usr/share/doc/<package>/copyright`; the C++ runtime of Stockfish, Caissa and Arasan is supplied by Debian's `libstdc++6` and `libgomp1` packages (GCC runtime exception).
- **Python dependencies**: Installed from `uv.lock`, including python-chess (above), FastAPI, Starlette, Pydantic, SQLModel, SQLAlchemy, Alembic, HTTPX, Uvicorn and zstandard; their licenses and notices are retained in `/app/.venv/lib/python3.12/site-packages/*dist-info/`. The bundled Zstandard library's BSD license is reproduced below.
- **Built web client**: Chessground (above), React/React DOM (MIT), chess.js (BSD-2-Clause), idb-keyval (Apache-2.0) and Workbox service-worker libraries (MIT). The Vite build emits bundled dependency licenses in `/app/web/THIRD_PARTY_LICENSES.md`; service-worker bundles also retain Workbox license comments. The exact dependency versions are recorded in `pnpm-lock.yaml`.
- Node, pnpm, uv and the engine compilers are build tools only, not installed into the runtime image. No Maia model weights are bundled.

## Other software in the macOS Apple silicon app

- **Stockfish 18**: the same unmodified `sf_18` source and SHA-256-verified networks as the container, built with `make -C src -j2 build ARCH=apple-silicon COMP=clang`. The executable, both original NNUE networks, corresponding `stockfish-sf_18.tar.gz` and upstream `Copying.txt` accompany it under `Contents/Resources/stockfish/`. To rebuild, extract the archive, copy both networks into `src/`, and run that make command with Xcode Command Line Tools.
- **Caissa 2.0 and Arasan 26.1**: the same SHA-256-verified sources, networks and licences as the container (see [Caissa](#caissa) and [Arasan](#arasan)), built with Xcode's clang++ (`make -C src neon CC=clang++ ...` for Caissa; the Arasan Makefile's sources and NEON flags for Arasan). They accompany the app under `Contents/Resources/caissa/` and `Contents/Resources/arasan/`; the Windows and Linux apps carry the same `caissa/` and `arasan/` resource folders.
- **Spot64**: GPL-3.0-or-later; `LICENSE` and these notices accompany the app under `Contents/Resources/notices/`.
- **Python**: the PSF licence and statically linked component notices are under `Contents/Resources/spot64-server/_internal/notices/python/`. The build reads the managed interpreter's `BUILD` marker, fetches that exact version's python-build-standalone full archive, verifies its published SHA-256, and copies its `python/licenses/` files. No Tk runtime is included.
- **Python dependencies**: versions come from `uv.lock`; installed distribution metadata and upstream licences accompany the frozen server. The Zstandard BSD notice below also applies.
- **Built web client**: the same dependencies as the container; generated licences accompany the app as `Contents/Resources/notices/WEB_THIRD_PARTY_LICENSES.md`, including bundled font notices.
- **PyInstaller**: GPL-2.0-or-later with its bootloader distribution exception; its metadata/licence accompanies the frozen server. uv, pnpm, Node, Xcode and make are build tools only. No Maia weights are included.

## System libraries in the Linux installers

- **Which ones**: the component list on each release page, `spot64-<version>-linux-x86_64.cdx.json`, names every Ubuntu 22.04 package with its exact version and licences. In Preview v0.3.18 there are 114. A package marked `spot64:installer` `AppImage` is only in the AppImage. The other two, `libgcc-s1` and `libstdc++6`, are also in the Debian package, beside the frozen server. The Debian package uses the computer's own copy of everything else.
- **AppImage**: GTK, WebKitGTK, GStreamer, GLib, Cairo, Pango and the libraries they need. About half are under the LGPL (2.0, 2.1 or 3.0, or later), most others under MIT, BSD, Apache-2.0 or similar licences, and a few are GPL or offer it as a choice. The tools that build the AppImage change only where a library looks for other files: each one searches beside itself, and WebKitGTK looks inside the AppImage and not in `/usr`.
- **GCC runtime**: `libgcc-s1` and `libstdc++6` are GPL-3.0-or-later with the GCC Runtime Library Exception 3.1, https://www.gnu.org/licenses/gcc-exception-3.1.html.
- **Licence texts**: in the component list of every release after v0.3.18, with the copyright file of each package and the full text of the common licences that these files point to. Most packages also have theirs in the AppImage, at `usr/share/doc/<package>/copyright`; `Spot64_<version>_amd64.AppImage --appimage-extract` unpacks it. In v0.3.18, 16 packages lack that file, such as `glib-networking` and `libstdc++6`.
- **Source**: the component list links each package. `https://launchpad.net/ubuntu/jammy/amd64/<package>/<version>` leads to the exact Ubuntu source package: the original source, Ubuntu's changes and the copyright file. For example, https://launchpad.net/ubuntu/jammy/amd64/libgtk-3-0/3.24.33-1ubuntu2.2.
- **Replacing a library**: each one is a separate file. Unpack the AppImage, replace the file under `usr/lib/` and start `AppRun`.

## Microsoft runtimes in the Windows installer

- **Which ones**: `ucrtbase.dll` and the `api-ms-win-*.dll` files (Universal C Runtime), and `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll` and `MSVCP140.dll` (Visual C++ runtime), in `spot64-server/_internal/`. The component list on each release page, `spot64-<version>-windows-x86_64.cdx.json`, gives their versions. The bundled Python and its packages need them.
- **Licence**: Microsoft's terms for distributable code. The Universal C Runtime is on the [list for the Windows SDK](https://learn.microsoft.com/en-us/legal/windows-sdk/redist) and follows the [Windows SDK licence terms](https://learn.microsoft.com/en-us/legal/windows-sdk/license). The Visual C++ runtime is on the [list for Visual Studio 2022](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution) and follows the [Visual Studio licence terms](https://visualstudio.microsoft.com/license-terms/vs2022-ga-community/).
- **What the terms ask**: pass the files on unchanged, only as part of a program that adds something of its own, and only for Windows. Keep Microsoft's copyright and trademark notices. Distributors and players have to accept terms that protect the files at least as much as Microsoft's own.

## Lichess real-game diagnosis reference
- **License**: CC0 (public-domain dedication).
- **Source**: https://database.lichess.org/standard/lichess_db_standard_rated_2013-01.pgn.zst
- **Published checksum**: `aa40b3671fa3cf1072eb182892cd90b0e1e003a4a5943492f64b77e7f3fd1635`, from https://database.lichess.org/standard/sha256sums.txt; the downloaded archive was verified against it.
- **Usage**: `tests/fixtures/real_games/real_games.pgn`: first 40 error-free games in source order with both player ratings 600–1600 inclusive and at least 20 plies. No selection by detection or reference label. `benchmarks/narrator/positions.json` and `positions-caissa.json` hold positions from games of the same archive, and the records in `benchmarks/narrator/results/` cite those games. `benchmarks/narrator/lesson_games/` holds 12 more games of the archive, chosen because Spot64 finds a knight-fork lesson in them, with their recorded analysis. `tests/fixtures/coach/` holds positions from the first 120 games. `benchmarks/coach_faults/tuning.json` holds one position from each of 88 games.
- **Recorded analysis**: `tests/fixtures/real_games/recorded.json` contains engine identity, fixed node limits, legal principal variations and the selected-PGN checksum. The additional Spot64 reference amateur game is not included in real-game precision/support.

## Lichess rated games of February 2013
- **License**: CC0 (public-domain dedication).
- **Source**: https://database.lichess.org/standard/lichess_db_standard_rated_2013-02.pgn.zst
- **Published checksum**: `c136acdf343293c45252906fee91e3b561fb26a936979f52dbe04bb649a2fd86`, from https://database.lichess.org/standard/sha256sums.txt; the downloaded file was verified against it.
- **Usage**: `benchmarks/coach_faults/` holds one position from each of 338 games and `tests/fixtures/coach/checked_lessons.json` one from each of 3 more, with the address of the game and engine lines, but no player names.

## Lichess puzzle database
- **License**: CC0-1.0 (public-domain dedication).
- **Source**: https://database.lichess.org/#puzzles and https://database.lichess.org/lichess_db_puzzle.csv.zst.
- **Usage**: Optional operator-imported puzzle catalog; it is not bundled or downloaded at startup. Spot64 ships 240 positions made from it, `src/spot64/content/transfer_probes.json`, with their puzzle ids and ratings; `benchmarks/transfer_probes/build.py` chose them from the file of 2026-12-01 (SHA-256 `5ca83388981ff2f480ebc2e18f532bef820ec89312ec0583cd5c19a9d52ef12a`). The explicit download saves the entire compressed database (roughly 310 MB, growing over time) before streaming local import. The list in `src/spot64/explanations/motifs/tactical_motifs.md` started from 44 of this database's theme names; the questions and the rules are Sydney Lewis's own.
- **Provenance**: Each imported item and import summary records the compressed file's operator-computed SHA256 and byte size, local path and download URL/HTTP ETag/Last-Modified when available. Local imports explicitly record unavailable HTTP fields as null. This checksum records reproducibility, not independently authenticated upstream integrity or engine certification.

## Lichess tournament games
- **License**: CC0 (Lichess game data).
- **Source**: https://lichess.org/api/tournament/LI5xV8sv/games and https://lichess.org/api/tournament/URrnVI6A/games, as exported on 2026-11-27.
- **Usage**: `benchmarks/factor_calibration/games.json` holds 20 games with the Lichess server evaluations and no user names. `benchmarks/factor_calibration/positions.json` holds positions from these games.

## python-zstandard and Zstandard
- **Version**: Python package `zstandard==0.25.0`, pinned in `pyproject.toml` and `uv.lock`.
- **License**: python-zstandard is BSD-3-Clause; the bundled Zstandard library is dual-licensed BSD-3-Clause OR GPL-2.0-only.
- **Source**: https://github.com/indygreg/python-zstandard and https://github.com/facebook/zstd.
- **Usage**: Streaming decompression of explicitly imported puzzle CSV.zst files. The Python wrapper's BSD licence accompanies its installed distribution; the bundled Zstandard library is redistributed under the following BSD licence, reproduced from https://github.com/facebook/zstd/blob/v1.5.7/LICENSE:

```text
BSD License

For Zstandard software

Copyright (c) Meta Platforms, Inc. and affiliates. All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

 * Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

 * Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

 * Neither the name Facebook, nor Meta, nor the names of its contributors may
   be used to endorse or promote products derived from this software without
   specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
