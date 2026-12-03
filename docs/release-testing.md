# Testing a release candidate

This is the **Test** step of [rule 32](../CONTRIBUTING.md#pull-requests-ci-and-releases) for the **Stable** channel. After Tom publishes `vX.Y.Z` from its `release/X.Y` branch as a GitHub pre-release, each tester installs it on their machines and works through this list. Tom also runs the integration test. A version is promoted to Stable only when every machine below reports it clean. **Preview** builds (`vX.Y.Z-preview.YYYYMMDD.N`) skip this list: CI decides whether they ship.

Testers get the candidate either way:

- **In the app:** tick **Get Preview builds** in **Settings → Updates**; the app checks at once. Preview players receive a version's release candidates, because `X.Y.Z` is newer than every `X.Y.Z-preview` build. While such a candidate is being tested, no Preview builds are published, so Preview players stay on the candidate until it is promoted to Stable, even though `main` already carries the next version. Once a Preview build of the next version is out, a later patch candidate of a Stable version is older than it, so install that candidate by hand.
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
- A fix merges into `main` through a normal pull request, and a second pull request cherry-picks it onto `release/X.Y` ([rule 32](../CONTRIBUTING.md#pull-requests-ci-and-releases)). The next patch version is published from `release/X.Y` as a new release candidate and tested again from the top of this list. The failed candidate keeps its version and stays a GitHub pre-release.

## On every machine

Work in order, and stop at the first step that blocks the rest. A step that needs the network says so.

1. **Download and check.** Download the installer from the release candidate's page and compare its SHA-256 digest with the one shown on that page ([how](getting-started.md#open-an-unsigned-installer-safely)). A tester who received the candidate in the app skips the download but installs the `.deb` by hand on `linux-5090`.
2. **Install** as the [user guide](user-guide.md#install-on-your-os) describes for your OS. Note every warning the OS shows and whether the guide's steps got you past it.
3. **First run.** One Spot64 window opens. Create a player. **Settings → Updates** shows version `X.Y.Z`. A second launch focuses the same window.
4. **Play.** Play an untimed game against level 3: take back a pair of moves, use all three hint steps, make a premove while the bot thinks, then resign. Start a timed game, check that both clocks run, and resign it.
5. **Review.** Both games appear under **Review**, and their analysis finishes. Open one: accuracy, the win-probability graph and key moments show, and a lesson retry accepts a correct move.
6. **Import games** (network). Import 10 games by a Lichess username, then 5 by a Chess.com username. New and duplicate counts are reported, and analysis finishes for every game.
7. **Train.** Complete one Daily Training lesson. **Profile** then shows the updated skill.
8. **Puzzles** (network). Choose **Download puzzles**, navigate away and back while it runs, and let it finish. Solve one daily puzzle and miss one on purpose; the miss shows up under **Your mistakes**.
9. **Analysis Board.** Engine lines appear. **Explain lines** gives an explanation, and the position health panel shows both sides.
10. **Library.** Open a famous game, and import a short repertoire PGN into Opening Explorer and practise one decision from it.
11. **Settings.** Change the piece set and the board, turn on move sounds, and choose **Send feedback → Open GitHub issue**: your browser opens the prefilled form. Don't submit it.
12. **Relaunch.** Quit and reopen Spot64. Games, progress and settings are all still there.
13. **Logs.** `logs/server.log` in the [data directory](user-guide.md#desktop-first-run-and-data) contains no tracebacks.

On `linux-5090` only, with Ollama running and the [recommended narrator model](user-guide.md#the-recommended-narrator-model) installed: turn on optional local wording in **Settings → Explanations**, analyse a new game, and check that its explanations use the model's wording rather than the built-in template.

## From the second release on

Also test the upgrade, on an install that is still on Stable (**Get Preview builds** cleared, so it hasn't already received the candidate). Install the candidate over the previous Stable release after that release has run at least once, then check:

- **Settings → Updates** shows the new version.
- `backups/` in the data directory holds a `spot64-*-before-X.Y.Z-*.db` copy.
- Earlier games and progress are still there, and the bot answers a move.

After promotion, Tom checks the in-app update from the previous Stable release on his Mac, with **Get Preview builds** cleared: **Settings → Updates → Check for updates**, then **Restart to update**.

## Switching channels

On `mac`, for every release, check both directions:

- **Stable to Preview:** tick **Get Preview builds**. The app checks at once and offers the newest Preview build, or the candidate.
- **Preview to Stable:** clear the box while a Preview build newer than Stable is installed. The app offers nothing and says it stays on that build until a Stable release passes it. It never installs an older version.

## Tom's integration test

- `scripts/check.sh` with every section passes on the commit that `vX.Y.Z` tags.
- On that commit, CI's desktop jobs (the smoke test and installer builds on all three OSes, including the signed-update test), which every push to `release/X.Y` runs, and the Release workflow run for the tag are all green.
- The release page has every installer, update bundle and `.sig` file plus `latest.json`, and `latest.json` names version `X.Y.Z`.
