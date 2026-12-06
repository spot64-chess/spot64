# Change Log

All notable changes to Spot64 are documented in this file, newest first.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Every pull request adds one line for its change at the top of `[Unreleased]`, under the heading for its type: Added, Changed, Deprecated, Removed, Fixed or Security ([rule 30](CONTRIBUTING.md#pull-requests-ci-and-releases)). A release turns `[Unreleased]` into the version's section and starts a new one above it. The package version in `pyproject.toml` is authoritative; publication requires a separately authorized annotated tag and GitHub Release.

## [Unreleased]

### Added

- For contributors, CI's new **UI access checks and pictures** job runs the access checks (contrast, keyboard access and reduced motion, in light and dark, on a desktop and a phone) and the design picture suite for web and Python changes, and keeps the picture of every screen as the `ui-pictures` artifact for 14 days. Locally, `scripts/check.sh ui-access` runs the same.

### Changed

- **About Spot64** now opens by saying what Spot64 does, without comparing it with other chess tools.
- For contributors, the roadmap is now version 2 at `docs/ROADMAP.md`: 89 features in 7 pillars and 28 modules, each with its size and its dependencies marked required or helpful, and a table that maps every earlier item ID to its new one. `docs/roadmap.html` is a visual version with a dependency graph and a filterable feature explorer that also fits a phone screen; open it from a checkout, since GitHub shows it as source.
- Boards grow with the window's height up to 1,120 px instead of stopping at 880 px, so a tall wide window shows a bigger board on **Play**, **Review**, **Analysis Board**, **Train**, **Puzzles**, **Opening Explorer** and **Famous games**. Each board leaves room for the status line and moves under it when the page opens, so **Train**, **Opening Explorer** and a famous game open without scrolling; in 1,440 and 1,920 px windows their boards are smaller for it. The board then keeps its size until the window changes. Before a game on **Play**, the board takes the window's height too and the opponent form stays at most 600 px wide, ending level with the board.
- `main` now carries version 0.3.0, the next Stable release, so nightly Preview builds are numbered `0.3.0-preview.YYYYMMDD.N`.
- **Profile → Before and after practice** now shows one line until there is something to compare (a link to practise your recurring pattern, or the games you still need), then a before-and-after comparison with two bars; **Download for your coach** is in **Settings → Share with a coach**.
- In wide windows, pages with a board (**Play**, **Review**, **Analysis Board**, **Train**, a puzzle in **Puzzles**, **Opening Explorer** and a game in **Famous games**) widen to 1,720 px so the board and its panel use the space, and the panel beside a famous game's board now ends with the board. Text pages keep their readable width. For contributors, the two widths are the `--canvas-max` and `--canvas-board` tokens, and a page that shows a board takes the wider one without a rule of its own.
- For contributors, the UI layout checks now also open a Daily puzzle, so a **Puzzles** round is checked for empty blocks, label case and line length like the other screens.
- On **Opening Explorer**, **Train** and **Puzzles**, the panel beside the board now ends with the board on desktop instead of stopping short of it. For contributors, `Column`, `CardRow` and `BoardWithPanel` in `src/components/Layout.tsx` are the shared page layouts, shown on the style guide and named in the UI standard.
- Every Preview and Stable release page lists all change log entries since the previous Stable release, each version under its own heading, above the pull request list on Preview builds and above any notes written when a Stable release is published.
- Contributors have a written UI standard (`docs/ui-standard.md`) for labels, wording, errors, layout, and empty and loading states; contribution rule 33 and the pull request template point to it.
- **Puzzles** shows the solve streak as one line in **Daily puzzle practice** instead of a half-empty card beside it. In **Review** below 1280 px wide, **Play from here**, **Copy FEN** and **Download PGN** sit in a row above **Position health**, and **Settings → Chessboard** lists the piece sets above the board palettes, so no column ends far above its neighbour.

### Fixed

- A Preview release page's list of pull requests now starts after the newer of the last Preview build and the previous Stable release, so pull requests that shipped in a Stable release, including fixes cherry-picked onto its release branch, are not listed again. The first Preview build after 0.2.0 listed #105 and #106, which shipped in 0.2.0.
- For contributors, the design picture suite's `analysis-error` test waits for the engine's busy retries (about 4 s) to end before it expects the error, instead of failing on a slower CI runner just before the error appears.
- For contributors, the design picture suite (`apps/spot64-web/tests/design/screens.ts`) passes on `main` again. Seven tests waited for wording or labels the pages no longer show, or imported a game the seeded player already had, which is now refused as a duplicate; on a phone, **Settings** matched a closed menu option before the visible heading.
- For contributors, the Release follow-up no longer re-runs a failed nightly Release run whose upload job failed before publishing anything, such as while downloading its verified assets, when a later scheduled run has started: that re-run could reuse a tag the later run published. Its issue after three such failures says no Preview build was published, not that a release may exist.
- Nightly Preview builds no longer skip a night that a retry would have published. However late GitHub starts it, the Release workflow waits up to five and a half hours for a CI and a Desktop run of `main`'s head from that UTC day, starts one when a commit merged after the nightly run has none, re-runs failed jobs, including its own build's, up to three attempts in all, and opens an issue when they still fail. While `main` still carries the version just released as Stable, Preview builds are numbered after the next minor version instead of waiting for `main` to move. A second schedule at 08:23 UTC publishes when GitHub drops or delays the first run past it.
- For contributors, `scripts/roadmap/render.py` checks every plan field it reads before rendering, and refuses a field that is missing, of the wrong kind, or blank where a blank would leave an empty title, label or heading, with a line that names its place in the plan, instead of ending in a Python error. It also refuses a pillar or module ID that doesn't look like `P2` or `P2.M3`, an architecture link to a node that doesn't exist, a table column drawn as a bar without a number in every row, and a feature's issue list that isn't issue numbers. An optional field left empty (`null`) counts as left out, and a plan without a `local` section still renders with `--no-local`.
- For contributors, `scripts/roadmap/render.py` refuses a size whose name is empty or only spaces, instead of ending in a Python error or printing a blank name in the size legend.
- For contributors, `scripts/roadmap/render.py` refuses a plan whose sizes are missing, empty, not listed by name or named with numbers, and a feature whose size or status is not text, with a line that names the slip instead of ending in a Python error or a line that blames an unknown size.
- Two web tests that failed now and then on a busy machine (**Train** bringing a wrong move's feedback into view, and **Play** clearing a stored game whose timed link has ended) now wait for the effect they check, and tests that replace the browser's scroll-into-view no longer leave their stand-in for the tests after them.
- For contributors, `scripts/roadmap/render.py` refuses a size whose length in weeks is missing, not a number, infinite or not above zero, or that has no description, instead of drawing a wrong chain and schedule or ending in a Python error, and a plan with no dependencies gets a Dependencies section that says so instead of a legend and buttons above an empty drawing.
- For contributors, the roadmap says there is no chain when no feature has a required dependency, instead of saying every item on a chain is finished, and `scripts/roadmap/render.py` renders a plan with no dependencies at all instead of ending in a Python error.
- For contributors, the roadmap's longest dependency chain now counts only features still to be built, and a finished feature shows as **Done** on `docs/roadmap.html`. `scripts/roadmap/render.py` builds every file before it writes any, and names a feature with a missing or malformed ID by its place in the plan instead of ending in a Python error.
- For contributors, `scripts/roadmap/render.py` names the slip when a plan's dependencies, earlier IDs or set-aside entries are written in the wrong shape, instead of ending in a Python error or a misleading message, and the summary numbers on `docs/roadmap.html` no longer leave an empty block on narrow screens.
- The controls beside a key-moment review now end level with its board, with the instructions and buttons kept at the top: on **Review** and **Puzzles** when you retry a moment, when the coach stops a game on **Play** for a review, and in an imported game's lesson on **Import**.
- In **Review**, the note under the moves and the comments in the move list keep a readable line length in wide windows, even with a key-moment retry open; the note's bar again spans the move list.
- **Profile → Before and after practice** no longer says a mistake hasn't repeated yet while your recurring pattern is still loading or couldn't be loaded, and its two bars are easier to see in the light theme.
- Dates show your own day instead of the UTC day: the server now returns every saved date and time with its time zone, so **Settings → Share with a coach** and Coach's "Sharing with you since" no longer show the previous or next day far from UTC.
- Changing your level on **Profile** after **Skip introduction** no longer brings the introduction back to **Today**, and selecting **Puzzles** in the navigation from a themed or lesson puzzle link now opens the Puzzles start page, with Back returning to that practice.
- **Coach** no longer receives the IDs of a student's games and evidence with their recurring pattern, which a coach cannot open; the pattern and its counts are unchanged. The user guide now says that a coach who deletes and restores their data comes back with no students.

## [0.2.0] - 2026-12-03

### Added

- **Preview builds:** desktop players can tick **Get Preview builds** in **Settings → Updates** to get a new build each night once every check on the main branch passed, and a new version's release candidates before Stable players do; Stable builds also reach them, and switching back to Stable never offers an older version. **Settings → Updates** also lets you choose automatic update checks. Preview builds ship no `.deb`.
- **Coach** has a way in: a student enters their coach's code in **Settings → Share with a coach**, sees who they share with and can **Stop sharing**; Coach lists one row per student (weakest skill, recurring pattern, puzzle rating) and opens one student at a time with their skills, pattern, ratings, before and after practice and folded evidence records, all worded about the student.
- README and documentation pictures: the Spot64 wordmark banner (`assets/banner.svg`) and the social preview image rendered from it (`assets/social-preview.png`), demo GIFs and screenshots, and position health images in the user guide.
- Delete individual or multiple selected games, including their exclusive learning evidence, or opt to delete all games when resetting learning progress.

### Changed

- Spot64 explains start-up and other errors in plain words, suggests how to recover, and keeps technical details available on request; the desktop start-up screen also lets you find the log or report a problem.
- **Library**: **Famous games** are answered on the board with one try, show the game's moves up to the question, explain good alternatives and count only your first answer towards your skills; **Opening Explorer** checks its missions on the board instead of a **Record mission** button; repertoires have their own **Your repertoires** page in plain words; lesson packs use plain words and open a lesson in place of the list; and **Import games** points to a game that is already in your games instead of importing it twice.
- **Settings** is shorter and in plain words: the index names match the sections, phones get one **Jump to** control instead of a screen of links, the **Chessboard** pickers are half the size with the preview beside them, and in a browser **Updates** and **Puzzle library** show one line each (how many puzzles are installed) instead of a developer command and controls that do nothing there; **Explanations** says what the language model option does without naming Ollama up front.
- **Profile** starts with your skills in plain words, weakest first, with links to the moves in your games where a weak skill showed up, then your recurring pattern, daily goal, ratings and accuracy; numbers and rules sit behind **How this works**, Famous Games skills have names instead of "Unclassified skill", your level is one line with **Change**, and the page no longer downloads the full evidence list.
- **Train** says which game, opponent and move each lesson comes from with a link to that move, keeps a wrong move on the board until **Try again** with the next step in view on phones, plays a correct move with the engine's reply, hides your game move in **Safe or blunder** until you answer and then names both choices, lets you skip a lesson, and ends a session with your solved, missed and skipped counts.
- **Puzzles** marks and names the opponent's last move, keeps a wrong move's feedback on screen on phones, hides the mode choice during a puzzle, explains everything in plain words, names themes readably in groups, shows the rating change and how a Solve streak ended, and points a browser without puzzles to the desktop app instead of a command.
- **Analysis Board** keeps your analysis when you leave the page or reload, gives the board the window's height, says under the board who is better in plain words, waits for a busy engine instead of stopping at **Retry**, folds Position health and the annotation tools, makes each engine line one Tab stop, and says which engine a variant needs.
- **Play** no longer asks for **Display name (optional)** (change it in **Settings → Display name**) and shows whether the game review has started, is running, is ready or failed, beside **Review game**.
- **Settings → Chessboard** and the welcome picture default to **Sophia (GNOME Chess)** pieces on the **Green and buff** board for better contrast; saved choices and their existing companion defaults stay unchanged.
- **Today** now puts **Your starting point** first for new players and **Your next step** first for returning players, hides empty progress panels, aligns the remaining panels, and says **Start puzzles** until a puzzle can be resumed.
- For contributors: each Stable release is tested from its own `release/X.Y` branch, so `main` stays open while a candidate is tested: fixes are cherry-picked onto the branch, every push to it runs the full CI and Desktop checks, and Preview builds wait until the candidate is promoted.
- For contributors: nightly CI and Desktop runs start at 00:00 UTC, and the nightly Preview build follows at 02:00 UTC once both have passed.
- For contributors: the project's governance now lives in the organisation repository, [`spot64-chess/.github`](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md), and the contribution guide, README and security policy link there.
- For contributors: pull requests run Python on macOS only for code that touches the operating system, and installer dry runs only for desktop and packaging changes; a nightly run checks everything on every platform and opens an issue when it fails, a job that no GitHub runner picked up is retried once, and `scripts/check.sh --changed` runs locally the checks CI would select.
- For contributors: Preview builds ship with no hand test, Stable keeps the hand-tested release candidate cycle, and the release testing guide covers getting candidates in the app and switching channels.
- For contributors: pull requests that change the web client or the server run automatic UI checks on every screen at desktop, wide and phone sizes: labels start with a capital, no grid leaves an empty block, and board pages use wide windows; each known failure is listed with the issue that fixes it.
- For contributors: every pull request adds its own line to this change log, so `[Unreleased]` always lists what the next release contains.

### Fixed

- **Position health** rows start with a capital (**King safety**, **Overall**), and lessons in **Review**, **Import games** and **Your mistakes** are named in plain words (**Hanging piece**, **Knight fork**) instead of codes such as "board awareness / hanging piece"; the credited skill in **Good move credit** and the coverage counts in before and after practice read the same way.
- Pieces now sit centred in their squares in every **Settings → Chessboard** piece set.
- **Settings → Reset progress**: **Continue and reload** is readable again after a reset; it had red text on the gold button.

## [0.1.0] - 2026-11-30

The first Spot64 release. [Compatibility](docs/about.md#compatibility) states what later releases keep working.

### Added

- **Desktop app** for macOS Apple silicon, Windows x64 and Linux x64 in one window, with Python and three engines bundled: Caissa 2.0 analyses, Arasan 26.1 plays the bot levels, and Stockfish 18 is the alternative engine. Signed in-app updates come from GitHub Releases (**Settings → Updates**); Linux `.deb` installs update by hand. The same application also runs from source (`spot64-cli serve`) or a locally built Docker image.
- **Play** the bot at eight relative levels as White, Black or Random, untimed with pair takebacks or timed with server-owned clocks. Premoves, a three-step hint ladder, unrated candidate grading, a blunder guard, and health meters for you and your opponent beside the board.
- **Import and review** your own PGN or up to 50 public games by Lichess or Chess.com username. Every move is replayed with accuracy, a win-probability graph, up to three trusted key moments, good-move credit and lesson retries.
- **Train** from diagnosed positions in your games: Daily Training, FSRS review scheduling, transfer exercises, opt-in coach mode, conversion practice, recurring-pattern evidence with before/after recurrence, daily goals and streaks.
- **Puzzles** from the Lichess puzzle database (CC0), downloaded only when you choose **Download puzzles** or a file: daily sets, a separate puzzle rating, theme practice, an untimed solve streak and retries of your own mistakes.
- **Library:** opening-family missions, famous games, community lesson packs whose moves the engine re-verifies on install, and Opening Explorer repertoire import, practice and comparison with your imported games.
- **Analysis Board** with up to three engine lines, **Explain lines**, position health for both sides with eight evaluation factors, and seven chess variants with a user-installed engine.
- **Profile** with named skills, accuracy by phase, colour and opening, puzzle-rating history, separate bot-result cohorts and a downloadable coach packet.
- **Optional local wording** through a loopback Ollama service, off by default, with a narrator voice choice and a recommended model. Chess facts always come from verified evidence; rejected or unavailable wording falls back to the built-in template.
- **Settings:** eleven piece sets and fifteen boards, including photographed wood and stone; light and dark appearance; move sounds; **Reset learning progress**; **Send feedback**, which drafts a GitHub issue and sends nothing itself.
- **Your data stays local.** Player-scoped export, import and deletion through the local API; the desktop app backs up the database before any migration.

### Known issues

- The installers are not operating-system signed: the macOS app is ad-hoc signed and not notarized, and the Windows installer has no Authenticode signature. [Get started](docs/getting-started.md#open-an-unsigned-installer-safely) shows how to check a download and open it. Only the update bundles carry signatures, which the in-app updater verifies.
- Win percentages and mistake detection read Caissa's scores on Stockfish's scale, which is provisional ([engines](docs/engines.md#bundled-engines)).
- With the recommended narrator model, **Explain lines** on the Analysis Board falls back to the built-in template.
