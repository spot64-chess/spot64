# About Spot64

## Why Spot64?

When a move goes wrong, Spot64 tries to help you see *why*, and then gives you something to practise. It is built for improving club players, roughly 600 to 1600, who keep losing to the same kinds of mistakes, but anyone who enjoys the game is welcome.

- **Your games are the curriculum.** Import by Lichess or Chess.com username, paste a PGN, or play here. Your analysis engine turns supported mistakes into lessons and evidence-linked patterns.
- **Help at the right depth.** Three-step hints go from a nudge to the idea to sound moves. Candidates and an optional blunder guard let you examine choices before committing.
- **Evidence, not promises.** Profile shows game insights, recurring patterns and before/after recurrence with sample sizes. A change is not proof that training caused it, or that your rating improved.
- **Local-first.** Games and progress stay on your computer. Online imports, **Download puzzles** from Lichess, desktop updates and optional local model wording have explicit network boundaries; no online Spot64 account is needed. See [Compatibility](#compatibility) for the compatibility boundary.

## What it looks like in use

### Play a bot and ask for a hint

Pick one of eight relative bot levels, a colour and an optional clock. Untimed games allow takebacks; hints reveal a nudge, an idea, then sound moves with arrows and reasons.

![A third-step hint shows a candidate move, its reason and an arrow on the Play board.](../assets/screenshot-play.png)

### Turn a reviewed mistake into practice

Replay every move with Spot64 accuracy and coverage, an evaluation graph, and up to three trusted key moments to retry. Daily Training brings your eligible lessons back on a review schedule, through hints to a server-verified answer. The Analysis Board also lets you explore up to three engine lines and save variations as PGN.

![Game review shows the board, move list and evaluation for a key moment.](../assets/screenshot-game-review.png)

![The Analysis Board shows a position and its engine continuations.](../assets/screenshot-analysis-board.png)

### Practise puzzles

Solve multi-move puzzles from the free Lichess puzzle database. Spot64 keeps a separate puzzle rating, builds a daily set and lets you practise by theme or revisit your misses.

## What you can do

| Play and review | Practise | Understand your progress |
| --- | --- | --- |
| Eight bot levels; untimed or 1+0, 3+2, 5+0 and 10+5 | Engine-checked lessons; FSRS-scheduled lesson and eligible puzzle reviews | Game insights by phase, colour and opening; clock-pressure coverage when available |
| Three-step hints, Candidates and opt-in blunder guard | **Safe or blunder**: choose a sound move over your played mistake | Recurring patterns with source positions, game counts and scored coverage |
| **Review → Import games**: Lichess/Chess.com username or PGN | **Convert the win**: separate sparring from eligible review positions | Before/after pattern recurrence with game/move counts, intervals and insufficient-data states—not a causal claim |
| Per-move review, key moments and an Analysis Board with engine lines | Daily puzzles, theme runs, missed-puzzle retries and a separate puzzle rating | Daily goals, calendar streaks, named skills and bot results by level and time control, excluding assisted games |
| Premoves, annotations, keyboard moves and board appearance choices | Import a repertoire PGN, practise due decisions and compare imported-game deviations | Download a local coach packet with a pattern summary and annotated PGN evidence |

**Library → Community lesson packs** installs local JSON packs and re-verifies their solver moves with your engine. Pack play **never changes progress or review schedules**; keep the original files because player exports exclude packs. Optional [Maia opponents](maia.md) require operator-provided weights.

## How it works

```text
Play or import → Engine analysis → supported diagnosis → lesson → verified answer
       ↑                                                                    ↓
       └──────────── Profile evidence and scheduled practice ───────────────┘
```

Lesson answers are checked on the server before they update skills and matching review schedules; hints remain app-reported. Patterns use your own moves and show their evidence coverage. Related puzzle themes are practice, not a new diagnosis. [Optional local Ollama wording](user-guide.md#optional-local-explanation-wording) is off by default: built-in explanations need no model, and generated wording must pass evidence checks. See the [system overview](system-overview.md).

## Compatibility

Spot64 uses semantic versioning. From the first release, these are the compatibility commitments:

- **Saved data:** database upgrades preserve player progress. The desktop app automatically copies the database before a version upgrade migrates it; source and Docker users keep their own copy.
- **Player export archives:** tests cover restoring games, completed analysis, lesson and puzzle progress, skill state and review schedules from an exported player archive. Archives written by 0.1.0 or later remain importable ([player archive](player-archive.md)).
- **In-app updates:** updates are verified with the committed Tauri updater public key. This is separate from operating-system installer signing.

The internal HTTP API, CLI flags and UI layout are not stable interfaces.

## What Spot64 does not claim

- It has not been shown to improve over-the-board results or ratings. Bot levels have no Elo figure.
- Lesson hints are reported by the app rather than proven by the server, and the user guide says so.
- Accessibility targets WCAG 2.2 AA on every route, but the hands-on Safari/VoiceOver pass is still pending. See [keyboard use and accessibility](user-guide.md#keyboard-touch-and-screen-readers).
- There is no hosted service, published container image or PyPI package. Desktop installers and Linux packages are not operating-system signed; macOS builds are unsigned and not notarized (ad-hoc signing only). Updater bundles carry separate `.sig` files verified by the app; `.deb` packages do not update themselves.

## Contributing

Bug reports, ideas and pull requests are welcome. The [roadmap](ROADMAP.md) lists features open for contributors, with each item's dependencies and size. Read [CONTRIBUTING.md](../CONTRIBUTING.md) to set up and run the checks. Report security issues privately as described in [SECURITY.md](../SECURITY.md).

## More documentation

The pages of this site cover using Spot64, its engines and models, and how it works. These documents stay in the repository:

- [Opening families](content/opening-families.md) and the [project brief](pitch.md).
- The [LessonSpec package](../packages/chess-lesson-spec/README.md) and the [web client guide](../apps/spot64-web/README.md).
- The [Change Log](../CHANGELOG.md) and the [Security Policy](../SECURITY.md).
- The local API reference, at `http://127.0.0.1:8001/docs` while Spot64 runs.

## License and credits

Spot64 is licensed under the [GNU General Public License v3.0](../LICENSE).

It builds on [Stockfish](https://stockfishchess.org/), [python-chess](https://github.com/niklasf/python-chess) and [Chessground](https://github.com/lichess-org/chessground) (all GPL-3.0-or-later), and imports the [Lichess puzzle database](https://database.lichess.org/#puzzles) (CC0). See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for the full list, and the [licence manifest](licence-manifest.md) for the licence of each kind of file and what to do when you pass it on.

The Spot64 [mark](../assets/logo.svg) is available in `assets/`. [Using the Spot64 name and logo](https://github.com/spot64-chess/.github/blob/main/TRADEMARKS.md) says when you may use it and the name.
