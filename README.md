<h1 align="center"><img alt="Spot64" src="assets/banner.svg" width="1280"></h1>

<p align="center">
  <a href="https://github.com/spot64-chess/spot64/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/spot64-chess/spot64?color=a1ffcb&label=release"></a>
  <a href="https://github.com/spot64-chess/spot64/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/spot64-chess/spot64/ci.yml?branch=main&label=CI"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-a1ffcb"></a>
</p>

**A free, open-source chess coach that runs on your own computer.** Play, import your online games, review the moments that mattered, and practise engine-checked lessons and puzzles.

**[Download the desktop app](https://github.com/spot64-chess/spot64/releases/latest)** for macOS (Apple silicon), Windows or Linux. Read [Get started](https://spot64.com/docs/getting-started) first: the installers are not operating-system signed, and it shows how to check yours.

**Spot64 names a kind of mistake only after measuring how often it is right about it in real games.** Across 200 games, with the engine new installs use, it was right about a hanging piece 86% of the time (251 findings) and about a missed check 95% of the time (118). It was right about pins 6% of the time (131), and Spot64 doesn't show them. "Right" means that a deep engine search agrees, not that a coach does. [See every figure and how it was measured](docs/evaluation/engine-gate.md#results).

## See Spot64 in action

![Today shows the next recommended training step and the latest analysed game.](assets/screenshot-today.png)

### Import and analyse a game

![Import a PGN, choose your side and see the learning opportunities Spot64 found.](assets/demo-import.gif)

### Review a key moment and retry it

![Replay a turning point, inspect its key moment and retry the position.](assets/demo-turning-point.gif)

### Explore an engine line

![Load the position before a mistake, explain its engine lines and highlight the moves cited by a claim.](assets/demo-analysis-board.gif)

## Learn more

- [Documentation](https://spot64.com/docs/): what Spot64 does and does not claim, installation, the user guide, engines and design.
- [Spot64 website](https://spot64.com/).
- [Contributing](CONTRIBUTING.md), [Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md), [Using the Spot64 name and logo](https://github.com/spot64-chess/.github/blob/main/TRADEMARKS.md), [Security Policy](SECURITY.md) and [Change Log](CHANGELOG.md).

Spot64 is licensed under the [GNU General Public License v3.0](LICENSE). It builds on [Stockfish](https://stockfishchess.org/), [python-chess](https://github.com/niklasf/python-chess) and [Chessground](https://github.com/lichess-org/chessground), and imports the [Lichess puzzle database](https://database.lichess.org/#puzzles) (CC0); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The [licence manifest](docs/licence-manifest.md) says which licence covers each kind of file and what to do when you pass it on.
