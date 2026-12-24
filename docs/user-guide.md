# Using Spot64

Spot64 is a local-first chess practice and learning application. It records games you play or import, analyses them with a local chess engine, turns diagnosed positions into owned lessons, and updates your profile from server-graded practice and supported tactical evidence. Lesson hint usage is app-reported; a recorded unhinted answer does not prove independent solving.

## Contents

- [Start the application](#start-the-application)
- [Updates](#updates)
- [Choose a starting point](#choose-a-starting-point) and [read your strength record](#read-your-strength-record)
- [Keyboard, touch and screen readers](#keyboard-touch-and-screen-readers)
- [Play a game](#play-a-game) and [use hints](#hints-during-play)
- [Import and analyse a PGN](#import-and-analyse-a-pgn) and [review every move](#move-by-move-game-review)
- [Delete games](#delete-games)
- [Practise a repertoire](#practise-a-repertoire), or [save a coach packet or share with a coach](#share-with-a-coach)
- [Train from diagnosed positions](#train-from-diagnosed-positions), [see what you know](#what-you-know) and [inspect patterns](#the-pattern-with-its-evidence)
- [Study the foundations](#study-the-foundations)
- [Daily goals and tracked pattern evidence](#daily-goals-and-tracked-pattern-evidence)
- [Use coach mode](#use-coach-mode), [optional local wording](#optional-local-explanation-wording) and [transfer measurement](#transfer-measurement)
- [Import a puzzle catalog](#import-a-puzzle-catalog) and [practise puzzles](#practise-imported-puzzles)
- [Data and privacy](#data-and-privacy), [save and restore your record](#save-and-restore-your-record) and [manual acceptance](#manual-acceptance-walkthrough)

## Start the application

Follow [Get started](getting-started.md) for source, Docker or the desktop app. Desktop installers are attached to each release on [GitHub Releases](https://github.com/spot64-chess/spot64/releases/latest). Desktop CI artifacts are temporary test builds only, not release downloads; a successful pull-request run does not make its artifacts trusted.

### Install on your OS

- **macOS Apple silicon (arm64):** open the `.dmg`, drag **Spot64** into **Applications**, eject the image and open Spot64 from Applications. The build is ad-hoc signed, not Developer ID signed or notarized. On first launch, allow it once with **System Settings → Privacy & Security → Open Anyway**; never disable Gatekeeper globally.
- **Windows x64:** run the `-setup.exe` installer and launch Spot64 from the Start menu. Installation is per-user and does not require administrator rights. The installer is unsigned; if SmartScreen blocks a download you verified, choose **More info → Run anyway**. Smart App Control offers no per-app exception.
- **Linux x64, AppImage:** make the downloaded file executable with `chmod +x /path/to/Spot64.AppImage`, then run `/path/to/Spot64.AppImage`, substituting the actual filename. AppImage needs FUSE support from your distribution. If that is unavailable, use the Debian package.
- **Linux x64, Debian/Ubuntu:** install with `sudo apt install /path/to/spot64.deb`, substituting the downloaded package's actual absolute path, then launch Spot64 from your application menu. Package installation needs administrator rights.

Before bypassing any warning, follow [Open an unsigned installer safely](getting-started.md#open-an-unsigned-installer-safely): download from the releases page, check the SHA-256 digest, and use only the per-app steps it describes. Desktop installers bundle Python and four engines, including Stockfish 11 for coaching: fresh installs analyse with Stockfish 18 and play the bot levels with Arasan 26.1 ([engine selection](engines.md#which-engines-an-install-uses)). Win percentages and mistake detection use a provisional scale for Caissa: its centipawns are read as Stockfish's ([provisional score scale](engines.md#bundled-engines)). No developer tools or separate engine installation are needed. The updater verifies separate signatures for the macOS `.app.tar.gz`, Windows `-setup.exe` and Linux `.AppImage` bundles. A `.sig` is not a platform code-signing certificate.

### Desktop first run and data

The desktop app opens one window containing Spot64, not a browser tab. Closing it stops its server and engines; on macOS, Dock Quit or ⌘Q also quits. On Linux, close the window: **Spot64 → Quit Spot64** is greyed out. A second launch focuses the existing window. Games survive relaunch in `spot64.db` under the OS app-data directory:

- macOS: `~/Library/Application Support/org.spot64.desktop`
- Windows: `%APPDATA%\org.spot64.desktop`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/org.spot64.desktop` (normally `~/.local/share/org.spot64.desktop`)

`logs/server.log`, the database backups and the temporary puzzle downloads live under the same directory. Keep the app's local storage to retain your player token; on Linux it is in the same directory, in `localstorage/`, and on Windows it is in `%LOCALAPPDATA%\org.spot64.desktop\EBWebView`. The shell uses a fixed origin, so a different server port does not sign you out. Data from the older desktop app is not migrated.

Puzzles and **Settings → Puzzle library** offer **Download puzzles** and **Choose a file…**. Progress and Cancel stay available while navigating. Puzzle downloads always require a click.

**Settings → Endgame tables** offers an optional [five-piece download](#endgame-tables). Positions with up to four pieces are already included.

The desktop window cannot shrink below 960 logical pixels wide. Navigation stays on the left, including when zooming; bottom navigation is reserved for narrow browser windows. The chevron button under the Spot64 logo toggles the sidebar: **Expand sidebar** reveals button labels and **Collapse sidebar** returns to icons; hovering shows which one it does. In compact windows, labels open over the content without shrinking the board; Escape, the backdrop, or a navigation selection closes the drawer. Wide windows remember your expanded/collapsed preference.

An empty puzzle library shows setup across the main content area instead of reserving space for a board. During practice, the board and current-puzzle controls share a bounded workspace; results and hints stay beside the board. **Daily puzzle practice** shows daily progress with the solve streak as one line in it; selection, streak and rating explanations are in expandable sections. Import and update activity icons in the compact sidebar open the corresponding Settings panel.

### Board appearance

Open **Settings → Chessboard** to choose a piece set and a board. The welcome picture and players who have not saved a choice use **Satin Wood Staunton** on **Green and buff**. Original Staunton finishes: Satin Wood, Ivory and Charcoal, Porcelain and Navy, and Maple and Mahogany. Other Staunton sets: Wooden Staunton, Classic black and white, Merida, Chessnut, mpchess and Sophia (GNOME Chess). Other designs: Spatial and Firi. Expressive sets: **Deep Sea**, made for **Tidewater and slate**, and **Arcade Robots**, made for **Lavender and plum**. Flat colours: Brown and cream, Green and buff, Classic brown, Classic green, Walnut, Sand, Slate, Sage, Graphite, Tidewater and slate, or Lavender and plum. Wood: Walnut and maple, Rosewood and boxwood, Mahogany and maple, or Ebony and boxwood. Stone: White and black marble, or Grey and blue granite. You can mix any pieces with any board. A saved choice stays. Piece and palette choices persist independently of **Appearance → System / Light / Dark**. Settings links to the artwork licences and attribution. **Promotion picker** sets where you choose a promoted pawn's piece: **Vertical** (the default) shows a column on the pawn's file with the queen on the promotion square; **Horizontal** shows a row next to the square.

The traditional palettes follow FIDE's equipment standard for tournament boards. The current [FIDE Handbook C.02](https://handbook.fide.com/chapter/ChessEquipmentWithoutElectronicComponenets032026) (from 1 March 2026) gives white, cream, ivory or buff light squares and brown or walnut-tone dark squares: Brown and cream and Classic brown. Earlier editions also named green dark squares with buff or off-white light squares ([FIDE Arbiters' Manual 2020](https://www.fide.com/docs/regulations/ARB%20Manual%202020.pdf), "Chess boards"): Green and buff and Classic green. Brown and cream uses darker dark squares than Classic brown for stronger contrast (3.10:1 against 2.29:1). Green and buff uses a muted sage and buff; its light-to-dark ratio is 2.66:1, a little below Classic green (2.84:1).

Spot64 compares the mean relative luminance of opaque piece pixels with each square colour, giving each piece type equal weight. For Satin Wood Staunton on Green and buff, the lowest ratio from these comparisons is about 1.63:1. The existing test requires at least 1.60:1 for the default pairing.

The wood and stone boards use photographed veneer and stone with a matte finish. They use colour maps only, with no gloss, specular highlight or glare. Every square takes its own crop and orientation of the source, so the grain and veining do not repeat. FIDE gives no numeric contrast for light and dark squares, so Spot64 measures the mean [WCAG relative-luminance](https://www.w3.org/TR/WCAG22/#dfn-relative-luminance) ratio of the light squares to the dark squares and requires at least the Brown and cream palette (3.10:1). The ratio is measured on the encoded texture and checked again on the rendered board in Chromium.

| Board | Group | Light/dark luminance ratio | AVIF | WebP |
|---|---|---|---|---|
| Walnut and maple | Wood | 5.26:1 | 175 KB | 228 KB |
| Rosewood and boxwood | Wood | 7.80:1 | 306 KB | 437 KB |
| Mahogany and maple | Wood | 6.30:1 | 299 KB | 395 KB |
| Ebony and boxwood | Wood | 9.68:1 | 179 KB | 231 KB |
| White and black marble | Stone | 11.62:1 | 520 KB | 532 KB |
| Grey and blue granite | Stone | 6.32:1 | 471 KB | 660 KB |

**Budget.** Each board is one 2000 × 2000 px image, sharp at one texel per device pixel for a 1000 px board on a 2x screen. A board downloads at most 700 KB: AVIF where the browser supports `type()` in `image-set()` (Chromium, including WebView2 in the Windows desktop app, Firefox, and Safari 17 or later), otherwise WebP. Older Safari (14–16), and the macOS desktop app on a Mac whose newest Safari is 16 or older, gets the WebP texture. Decoded, the selected texture uses 16 MB of image memory (2000 × 2000 × 4 bytes); only the selected board loads. From navigation to the second frame after the texture decodes, the Analysis board must paint within 1.5 s. On 2026-11-26, the production web bundle that the desktop app ships (`pnpm build`, served by `vite preview`, Chromium through Playwright on Windows 11) painted each textured board in 435–509 ms over three runs, except Rosewood and boxwood at 460–943 ms. Until a texture has loaded, and in a browser offline before its first use, the board shows flat squares in the texture's mean colours. Rebuild the textures with `uv run scripts/build-board-textures.py`; the build fails if a board exceeds the budget or falls below the contrast minimum. Sources and licences (CC0) are listed in `THIRD_PARTY_NOTICES.md`.

Settings lists the piece sets in two groups: **Staunton pattern** and **Other designs**. FIDE Handbook C.02 (section 6.1, from 1 March 2026) requires Staunton-style tournament pieces, a light set and a dark set, and a matte finish that does not shine excessively. Its height and base proportions apply to physical pieces; flat board graphics do not reproduce them. Every set in the Staunton group draws the standard Staunton forms: a cross-topped king, a crowned queen, a mitred bishop, a horse-head knight, a crenellated rook and a ball-headed pawn. Saved choices keep working after an update. If an earlier installation saved only one valid choice, the other still uses its former default (Wooden Staunton or Walnut and maple). With no valid saved choice, the new default pair applies. California, Maestro and Staunty are no longer included, because they may not be used commercially; a player who had chosen one sees Satin Wood Staunton on the same board as before.

| Piece set | Staunton pattern | Licence |
|---|---|---|
| Satin Wood Staunton, default | Yes | GPL-3.0-or-later |
| Ivory and Charcoal, Porcelain and Navy, Maple and Mahogany | Yes | GPL-3.0-or-later |
| Deep Sea, Arcade Robots | No | GPL-3.0-or-later |
| Wooden Staunton (adapted from cburnett) | Yes | GPL-2.0-or-later |
| Classic black and white (cburnett) | Yes | GPL-2.0-or-later |
| Merida | Yes | GPL-2.0-or-later |
| Chessnut | Yes | Apache-2.0 |
| mpchess | Yes | GPL-3.0-or-later |
| Sophia (GNOME Chess) | Yes | W3C Software Notice and License |
| Spatial | No | MIT |
| Firi | No | CC BY 4.0 |

In every set, each piece's visible outline sits centred in its square while keeping its original proportions.

### Board controls

- **Premove (Play only):** while the bot thinks, drag your next move. It is queued locally, then checked against the bot's reply and submitted only if legal. An illegal premove is discarded. Use **Cancel premove**, Escape inside the board controls, or right-click the board to cancel. Promotion choices appear when the premove becomes legal. Premoves are disabled during coach interruptions, hint previews, offline play or queued-move synchronization, and in puzzles and lessons.
- **Your annotations:** right-drag on any board for a purple arrow; right-click a square for a purple circle. Click the board to clear your drawings. These unnumbered marks stay on your device and are separate from numbered coach/hint arrows; clearing them does not remove server annotations.
- **Flip board:** Play, Review, Analysis and Puzzles each have a **Flip board** button. It reverses the pieces and coordinates for that board without changing the position, your playing colour or legal moves. **Read board position** reports the same position and viewing side.
- **Move sounds:** **Settings → Sound and position health → Move sounds** is off by default. Moves, captures, checks and game endings use quiet, locally synthesised sounds, with no audio files or downloads. Sound starts after a keyboard or pointer interaction. Turn it on to hear them; the setting survives restarts.

### Endgame tables

Endgame tables give the exact result of positions with few pieces. Spot64 includes positions with up to four pieces. In the desktop app, go to **Settings → Endgame tables** to add positions with five pieces. The download is 934 MiB and needs a little extra free space. It only starts when you choose **Download five-piece tables**. When some of the files are already installed, Settings shows how much is left to download.

You can leave Settings while it downloads. **Cancel** keeps the files that passed the check; choosing **Download five-piece tables** again picks up from there. Use **Remove five-piece tables** and confirm to free the space. This does not remove the included tables, and resetting learning progress or deleting player data does not remove the download. Drills from five-piece endings that the tables graded pause until you download the tables again.

If you use Spot64 in a browser, whoever runs it can [place the files in the data folder](endgame-tables.md#install-and-remove-the-five-piece-set). Spot64 checks the files before using them.

### Reset learning progress

Open **Settings → Reset learning progress** to start fresh without deleting your account, imported libraries or settings. Reset clears puzzle and lesson results, learning ratings and strength estimates, streaks, mastery, achievements and review schedules, including active learning sessions. Configured goals are kept. By default, saved games and analyses are also kept. To remove them as part of the reset, tick **Also delete all games** (off by default). The confirmation screen explicitly lists whether games will be deleted and requires the exact phrase **RESET PROGRESS** before **Permanently reset learning progress** becomes available.

Reset cannot be undone. After success, choose **Continue and reload** to load fresh state; reload other open Spot64 tabs too.

When games are kept, historical games remain reviewable. Reanalysing or finishing a game created before the reset does not restore its old strength, mastery or review schedules. New learning attempts can still use preserved content. When games are included, they are permanently removed using the same boundary as [Delete games](#delete-games), including active play sessions.

### Updates

Updates work in the desktop app. Browser and container installs do not update themselves.

In the desktop app, open **Settings → Updates** for the installed version, last check time, **Check for updates**, and release notes. In a browser, Spot64 is updated by your Spot64 server, and the panel only links to the release notes and the Spot64 download. **Check for Updates…** is also in the Spot64 application menu on macOS and the Help menu on Windows/Linux. Linux `.deb` installs, read-only installations and macOS App Translocation cannot update themselves and never check. There, **Check for updates** and both checkboxes are disabled, and the panel gives the reason and a download link; the menu item stays available but does not check.

**Automatically check for updates** is on by default. The app checks ten seconds after launch and every 24 hours while it stays open, and downloads signed updates in the background. Turn the box off to check only when you choose **Check for updates**, use the application menu or change the update channel; then use **Download** for an available version. You must always explicitly choose **Restart to update**, which stops the local server before installation and relaunch.

**Get Preview builds** is off by default. Stable builds are tested on every platform before release, usually every few weeks. Preview brings the newest features, usually every day or two. They may have rough edges, and your data is backed up before every update. Changing this choice checks the selected channel immediately. When you switch back to Stable, Spot64 stays on your installed Preview version until a newer Stable release is available. Both checkboxes are saved across launches.

Update progress is pushed directly from the native updater to the panel and sidebar; changing screens does not stop an update or create another progress poll.

If checking, downloading or installation fails, the Updates panel explains the failure and offers **Retry**. Linux `.deb` installs cannot self-update; choose **Download Spot64** in the panel to open the release page, then install the newer package. A read-only installation or macOS App Translocation also shows an explanation and a download link. On macOS, move the app to a writable Applications folder and launch it there.

Where it can update itself, the app contacts **GitHub Releases** (`github.com/spot64-chess/spot64`, with GitHub's release-asset download hosts) to check for and download updates. These requests disclose normal network metadata such as your IP address; they do not upload your games or database. Updates must pass signature verification against the app's compiled-in public key.

Before a newer desktop version can run database migrations, the server creates a consistent SQLite copy in the data directory's `backups/` folder, retaining the newest three. First launch records the version without a backup. If a required backup fails, startup stops rather than migrating unprotected data. There is no automatic application-bundle rollback: reinstall an earlier trusted release if a new app cannot start, and keep the database backups safe.

### Browser and source operation

The development-only `scripts/run.sh` instead uses the API on port 8001 and Vite on 5173.

The one-port source command is `uv run spot64-cli serve` after building the web client. It serves the UI, API and API reference at `http://127.0.0.1:8001`; use `--port PORT` to choose another port and `--no-browser` to suppress browser launch. Docker serves the same application on container port 8001 and keeps its database in `/data/spot64.db`; retain the `/data` volume. Source operation defaults to `database.db` in the working directory unless `SPOT64_DATABASE_URL` is set. Browser identity is tied to the exact browser origin, so changing hostname or port does not carry the stored token across.

On your first visit, enter a display name and select **Start learning**. Spot64 creates a player identity once; its bearer token stays in that browser's local storage. Use a separate browser profile for a separate player. Returning visits keep the stored identity. To change your name, open **Settings → Display name**, enter the new name and select **Save**. Your existing games and progress stay with the same player.

**Today** puts **Your starting point** first while your introduction is pending or in progress, followed by **Your next step**. Returning players who have completed or skipped the introduction see their next useful action first, then their latest game and progress when available. Puzzle practice, skills, recurring patterns and daily goals appear only when there is something to show. **Skills to practise** names your three most frequent mistakes and in how many of your last analysed games each was found. The navigation groups game history and **Import games** under **Review**, daily lessons under **Train**, and Opening Explorer and Famous Games under **Library**, which also links to Import games. **Profile** counts the mistakes found in your last games and links to the moves; **Coach** opens the existing linked-student dashboard. The shell follows your system's light or dark colour scheme.

Screen code loads when you first visit that screen. A loading status keeps navigation available, and a failed screen download offers **Reload screen**. Browser installs cache visited screen code for offline reuse rather than downloading every screen at startup; an uncached screen needs a connection. Cached code does not make live server operations available offline.

## Choose a starting point

New registrations see **Your starting point** in Today. Existing players are not
automatically enrolled: on Profile, select **Set your level** (or **Change**) next to **Your level**, choose a level and select **Save level** to opt in; **Your starting point** then appears in Today.
Declare Beginner, Developing, Club, Advanced or Not sure (in Today, select **Save level
and show suggestion**). The server immediately suggests bot level **2, 3, 5, 6 or 1**
respectively (`declared-level-v1`); puzzles are not required to obtain it. These are
overridable starting choices, not measured strength, placement results or human Elo.

**Skip introduction** and **Continue later** keep your identity and any recorded
progress. Returning or reloading uses the same stored browser identity and server
record; no second registration is needed. A later declaration does not reset the
introduction's original start time or erase a manual bot choice. After **Skip
introduction**, changing your level on Profile changes only your level and suggested
bot level; the introduction stays skipped.

After declaring, **Start/resume daily puzzles** opens the existing Puzzles screen:
resume the active run or use its Daily **Start** action. The introduction counts the
first five daily-slot-bound runs started after the server's introduction start time,
not a separate placement set. A run already active before opting in does not count;
a previously reserved daily slot can count if its run starts after opting in. Each qualifying run closes once, whether solved (with or without hints),
failed or abandoned. The displayed count comes from server evidence, carries into later days,
and does not estimate playing strength. A short or empty daily catalog never blocks
**Play now**; practise another day rather than rerolling or manufacturing slots.

Play preselects your saved last manual bot choice, otherwise your declared-level
suggestion, otherwise level 1. Only explicitly changing **Bot level** saves a manual
choice. Suggestions never overwrite it and results never adjust the level
automatically. Analysis Board and Famous games keep their level-1 defaults.

## Read your strength record

Profile's **Your ratings** shows your level, the suggested bot level, your puzzle
rating with its recent change and your results against the bot. Coach shows the same separate values for
explicitly linked students, including whether the puzzle rating is still settling; it does not show
the internal profile rating as a measured player rating.

The **puzzle** scale starts at **1200**, uses **K=32**, and is provisional until
**20 rated puzzles** (shown as **Still settling**). **Each rated puzzle** lists before/after values and whether it was solved. This
is not chess/FIDE/site Elo, a bot-level conversion, theme mastery or a demonstrated
improvement outcome. New skill states still use the provisional **(3, 2)** seed:
it is a prior, not observed ability. Measured skill evidence is preserved, as is the
internal **1500** profile rating; onboarding changes none of those values.

Bot result samples are separated by **bot level, server-stamped policy version and exact time control**, not mixed into puzzle Elo. Untimed results retain their own history; 5+0 and 3+2 never share a cohort. Each cohort shows eligible wins/draws/losses, latest-five and previous-five samples and their trend; fewer than five games in either window means insufficient data. Ordering uses game creation time and id, not analysis completion. Legacy tracked results use the separately disclosed `v1(unstamped)` policy; Maia is excluded. Seed, colour and arbitrary client config keys do not define new cohorts.

Only owned, tracked, completed games with terminal results, a standard start, no
coach mode and **no recorded in-app hints** qualify. Imports, unknown assistance,
unfinished/unknown results and custom starts do not; resignations do. Analysis
credit status is not required. These filters do **not** certify absence of takebacks
or external help, and the windows describe results against that bot policy—not
human playing strength or causal improvement. Archives preserve onboarding and
existing history without replaying ratings; old archives without onboarding remain
unplaced and opt-in.


## Keyboard, touch and screen readers

- Use **Skip to content** to reach the main study area. Tab/Shift+Tab move between native controls; Enter/Space activate buttons. Navigation and browser Back/Forward move focus to the new study area and update the page title. Focus outlines follow the system light/dark theme.
- Boards have a readable position alternative listing square coordinates, piece colour/type, side to move, check/result and legal choices. It reflects the same position as the graphic, including selected review and preview positions; it does not disclose unrevealed hints, puzzle solutions or engine recommendations.
- Use the board's labelled move field for strict UCI (`e2e4`, `e1g1`, `e7e8n`) or canonical English SAN (`e4`, `Nf3`, `O-O`). UCI is trimmed and lowercased; SAN is trimmed but case-sensitive and must match the generated legal notation, including disambiguation, capture, check or mate suffixes. Ambiguous `Nd2` is rejected when `Nbd2` is required. Non-English SAN piece letters are not supported.
- Submit a legal move with Enter or the submit button. Illegal/ambiguous input announces an error without spending a server attempt. Promotion without a UCI piece suffix opens the promotion picker on the board with focus on the queen; the arrow keys move between the pieces, and Escape takes the move back without playing, so you can correct the entry. Input stays unavailable during opponent turns, pending requests, promotion and read-only replay/line previews. Pointer drag and source/destination taps remain available.
- Hints announce their revealed step. Candidate previews are study-only: return to the game position before moving. **Close hints** or Escape inside the hint panel clears the preview and restores the Hint control. Lesson hints and server feedback are announced separately from graphical annotations; arrows/highlights have coordinate-based text equivalents.
- In Review, use move buttons, replay controls or keyboard graph points (Enter/Space; Left/Right changes ply). The move list is the full-size touch/keyboard equivalent of the graph's small points; labelled bands and key moments do not rely on colour. **Retry this moment** opens a named region; **Close retry**, **Finish Review**, or Escape inside it returns focus to the opener (or review heading if attempts exhausted). Imported lesson review similarly returns to its Review button. Famous Game study keeps its board read-only; use its separate prediction field for UCI/SAN.
- These controls cover Play, Review/owned analysis, free Analysis, Daily Training, Puzzles, Opening Explorer, Your repertoires and Famous games. Today, Library, Import, Profile, Coach and onboarding use the same navigation, labels, focus and responsive shell. At narrow widths/zoom controls and text reflow rather than requiring horizontal scrolling in the document or main area; the two-dimensional board fits its container. Reduced-motion preference disables decorative animation/transitions.

**Acceptance limits:** WCAG 2.2 AA is the target across shipped routes, not a certification. The human macOS Safari/VoiceOver position, move, promotion, hint, review and puzzle pass is **pending owner observation**. Keyboard/role-name and emulated touch/reflow checks do not substitute for that pass or establish support for every screen reader, real iPhone or browser. Record actual OS/Safari/VoiceOver versions and results before treating assistive-technology acceptance as complete; no unavailable AT results are claimed.


## Play a game

1. Open **Play**.
2. Your existing player identity is used without asking for your name again.
3. Keep the preselected **Bot level**, or explicitly change it to save your manual preference, and choose **Play as** (White, Black or Random). As Black, the opponent makes the opening move before you play.
4. Select **Coach Mode** only for opt-in, post-move interruptions; start the game and use the labelled move field, source/destination taps or drag-and-drop. The SAN move list includes both sides' moves.
5. If a pawn reaches the last rank, choose the queen, knight, rook or bishop from the pieces shown on the board; that exact promotion is played. Press Escape or click away from the pieces to take the move back. Play, Daily Training and critical-moment lessons share this board.
6. Reload or return to **Play** to resume with your chosen colour and orientation from the server's latest state, including after browser Back or Forward. Untimed offline moves stay queued until the connection returns; timed moves require a live server response and are never queued. Moving, resigning and taking back stay disabled until the canonical game is loaded; if that refresh fails, use **Retry game refresh** before continuing. **Take back** undoes your last move and the bot's reply; it is unavailable in timed games, coach mode, after completion, while offline moves are queued, or before you have played a move pair. The bot's opening move is never removed.
7. Select **Resign**, or finish by checkmate, draw or timed flag-fall. The server decides the result. Once a game has moves, Spot64 queues its analysis automatically on completion. Play shows **Review started**, **Review running**, **Review ready**, or **Review failed** beside **Review game**. If it fails, open **Review game** and select **Retry analysis**. If automatic status updates pause, select **Refresh review status**. Resigning before the first move in an untimed game creates no empty game and has no review link.

A tracked-pattern link can open a different unfinished game without replacing the
browser's previously stored game. Return to **Play** without a `session` query to
resume that stored game. Ended or missing session links are consumed automatically
and fall back to the stored game when one exists.

Play offers eight server-defined levels from `GET /v1/bots`; Analysis Board's play-from-here and Famous games' **Play on from here** default to level 1. The API takes `opponent_config: {"bot_level": "1"}` for Stockfish and optional `player_color` (`white`, `black` or `random`). Omitted colour uses the position's side to move. All eight levels use the same session-seeded MultiPV candidate policy with decreasing error budgets. They are calibrated relative to each other, **not Elo-anchored**, and show no Elo figure. This describes the Stockfish ladder; a fresh desktop or Docker install plays the levels with Arasan at a fixed `UCI_Elo` per level ([engines](engines.md#which-engines-an-install-uses)). Stockfish's native reduced-strength move generator has no seed control, so it is not used for these levels. Maia's rating-based `strength` is unchanged. Stored older Stockfish sessions still resume using their original native skill setting.

A live opponent move and a background analysis use separate engine pools. Analysis beyond the per-player daily admission quota remains queued; it is not silently discarded.

Run `uv run spot64-cli bots calibrate` to play 20 fixed-seed, node-limited games per adjacent level pair, with each opening from both colours. Live play and calibration share the default budget of 1,000 nodes per move. The command independently repeats every game and compares the full move records, then prints the Stockfish version and each higher level's score against the level below; it fails if a repeat differs or any score is below 60%. Repeat the command with the same Stockfish version for identical results. Calibration is a relative engine test, not a human-rating estimate.

### Timed play

Choose **Untimed** (the default), **1+0**, **3+2**, **5+0** or **10+5** before starting. The first number is each side's initial minutes; the second is the seconds added after that side makes a legal move. Both White and Black clocks are visible, and only the active side runs. Bot turns consume actual thinking time with a bounded visible delay; the bot's existing playing policy is unchanged.

The server owns balances, increments and flag-fall. A clock reaching zero on screen does not declare the result: the app refreshes the authoritative state. The opponent wins on a flag unless it lacks mating material, in which case the result is a draw. Flag draws use an insufficient-material check, not general position-aware dead-position detection. Reloading, navigating, closing the browser or restarting the server does not reset or pause a deadline. Hints, Candidates, blunder-guard checks and coach interruptions do not pause clocks. A failed connection can leave an already accepted human move awaiting the bot; refresh/resume uses the retained position and clock instead of replaying the move. Timed takebacks are unavailable.

At zero, the single deadline refresh waits for the server's clock transaction to commit; it does not poll for clock status. If that wait exceeds 15 seconds, the board shows a refresh error and offers a retry. Time continues to run while waiting.

Supported archives preserve and validate clock state; importing an active game retains its original deadline, so time spent outside the app still counts. Timed exports declare their timed session IDs alongside the clock rows; an incomplete declared clock set is rejected, while historical static clock settings remain untimed. Resetting learning progress without deleting games preserves the game's clock without restarting it; deleting the game or player removes the clock. Before downgrading a database with retained timed games, use the reviewed pre-migration backup: the downgrade refuses to discard clock state. The desktop backup policy above still applies; source/CLI operators must retain their own pre-migration copy.

**API compatibility:** new `clock_config` requests use numeric integer `initial_seconds` (1–86,400) and `increment_seconds` (0–60), not string values or the old static `time_remaining_ms` key. Timed move and opponent-resume commands carry `expected_clock_version` matching the returned `clock.version`; protected moves also retain their assistance-generation check. Move and opponent-resume commands return their own committed move/status/clock transition; retrieve the full current session with `GET /v1/play-sessions/{id}`. Optional `after_clock_version` waits once, up to five seconds, for an active timed clock version to change; it returns the authoritative snapshot without driving the opponent or changing clock state. Historical archives without an authoritative clock row remain untimed.

### Candidates and blunder guard

Select one to three legal moves in **Candidates**, then **Grade candidates**. The board does not move while Spot64 evaluates your proposals. Choose a graded move explicitly to play it.

**Blunder guard** is unchecked until you enable it. It checks each proposed move before playing it; a blunder warning requires **Play anyway** or **Cancel**. Other scored verdicts play your original proposal, never an engine replacement. Busy or failed checks do not play a move.

Both features require a connection. Their protected moves never enter the offline queue. A changed position or expired verdict requires a fresh check. Candidates and guard verdicts count as full engine assistance before results appear, including after cancellation, reload or takeback; the session shows the recorded assistance modes. Assisted positions earn no good-move credit, and assisted games do not count toward bot strength. This records in-app assistance, not whether external help was used.

Your accepted move is saved before Spot64 waits for its bot reply. Do not replay an accepted human move or reuse an expired grade.

- **Untimed games:** if the bot fails or a protected completion becomes uncertain, use **Retry game refresh** to load the saved position, then **Resume bot turn** if the bot still has to move. Reloading an active game also restores this recovery control.
- **Timed games:** Spot64 automatically refreshes the saved position and attempts the pending opponent turn. If that attempt fails while the opponent still has to move, choose **Retry opponent move**. If another opponent command is already running, Spot64 waits once, up to five seconds, for its clock version to change; if it is still pending, use **Retry game refresh**. Failed game refreshes also offer **Retry game refresh**. These controls recover the saved turn and clock without replaying your human move; clocks keep running.

Queued moves are matched against the saved starting position and full move history before synchronization. A human move already saved is not sent again. Entries with an unknown or mismatched source position are retained and keep only their own session paused; other sessions can synchronize.

For older queued moves without a recorded source position, choose **Discard legacy queued moves…** and review the warning. **Keep queued moves** cancels without deleting anything. **Discard and refresh** permanently removes only the confirmed older local moves from that game; saved games, other games' queued moves and entries with a recorded source are kept. Play remains locked until the saved game has refreshed successfully.

### Hints during play

Select **Hint** beside the game board for a three-step ladder: first a highlighted square and a question; press again for the idea and the piece to consider; press a third time for up to three numbered sound moves and their arrows. Candidates label engine-line-backed reasons **Tactical** and local move facts **Principle**; **engine preference** means neither applies. Principles describe development, castling, centre occupation or added control, rook files, king escape squares against back-rank mate, or passed-pawn advances. They describe what a move does, not why it is best or a promise of winning. Only moves inside the engine tolerance receive reasons. The first two responses do not disclose moves or their destination squares.

Use **Preview candidate** to open a candidate's line as an example, then **Play example**, **Pause**, **Previous move**, **Next move** and **Replay** to watch or step through it without submitting any moves ([Watch an example](#watch-an-example)). Select **Return to game position** before continuing play, or **Close hints** to clear the arrows. The first two hint steps show no example: they reveal only the square, piece or idea they describe. New game moves invalidate old hints. Hints require a connection and are unavailable while a move is pending, offline moves await synchronization, or a coach interruption is open.

Live hints are recorded on the server before they are revealed. Any hint step excludes good-move credit for that canonical position, including after reload, takeback or revisiting it with different move counters. Closing the panel does not erase assistance. If the position changes while a hint is being prepared, request a new hint; the stale hint is not disclosed. Standalone FEN study hints remain available without claiming live-game assistance history.

### Health meters during play

Below the hint ladder sits a subtler level of help: the **Health meters** panel beside the game board. It shows the same meters as the [position health panel](#position-health), with columns for you and your opponent: king safety, material, threats, piece placement, mobility, pawn structure, passed pawns, space and an overall meter. The meters update after every move, yours and the opponent's, and a ▲ or ▼ marks a meter that rose or fell with the last move. They never show a move, a square to move to or an engine line, and they need no language model or engine search. While you step through earlier positions, the meters keep reading the live position and the panel says so.

![Health meters during play show You and Opponent columns, category readings and the options to show or count them.](../assets/play-health-meters.png)

The meters are on by default. Clear **Show health meters** in the panel to hide them; the choice persists. This switch is separate from **Settings → Sound and position health → Position health panel**, which controls the Analysis Board and game review.

By default, reading the meters does not count as taking a hint: hint statistics and good-move credit are unchanged. Turn on **Count the meters as a hint** to count them. Then, with you to move, the server records the position as the first hint level before the meters show, like the first **Hint** press. This excludes good-move credit for that position, and the **Engine assistance used** line lists hints. A position is counted once, however long the meters stay on screen. If the meters cannot be read, the position is not counted. If the position cannot be counted, its meters stay hidden and the panel says why; you can still move. If you move while the position is being recorded, it stays counted. Counting a position does not clear an open Candidates or blunder guard result: you can still play it. The API is `POST /v1/play-sessions/{session_id}/health-hint` with `player_id` and `fen`.

Run `uv run python -m spot64.learning.evaluation.hint_coverage` to report tactical, principle-only and fallback shares of candidate moves over the original 40 recorded real games, without launching an engine. Each reached position uses its deepest available recording (deep source, focused reply, or fast search); at most three tolerance-qualified candidates count per position. Tactical takes precedence when a candidate also has a principle. These shares measure explanatory coverage, not correctness or learning outcomes, and have no pass threshold.

## Import and analyse a PGN

1. Open **Review → Import games** (or **Library → Import games**).
2. Paste a game, choose **Your side** (White or Black), and import it as the active player. A matching PGN player id or display name pre-selects your side. Lessons and profile observations use only your moves; older games without a stored side cannot be analysed. Pasting the same game again for the same side (every tag and move the same) does not import it twice: the page says "This game is already in your games." with **Open the saved game**. The same moves for your other side, or with a different event, round or date, are a new game.
3. Open **Review**, select the imported game, then select **Analyse game** when it has not already been analysed.
4. The import screen starts the analysis itself and shows its progress, then the learning opportunities it found. In **Review**, a game still being analysed says so; select **Refresh review** to see the result.
5. Replay every move on the analysis board, including unflagged moves and the final position. Select a move, a graph point or a key-moment marker to keep the board and move list linked. **Autoplay** plays the game by itself at the speed on the button beside it, which Spot64 remembers: **1×** (1.4 seconds a move), **2×**, or **Auto**, which plays quiet moves at 2×, slows to 1× for the move into a turning point and stops there. Turning points are mistakes and blunders by either side, only-moves by either side, key moments, good moments, moves that change White's chance of winning by 15 points or more, and the final position. An only-move is the engine's best move when the second-best move loses 30 points or more of the chance of winning; analysis finds them with a second engine line for every position, the move list marks them □, and the summary counts yours. When an analysis has no second engine line, for example a game analysed before only-moves existed, the summary shows **Unavailable for this analysis**. Analysis keeps at most five lessons at distinct source positions, ranked by win-probability loss and diagnostic confidence, with a penalty for skills already represented by kept lessons. A deeper source search can discard a flagged move when the move actually played is sound; lower-ranked mistakes then fill the available slots without a skill penalty for discarded candidates. Only kept lessons have review schedules; evidence and profile observations still include all diagnosed owner opportunities.

PGN analysis progress arrives through a live authenticated stream, not repeated status requests. Leaving Import stops its listener without cancelling the server's saved analysis job; use Review to return to the saved game. Too many concurrent progress streams or a disconnected stream reports an error rather than silently polling. Deleting the player closes their open analysis streams.

For a deterministic manual diagnosis walkthrough, import this game:

```pgn
[Event "Manual diagnostic test"]
[White "Manual Tester"]
[Black "Opponent"]
[Result "0-1"]

1. e4 e5 2. Qh5 Nc6 3. Qxe5+ Nxe5 0-1
```

The analysis identifies the hanging queen as `board_awareness.hanging_piece`. Lesson answers depend on the engine analysis, not a hard-coded move.

### Good move credit

Review lists credited moves with a plain-language proof and a button selecting their ply on the board. Each owner move also shows credit or its exclusion reason. A credit updates the score Daily Training uses to choose lessons; Profile does not show that score.

Credit is deliberately conservative: only a newly tracked, completed game's scored sound owner move that exactly matches the stored first engine line can qualify. Supported tactics are profitable captures (not while in check, not mere recaptures restoring material, with a known preceding move) and checks whose legal line proves material gain or a positive mate score. Capture takes precedence when both apply. Each player/game/canonical source/skill earns at most one +1 success update; repeated positions cannot farm credit. A player earns at most **two credits per skill per game**. When more qualify, proven mate comes first; otherwise higher proven net capture gain or checking-line material gain comes first, then the earliest ply. Other qualifying moves show **“per-game credit cap reached”**. Archives exceeding two credits for one player/game/skill are rejected rather than silently trimmed. Same-source lessons, attempts and failed observations exclude positive credit rather than changing existing failure or practice semantics.

“No in-app hint” means only that Spot64 recorded no hint at that source; external assistance cannot be established. Imported games, old archives and unknown assistance history do not establish eligibility. Coach mode, custom-FEN starts (“started from a studied position”), hinted sources and analysis performed before the game ended receive no positive credit. Review reads and review-only backfill never award it later. Other lesson practice and hinted half-credit are unchanged.

Not every good move earns credit. Unsupported, untrusted, retired or incomplete proofs earn none. Low-budget engine lines are coarse evidence, not measured improvement, a playing-strength rating or an independently validated positive-tactic precision claim.

### Back up before upgrading or rolling back

Before a database migration, save both a **player archive** ([Settings](#save-and-restore-your-record)) and a **database-file copy**. Stop Spot64 before copying SQLite so the backup is consistent; keep the copy outside the live data directory. The player archive preserves owned progress and credit/hint provenance, while the database copy also preserves shared data. Keep the matching application version and verify the recovery path on a disposable copy before touching your working database.

The desktop app refuses to downgrade a live database, and a release from before Stockfish 18 became the default can't start on data made by a newer install. Preserve the database, player archive and matching application version before attempting recovery. A restored pre-upgrade copy contains none of the games, practice or settings changes made after that copy was taken.

### When a mistake says provisional

Spot64 checked how often it names a mistake correctly, separately for each engine. The engines it comes with passed for every kind of mistake it names. If you chose another engine or version, or an old analysis doesn't say which engine made it, the mistake's name ends in **(provisional)**: it may be wrong more often. Its lesson and practice work as usual. [Which engines were checked](engines.md#which-engines-diagnoses-are-measured).

### Measure diagnosis precision offline

Run `uv run python -m spot64.learning.evaluation.real_games` from the repository root. It prints precision, prediction support (TP + FP), true/false positives and missed reference labels for every skill code, without launching Stockfish. `--check`, also run by `scripts/check.sh`, rejects regressions of the frozen trusted-code allowlist: precision must be at least 0.80 with support of at least 10.

Game analysis and coach interruptions show exactly one measured primary cause, with no secondary codes. Only the frozen trusted codes generate these lessons, explanations and diagnosis-derived profile updates. Untrusted detections remain stored evidence; existing skill rows are not deleted. Game lessons without the required real-game fast-proof marker are hidden even when their code is trusted. Patterns, weekly summaries and opening error rates use the same visibility policy. Hidden rows remain stored but reserve neither lesson slots nor source positions. A hanging-piece lesson must replay a legal fast reply that wins its named piece in the target-local exchange, with whole-line profit only a secondary check. Calculation signals remain explicitly unvalidated hypotheses, not claims about where a human stopped thinking. Curated Opening Explorer and famous games use author-assigned teaching codes, not detector diagnoses.

The committed `tests/fixtures/real_games/real_games.pgn` contains the first 40 qualifying games from the January 2013 Lichess CC0 archive: both ratings 600–1600 and at least 20 plies. `recorded.json` records the source URL, published source checksum, selection rule, engine identity and fixed node limits. Reference labels use only the first principal variation from separate **1,000,000-node, MultiPV-4** source and reply searches. The hardened detectors use **10,000-node** signals instead. The oracle module does not import evidence composition or detector predicates. For a capture, only consecutive captures on its target square establish the named piece's exchange-local gain; profit elsewhere later in the line cannot justify calling an evenly traded piece hanging. Whole-line material gain is only a secondary check. Each detector is arbitrated separately for measurement, so competitors cannot conceal false positives. This remains an engine-derived operational reference, not independent coach review or proof of rating gains. Calculation is operationalised as material lost only later in a line; development as an engine move developing a home minor while at least three remain home in the first ten moves. These labels do not reveal where a person stopped thinking or prove that an opening choice caused a loss.

To reproduce recordings, download the compressed source named in provenance and run `uv run python scripts/record_diagnosis_reference.py SOURCE.pgn.zst` with Stockfish and `zstd` on PATH. The recorder verifies the published archive SHA256 before streaming decompression. `--augment-before` preserves existing output and records only missing deep source positions.

The preregistered fresh sample comprises the next 80 qualifying games in source order, not a selection of mate examples. The original 40 games are development evidence, not the fresh trust test. **Allowed checkmate** (`threat_processing.allowed_mate`) requires a legal engine mating line in at most three moves after the mistake and a 1,000,000-node source search that does not find an already forced mate against the mover. This source-depth confirmation is the exception to the fast-only detector policy above. The trust threshold is precision ≥0.80 and support ≥10; the fresh sample alone decides promotion, and insufficient support does not trigger more games. See [the implementation and limits](evaluation/allowed-mate.md) and [the measurement report](evaluation/real-game-diagnosis.md).

The trust holdout tests **Missed capture** on a separate corpus: qualifying ordinals 121–200 from the same archive, with unchanged filters and engine budgets. The first 120 games are development data for this code. Only the holdout decides its trust status, using precision ≥0.80 and support ≥10; other codes retain their gates. Neither detector evidence nor the reference may call a capture "missed" when its proposed move is the move actually played. The source-depth/reference-label limitations and committed preregistration are documented in [real-game diagnosis](evaluation/real-game-diagnosis.md). `--trust-holdout` records this separate corpus and refuses to overwrite it.

Historical habit credits and pattern awards restore using the bounded history of trust at award, not today's allowlist. Current pattern/training eligibility still uses current trust; withdrawal does not delete or rewrite earned evidence. The preregistered trust holdout result is **78 TP / 15 FP, precision 0.839, support 93** (29 missed reference labels), so **Missed capture is trusted**. Its puzzle practice mapping, pattern and habit eligibility are active. This is engine-derived agreement, not coach validation.


## Train from diagnosed positions

Open **Train** after one or more owned games have generated eligible lessons. **Find a move** shows one diagnosed position at a time. Each lesson says which game it comes from, the opponent and the move you played, with **Open the game** to see that move in Review; the task asks for a better move than yours.

- A lesson is served only with durable player-owned opportunity and study-session context.
- In a small endgame the tables can prove the best result, including when the fifty-move rule lets a player claim a draw. Any move that keeps that result is correct, even if the engine did not suggest it. A move that gives up the result is wrong, even if the engine rated it as good. The feedback says when the endgame tables checked the answer.
- In other positions, an answer is correct if it is one of the good moves found by the engine. An **Allowed checkmate** lesson asks you to prevent mate, not just delay it.
- A verified attempt advances only its matching review schedule and active skill state.
- Lessons have three tries. A wrong move stays on the board with its squares marked until you choose **Try again**; each wrong try shows the next hint. **Show hint** and **Next hint** reveal the next step at any time without spending a try, so you can see the moves before your final try. Hint usage is recorded with each answer; a hinted success keeps half credit. A third wrong answer ends the lesson with its explanation and drawings, and **Show your move** puts that last move back on the board. Critical-moment review uses the same ladder, including for older lessons upgraded on read from their existing source-position analysis (at most one bounded engine fallback per read).
- A correct move is played on the board, together with the engine's reply if the lesson has a line for it. **Show the engine's idea** switches to the explanation's drawings on the starting position, and **Show your move** switches back. On a phone, the feedback and its next step (**Try again** or **Next lesson**) come into view under the board after each move.
- **Skip this lesson** moves on without spending a try; a skipped lesson comes back in a later session. At the end of a session Train counts the lessons you solved, missed and skipped, and offers **Start another session**, **Puzzles** and **Review a game**. A lesson whose three tries were all used outside this session (in an earlier session, or in Train open in another tab) still shows its explanation; the summary lists it separately instead of counting it as missed.
- Opening Explorer missions are checked on the board and not recorded, so they do not change this profile path.
- An empty training screen means Spot64 has no eligible owned lesson for the active player; lessons appear once a played or imported game has been reviewed.

When a saved lesson's explanation is visible, choose **Show evidence** next to a sentence to open the moves that support it. The example starts paused at the checked position. Use **Previous move** and **Next move** to step through it; with reduced motion, these replace automatic play. **Return to lesson** restores your board without changing your answer or spending a try. A checked fact without a line shows its detail beside the sentence, and its **Show evidence** puts the position the fact describes on the board, with no moves to play. A sentence that rests on more than one piece of evidence lists each one under **Show evidence**, for example the mating line and the position before your move; choose one to show its moves or its position on the board. The one that matches the sentence is shown first. Advice is labelled, and **Evidence unavailable** keeps the original words without offering a replay. The source line says whether the wording was built-in or came from a model. Older lessons may say **No wording source was recorded**.

Select **Safe or blunder** to choose between the move you actually played and a good move from the same diagnosed position. Answer with one of the two move buttons; the board is read-only. Until you answer, the lesson names the game and move number but not the move you played. One answer ends the drill: with two choices, a wrong answer gives the other away. After the answer the buttons are labelled **Your game move** and **The good move**, and the explanation opens. The three-try limit is shared with other training modes. Spot64 offers the drill only when the endgame tables or saved engine analysis can show that your game move was worse. It does not start a new engine search to find a drill. Already-exhausted, retired, unsupported or ambiguous positions are not offered.

Open **Profile** after completing an attempt. **Your skills** says how often each kind of mistake happens in **100 of your own moves**, with the range the true figure most likely lies in, and how many mistakes, moves and games it was counted from, for example "Hanging piece: 3.0 (1.9–4.5), 24 in 800 moves, 20 games". It counts every fully analysed game, also one that gave no lesson: games you imported, pasted, or played in Spot64 without help. Two copies of a game count once, unless you saved it once for each side. Newer games count more, by the date they were played; after 90 days a game counts about a third as much as today's. A game without a date uses the day you added it. A figure needs 3 games and 100 moves, and until then the table says what is missing. A game that can't show whether a mistake happened is left out and named under **How this works**, never counted as zero. **Where … showed up** links to the newest moves behind each figure (for example "Move 22 as White, Bxe5, against arion_6") and opens the game at that move. Skills you have practised, or that showed up only in older games, are named below the counts without a number, including the Famous Games skills (development, sacrifice, king safety, centre control, king attack, outpost, space). Spot64 no longer shows a mastery percentage or a level: the score behind it fell as you played more games, however well you played. Daily Training still uses that score to choose lessons. Profile no longer lists raw evidence records; they stay in the account export.

### What you know

On **Profile**, open an idea under **What you know** to see its results separately: mistakes per 100 moves in your games, first tries at lessons from your games, and first tries at new puzzles. Part of an idea has its own line. Evidence shared by several ideas is named without a figure.

Only the first checked lesson answer or finished puzzle run counts. A hint, a wrong lesson answer or a wrong move in a puzzle means it was not solved at the first try. Each lesson or puzzle figure needs five results. Newer results count more. Famous Games answers are not included. **Good moves** shows checked moves from your games, says when they show only a part of the idea, and opens them in Review. Ideas with no evidence are listed at the end.

### FSRS review scheduling

Eligible lesson, daily-puzzle and conversion-sparring reviews use FSRS 6.3.3 with timing fuzz disabled. A verified failure is **Again**; a successful answer with recorded hints is **Hard**. An unassisted success is **Easy** only when hints are recorded as zero and solve time is recorded within 30 seconds for lessons/transfer tests or 60 seconds for puzzles; other successes are **Good**. Missing historical hints or time remain unknown, not zero, and cannot earn Easy. Lesson and transfer hints/time are app-reported; puzzle hints/time are server-recorded. Results remain server-verified. Fixed transfer-test timing, award rules and review-mode eligibility do not change.

Upgrading an existing database or restoring a pre-0.11 player archive preserves every schedule's exact due date, last-review time and retirement state without inventing past grades. Current archives retain FSRS state and review observations; progress reset and account deletion clear them only for the selected player. A schema downgrade is refused after FSRS reviews have been recorded to prevent data loss; retain the pre-migration database backup and exported player data for recovery.

### The pattern with its evidence

Today shows recurring diagnoses when there is a pattern to practise; Profile always shows the assessment. Both use the same ranked diagnoses as the weekly summary. A pattern needs retained trusted lessons in at least three distinct owned games with completed analysis and a known playing colour; an unfinished (`*`) result still counts for presence. Opponent moves, invalid lessons, retired lesson schedules and retired skills do not count. Reads do not run an engine or update learning records; later invalidation or retirement removes supporting evidence on the next read.

“Highest observed loss among scored retained moments” means the sum of stored A8 win-probability losses, not all mistakes in your games or a causal explanation of your play. Scored patterns rank before unscored patterns; ties use distinct-game support then diagnosis code. Coverage shows scored occurrences out of all supporting retained occurrences separately from game support. Missing scores are unavailable, never zero. The A3 retention cap (at most five lessons per game) biases this sample: these are descriptive recurring diagnoses, not statistically validated habits, population comparisons, or psychological causes.

Each supporting link opens your owned Review at that move. The pattern supplies its diagnosis template; only Review's existing top-three key moments supply a detailed explanation or retry there. Other supporting moves remain inspectable without expanding that limit. Linked coaches can see the pattern, observed cost and coverage, but receive no student Review or practice actions.

Pattern practice tries available same-code **Your mistakes** retries, then a mapped **Theme** puzzle run as unrated related practice, not diagnosis or mastery evidence. When related supply is unavailable or exhausted, the plain Daily link says **may be unrelated**. It does not select or reorder today's slots, regenerate the set, or extend retry budgets. Failure observations, practice results and capped positive game-move credit remain distinct.

### Before and after practice

On **Profile**, the **Before and after practice** section compares saved online
games around your first completed, server-verified lesson or mapped puzzle attempt
for each currently trusted pattern. Incorrect completed attempts count as training;
starts, abandoned puzzles and client-reported success do not. Resetting learning
removes earlier training anchors and keeps saved games unless you opt to delete
them. New training can compare retained games again. This report does not change
habit awards, ratings or mastery.

Games need a validated, game-specific Lichess or Chess.com Site/Link, a matching
stored PGN mainline and precise **UTCDate + UTCTime** headers. Date-only or local
times are excluded, never replaced with import time. An old game imported after
training still belongs before it. In-app play sessions and duplicate online game
identities are excluded. Periods use the PGN start time; a game starting exactly
at training is excluded as an ambiguous boundary.

Each side needs **three finished, fully analysed games**, each with **at least
20 of your moves**. The report joins uncapped saved candidate evidence to the
actual move reviews, source/reached positions and saved analyses, and counts one
trusted primary diagnosis per game/ply/code. Opponent moves and the five-retained-
lesson cap do not enter these counts. Candidates use the existing >150cp fast-pass
threshold; absence outside that threshold is not measured. Unsupported, missing or
incompletely joined candidate evidence excludes that game for that pattern, not a
zero-occurrence denominator. A fully scored game with no threshold candidates can
contribute zero occurrences.

Until you practise a recurring pattern, this section is one line. When Profile has a
**Recurring pattern** for you, the line links to it, where you can select **Practise this pattern**; until a mistake repeats in your games, it says so without a link. Once you have practised a pattern,
it shows the progress towards the required games on each side, for example
"Before: 3 of 3 games · After: 1 of 3 games". It does not show a rate until both
sides have enough games.

Qualifying comparisons show how often the pattern appears before and after per
**100 of your moves**, for example "21 → 5 times per 100 moves", with two bars.
**How this is counted** holds the first practice date, raw counts, exclusion
coverage and **95% Wilson intervals** on the same scale. Wilson assumes
independent moves, while moves within games are correlated. This is descriptive
association, **not evidence that training caused a change**, permanent mastery or
improved chess strength. Mapped puzzle themes are related recognition practice.
Once a pattern is practised, use **Refresh** under **How this is counted** to reload this section, or **Try again** if loading failed; other
Profile panels remain usable.

In **Settings → Share with a coach**, **Download for your coach** explicitly saves one local
`spot64-coach-packet.zip` for a human coach. In the desktop app, choose a new `.zip` filename in the save dialog;
existing files are not overwritten. The packet contains only `summary.md` and
`evidence.pgn`, not a personal archive. The summary preserves this report's
coverage, denominators, raw counts, insufficient-sample status, Wilson intervals
and descriptive caveat. The PGN
contains the exact trusted primary occurrences included in each pattern's
before/after samples, including sparse samples; excluded games and patterns
without a verified training anchor add no positions. A zero-occurrence sample
needs no PGN entry. No analysis or remote upload is started.

Open the PGN with a chess viewer supporting **FEN / SetUp** positions. Each entry
starts at its full source position and shows only the recorded owner move,
annotated with the trusted pattern, not generated advice. The summary's **E**
references locate PGN entries; **G** references identify games within this packet,
with source ply indices to distinguish positions. Original names, online links,
game metadata and credentials are omitted. Sharing the ZIP deliberately exposes
those chess positions, training times and pattern statistics. Save it only where
you intend to share it. A failed download can be retried without leaving Settings.

## Study the foundations

Open **Foundations** from **Train** or **Library**. Each unit shows the ideas it teaches and which earlier units build toward it. Start anywhere: earlier units are advice, not requirements. The first time you open the path, and again when an update brings a new version of it, Spot64 checks its positions with the engine on your computer. That can take a few minutes; the screen shows how many are done, and pages and checkpoints open when all are. If a mistake keeps appearing in your games, the path may suggest a related unit. **Profile** links to that same unit beside your recurring pattern.

Read the introduction, play the guided example, then start the checkpoint when its positions are ready. There are no hints in a checkpoint, and your first move in each position counts. After each move you can see the accepted answers and, when available, the engine’s reply. If you leave, **Resume checkpoint** takes you to the next unanswered position.

If you don’t pass, use the practice links and try again from the date shown. A retry uses different positions. When none are left, you can still practise the unit. **Save the path file** saves a copy of the lessons and positions, not your progress. The copy includes every checkpoint position with its answers, so don't read those before you take a checkpoint. It cannot be added under **Community lesson packs**.

## Daily goals and tracked pattern evidence

Profile shows a one-line **Daily goal** (today's solves against the goal and the day streak), default **three**, on the
server's UTC calendar; Today shows the full **Your daily goal** panel once there is solve history, a streak or a changed goal. On Profile, **Edit goal** opens **Puzzles and lessons to solve each day**, which accepts a positive whole number;
**Save goal** schedules every edit for the next UTC day. Today's goal and
past day goals do not change. Today's panel also shows **Practice available**: unplayed daily puzzles, lesson
retries and whether extra puzzle modes are available. This is not a promise that
every retry will qualify: a prior attempt or repeated source can exclude it. Short
or exhausted supply never silently lowers the goal, grants a solve or buys a streak.
The panel refreshes at the server's UTC reset and when returning to a visible tab.
On Today, use **Refresh daily goal and progress** after practice to fetch current server evidence.

A puzzle counts only after a terminal, server-unhinted success with its matching
persisted attempt. A legal alternative checkmate on the final solution move counts
too; earlier solution moves must still match. A lesson counts only when it is your
visible, trusted,
non-retired `persisted_opportunity`, the server grades the opportunity's **first
recorded attempt** as successful, and that attempt reports zero hints. An earlier
wrong or hinted attempt disqualifies a later retry for this goal, even if the retry
is correct. Lesson hint usage is **app-reported**; lesson answers and hint data are
available to the app. This is not server-proven independent lesson solving and
cannot establish absence of external assistance. Existing hinted skill-credit
rules are unchanged.

The same puzzle or canonical source position (EPD, without move counters) counts
at most once across modes in a UTC day. Replaying an already credited result does
not create another credit. Wrong answers, starts, time spent, hint requests,
foreign or exhausted sources, ungraded attempts, transfer practice and opening
attempts do not qualify. A puzzle reserved yesterday but finished today counts
on the **server completion day's UTC date**, not the slot date, browser date or PGN
date. This habit record grants **no mastery, puzzle-rating or other rating bonus**.

The calendar-day streak is separate from Puzzles' consecutive **solve streak**.
Today stays **in progress until the displayed UTC reset boundary**, including after
reaching its goal. A missed day breaks the calendar streak only after that day
ends. Stored day goals, qualifying source keys and point-in-time trust-at-award
snapshots make
historical met days immutable. Later source withdrawal or retirement is annotated
in the day history, but does not un-meet a day or break its historical streak.
Game and player deletion are exceptions: evidence removed by deletion no longer contributes to the player's history.
Later review backfills do not rewrite a snapshot's original grading loss or create
new historical credit.

Habit evidence uses versioned policy **`habit-v1`** with a persisted effective timestamp (cutover). Results before cutover receive no retroactive credit. Player archives preserve policy/version/cutover, scheduled goals, daily source/trust snapshots, targets, practice/window references, invalidity reasons and awards. Each award keeps exactly five ordered game/analysis-job references with their server timestamps, plus any separate analysis barrier that released the award. Restore validates that saved evidence against the archive; it does not reconstruct a new window from today's game ordering. Lesson and pattern evidence may describe the position reached after the played move; restore checks its exact connection to the owned source move and stored analyses without rewriting the evidence or replaying rewards. Missing or inconsistent award evidence is rejected. Restore rejects repeated game, position, engine-analysis, analysis-job, lesson-opportunity, lesson-attempt and evidence IDs before writing, even without positive-move credits. Restore uses the archived cutover, not the destination's migration time, and never replays rewards or recalculates Elo. Keep both a player archive and a stopped-server database copy before migration or rollback; retain legitimate learning and rating history rather than trying to subtract habit rewards.

### Track a pattern without claiming a cure

On a qualifying recurring-pattern card, choose **Track practice target**. The server
saves the pattern and tracking start; a different top-ranked pattern never switches
that target. Previously tracked patterns remain visible with their saved support,
coverage and position links. Tracking begins with **three qualifying,
first-recorded-attempt, same-code lesson successes at distinct source EPDs across
at least two games**, all after tracking starts. App-reported zero hints remain a
limitation. Theme runs, Beta priors and related puzzle activity cannot substitute;
too few eligible retries means **insufficient evidence**, not completion.

After the third success, the window considers five subsequent games in server
`Game.created_at`/id order. Only owned Spot64 play-session games with a known owner
colour, terminal win/draw/loss result, completed analysis, every owner move scored,
and at least **20 owner moves** qualify. Imported games and their self-reported PGN
dates do not count. Any visible retained target diagnosis **or uncapped non-retired
ProfileObservation** restarts the window; capped-out or verification-dropped
diagnoses still reset it. An earlier owned active or nonterminal play session
pauses the chronological scan, even before it reaches 20 owner moves; later
completed games cannot silently replace it. The target identifies the unfinished
game with **Resume or resign this game**. Finish or resign it, then let analysis
complete; a completed game below 20 owner moves is excluded. The award
is minted in the analysis-completion transaction that resolves the last required
evidence, including an earlier pending game. If that game contains a recurrence,
the window restarts after it and five already-analysed clean games can qualify in
that same transaction. Incomplete or partially scored evidence never earns an
award. A page read or refresh never mints it.

The card says **Pattern practice target met**, separately from **not observed in
the last five eligible games**. Inspect its practice count, game count, window
coverage and saved evidence. The award's five-game evidence remains the same after
export and restore. Absence is bounded by the chosen games and the
**>150cp fast-pass diagnosis swing threshold**; smaller or undetected errors can
remain. It is not a permanent cure, cleared weakness, strength estimate, causal
improvement result or mastery measurement.

Reading Today/Profile only projects current evidence and invalidity; it does not
persist invalidation, grade practice or mint awards. **Refresh tracked evidence**
is an explicit authenticated write that saves any current invalidity reason; the
next target write does so too. Withdrawn pattern evidence marks current status
invalid, while the award remains labelled historical and met calendar days stay
unchanged. These records belong to the player and are covered by owned
export/restore/deletion; shared catalogs are not removed with a player.

## Use coach mode

Coach mode is an explicit practice option, not an always-on analysis engine.

1. Enable **Coach Mode** before starting a game.
2. Make a clear tactical error, such as leaving a piece en prise.
3. When the server completes an eligible diagnosis within interactive capacity, Spot64 returns an interruption with an owned lesson and study session.
4. Complete the lesson on the board. The resulting attempt is verified and recorded exactly as for Daily Training.

An arbitrary mistake does not guarantee an interruption. Ordinary play, independent calculation, and completed-game review do not use the coach interruption path.

### Optional local explanation wording

In **Settings → Explanations**, choose **Look for a language model on this computer** (it looks for Ollama), select an installed local model, and confirm before enabling it. Spot64 does not download models or connect to a cloud provider from this setting. Detection lists the models at `127.0.0.1:11434` without sending chess evidence. The section names the wording in use, for example "Explanations are worded by gemma4:12b-mlx on this computer, in the Coach voice" or "Explanations use the built-in wording", and confirms each change beside the button you chose.

For lessons, the local model chooses and orders sentences that Spot64 has checked. It cannot add its own claims. Without a local model, or without a GPU that can run one, Spot64 uses its built-in wording.

Once a model has worded some of your lessons, the section also shows how often its wording passed Spot64's checks, for example "ollama/gemma4:12b-mlx worded 18 of the 25 lesson explanations it tried (72%, likely between 52% and 86%)", and why the rest used the built-in wording: the wording failed a check, the model took too long, or the model could not be reached. A lesson too long to send to the model, even after Spot64 leaves out its least important facts, uses the built-in wording and is listed apart, for example "2 lessons were too long to send to it and used the built-in wording"; it does not count as tried. Each model is counted on its own; the one in use is listed first. Spot64 shows a rate only from 20 tried explanations; before that it shows the counts. The counts come from your saved lessons in Spot64's database and are not sent anywhere. Lessons saved before Spot64 recorded where their wording came from are not counted. On a server whose operator chose the model, the section shows the same counts for your lessons.

To see the counts for every player from the command line, run `uv run spot64-cli narrator stats` (add `--player ID` for one player, or `--json`). It reads the database that `SPOT64_DATABASE_URL` names without changing your saved data; SQLite may leave its `-wal` and `-shm` files beside the database.

#### The recommended narrator model

The recommended model is **gemma-4-E4B-it at Q3_K_M** (`spot64-narrator-gemma4-e4b-q3km:latest` in Ollama). It needs about 3 GB of GPU memory (2.96–3.13 GiB measured at Spot64's 4,096-token context on an RTX 5090). Spot64 budgets 4 GiB, so a GPU with 6 GB or more usually has room. It does not run on the CPU. The download is 3.8 GiB. Its weights are licensed Apache-2.0 under the [Gemma 4 licence](https://ai.google.dev/gemma/docs/gemma_4_license); Spot64 does not ship them.

Install it once, with [Ollama](https://ollama.com/download) installed and running. From a source checkout:

```sh
uv run spot64-cli narrator install
```

The command checks that Ollama is installed and answers at `127.0.0.1:11434`, and that an NVIDIA GPU has 4 GiB free (it reads `nvidia-smi`). It then downloads the pinned file, checks its SHA-256, and registers it with `ollama create`. If a check fails, it says what to do and installs nothing. On a GPU that `nvidia-smi` can't read (Apple silicon, AMD), add `--skip-gpu-check` once you have checked that 4 GiB is free. `--dir` chooses the download folder (default `$SPOT64_DATA_DIR/narrator`, else `data/narrator`); `--keep-gguf` keeps the file after Ollama has copied it.

Without a source checkout (the desktop app), do the same steps by hand:

1. Download `gemma-4-E4B-it-Q3_K_M.gguf` from <https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/bfc15c382204943c3a8fff0c750b94ae2364d7a3/gemma-4-E4B-it-Q3_K_M.gguf>.
2. Check that its SHA-256 is `0980898d0e7d9c75cea05141bf4010393312101ef6cf5b31f8197e0de18655f4`: `sha256sum` on Linux, `shasum -a 256` on macOS, `Get-FileHash` in Windows PowerShell. Delete the file if it differs.
3. In the same folder, save the [Modelfile](../benchmarks/narrator/modelfiles/gemma4-e4b-q3km.Modelfile) as `narrator.Modelfile`, with `@GGUF@` replaced by `./gemma-4-E4B-it-Q3_K_M.gguf`, `@NUM_CTX@` by `4096` and `@NUM_PREDICT@` by `2048`.
4. Run `ollama create spot64-narrator-gemma4-e4b-q3km -f narrator.Modelfile` in that folder.

Then choose **Look for a language model on this computer** in **Settings → Explanations**. Settings preselects the recommended model when it is installed, unless you already enabled another model; your saved choice stays until you change it. Spot64 turns the model’s thinking mode off (`think: false`) on every request. The model was measured with Ollama 0.40.18. If `ollama create` fails on an older Ollama, update Ollama and try again.

When enabled, Spot64 sends checked lesson sentences and facts for other new explanations to the selected local service. For Analysis Board and Game Review explanations, Spot64 checks the model's claims against the evidence before showing them. Ollama is a separate process and can log or forward what it receives. Enable this setting only if you trust the service. Missing, slow or rejected replies use the built-in wording. Coach mode keeps its short response budget, so a cold or slow model falls back without delaying the move beyond that budget.

Before you turn on the language model, you can choose an **Explanation voice**:

| Voice | Tone |
|---|---|
| Coach (default) | calm and encouraging |
| Terse | few words, no filler |
| Playful | light and cheerful |

The voice guides which checked sentences the local model chooses for a lesson and whether it adds an opener. It also sets the tone of local-model wording in Analysis Board and Game Review. The same chess facts and checks apply to every voice. To change the voice, choose **Look for a language model on this computer** again, choose the voice, tick the agreement again and select **Use this language model**. While a model is in use, the agreement and **Use this language model** only switch to a different model or voice. An operator sets the voice with `voice` in the `[llm]` table of the configuration file.

**Use built-in wording** turns it off; that prevents new evidence requests from being dispatched; requests already dispatched cannot be recalled, and saved explanations do not change. The choice belongs to the current player on this installation. Resetting learning keeps it, exporting/restoring an account does not transfer it, and deleting the account removes it. In an operator-run installation with explicit explanation configuration, the operator's choice takes precedence.

## Import a puzzle catalog

Whoever runs the Spot64 server must import puzzles before players can practise them; in a browser, **Settings → Puzzle library** shows how many are installed and folds these commands under **For whoever runs your Spot64 server**. Nothing downloads at startup.
Use the application's database environment (`SPOT64_DATABASE_URL`) for these commands:

```sh
uv run spot64-cli puzzles import /path/to/lichess_db_puzzle.csv.zst --json
# Or explicitly download the complete database, then import it:
uv run spot64-cli puzzles import --download --json
# In an already running local Docker container:
docker exec <container> spot64-cli puzzles import --download --json
```

In the desktop app, choose **Download puzzles** in Puzzles or **Settings → Puzzle library**.
It downloads the complete Lichess CC0 database (roughly 310 MB, changing over time)
and retains up to 50,000 puzzles with the default filters below. The four phases
are **Download → Read → Import → Save**, with byte or puzzle counts, a progress bar
when a total is known, and download speed and time remaining. A server without a
length shows bytes and speed rather than a made-up total.

**Choose a file…** instead opens a native picker for a local `.csv.zst` file;
keep it compressed. One job runs at a time. The sidebar shows its status when
you leave the screen. Cancel, quit or failure before the catalog is saved leaves
it unchanged. Once it is saved, Cancel has no effect and a quit keeps the new
puzzles. The temporary download is removed when the import ends, which can be a
moment after you press **Cancel**; the next start removes one left by a quit. Success
deletes the downloaded file and offers **Start puzzles**. If the puzzles were saved
but cleanup failed, the app reports the import as successful and asks you to restart
Spot64. A selected local file is never deleted. There are no app filter
controls. Browser/container users keep using the CLI commands above; the
desktop import endpoints are not exposed there.

Import progress is pushed from the server and remains visible in the sidebar across navigation. A disconnected stream or too many concurrent listeners does not stop the import. While an import is running or cancelling, select **Reconnect to import progress** after a stream error to see the latest state without starting another import or sending another cancellation. Reloading also reads the current job state.

`--download` saves the **entire** compressed Lichess CC0 database before importing any rows. Its size changes over time; this is not a small filtered download. Allow space for
the complete file and a temporary replacement when downloading again. Interrupted downloads
do not replace a previously saved file. The default destination is
`lichess_db_puzzle.csv.zst` beside the SQLite database (or `./data` for other databases);
`SPOT64_DATA_DIR` or `--data-dir /path` overrides that directory. `--output filename.csv.zst`
changes the name (an absolute path overrides the directory), and `--url URL` changes the
download source. Download-only options cannot be combined with a local input path.

Progress goes to stderr, so `--json` output on stdout stays one JSON document. On a terminal one line per phase updates in place: connecting, downloading (MB done of the total, percent, speed and time left; only MB and speed when the server sends no length), reading a local file, and importing (puzzles kept of the limit and rows read). When stderr is piped or redirected, plain lines appear at most once every five seconds. `--quiet` turns progress off. Ctrl-C stops the command and removes the partial download.

Import streams CSV by header through the pinned BSD-licensed `zstandard` library; it does not
load the whole dataset into memory. Defaults select the first **50,000 qualifying unique
puzzles in file order**: rating **600–1800 inclusive**, rating deviation **≤100**,
popularity **≥80**, and plays **≥100**. Explicit overrides are `--limit`, `--min-rating`,
`--max-rating`, `--max-rating-deviation`, `--min-popularity`, and `--min-plays`.
An underfilled import reports its actual count and never relaxes these filters.

The text summary (or `--json`) includes filters, rows read, accepted/inserted/existing counts,
`metadata_changed`, and skipped counts by reason. It also records the complete compressed
file's own SHA256, byte size, local path, source URL and HTTP ETag/Last-Modified when supplied.
For a local file the unavailable URL/HTTP fields are explicitly null. The operator-computed
checksum supports reproducibility; it is **not upstream authentication**.

Reimport the saved file with the same filters to leave the catalog unchanged: qualifying
already-present puzzles count toward the cap, so reruns do not append another 50,000.
Duplicate ids do not consume the cap. Identity is PuzzleId plus the original FEN and complete
UCI Moves (including the opponent's setup); changed FEN/Moves are skipped as conflicts.
Changed rating/themes and other metadata are refreshed and counted as `metadata_changed`,
without replacing the immutable lesson, original provenance, import order or player runs.
The first UCI move is applied as setup; the remaining legal continuation becomes a
source-verified external lesson, not an engine diagnosis or a theme-mastery update.

## Practise imported puzzles

Open **Puzzles** after importing a catalog: in the desktop app with the buttons
above, otherwise with the commands above. First-time players use the same display-name
onboarding as other screens. With an empty catalog, the desktop app shows **Download puzzles** and
**Choose a file…**; a browser says that puzzles come with the desktop app, links to its download,
and offers **Check for puzzles** and **Practise mistakes from your games**. When a mode has no
puzzles left, the screen says so and offers **Check for puzzles**. It never downloads a
catalog by itself.

The board starts after the opponent's setup move, with your solving side facing you. The board marks the opponent's last move (the setup move, then each reply), and the panel names it, for example "White moved the knight from e4 to g5." While a puzzle is open the mode choice is hidden; the panel names the mode, such as **Theme puzzle · Fork**.
Play the complete source continuation, including choosing the exact promotion piece; a legal alternative checkmate is also accepted.
After each accepted move the server plays the next opponent move automatically. A legal move outside the source continuation stays on the board, with marked squares and **Try again** to return to the puzzle position; on a phone this feedback scrolls into view under the board. A move that is not the solution is not necessarily a bad chess move. There are **three wrong submissions total per scored run**, not three per turn; only the server changes this count.

**Show hint** reveals the next of three levels without spending a wrong attempt. Asking for a hint while a wrong move is shown returns the board to the puzzle position, where the hint marks are.
Previously requested hints remain visible for that turn, including after reload.
The third hint shows the candidate move and any reasons. Select **Show solution line** to see the remaining moves. Hints reset on the
next solving turn. These hints come from the imported puzzle, not the live game's
engine-hint endpoint.

**Explain this move** analyzes the attempted move and offers legal step-through replies with board annotations. The engine can identify a mistake, a playable alternative or an inconclusive result. During an active scored round, requesting the full explanation counts as assistance, like the final hint. Engine unavailability is reported explicitly rather than replaced with an invented explanation.

Reloading or returning to Puzzles resumes the active server-owned run, including across UTC midnight; no solution line or progress is saved in browser storage. Solved rounds show **Puzzle solved** beside the final board, with the rating change for a rated puzzle (for example "Puzzle rating 1200 → 1216 (+16)"). A Solve streak that ends shows **Streak over** with the length it reached and offers **Start a new streak**. After solving or using all three scored attempts, choose **Review solution**, **Practise again** for unlimited local retries, or **Next puzzle**. Review and practice retries do not change the recorded rating, streak or mastery result.
**Abandon puzzle** ends the run without a content attempt. For Daily it closes
the slot and loses rating when it is a rated first exposure; other modes are unrated.

If another tab changes the run, the screen loads the conflict response's current
state without replaying your action. Other request failures do not spend attempts
locally: choose **Retry** to reload canonical state before acting again. Puzzle
mutations require a connection; they are not queued for offline submission.

### Daily selection and separate puzzle rating

When puzzle practice is available or there is recorded puzzle progress, Today shows your separate Spot64 puzzle rating, provisional status, daily progress
and overdue review count without starting a run. **Start puzzles** opens Puzzles; **Continue puzzles** appears only while a run is active. Puzzles shows the server's reason
and selection range. A stable set contains at most **10 puzzles per UTC day**,
targeting **4 due reviews, 5 related to weaknesses and 1 exploration**. Available
candidates can change the actual mix or leave a short set; the server reports it.
New puzzles start within ±200 of your puzzle rating, explicitly widening to ±400
and then the catalog when necessary. Refresh, Start and Next cannot regenerate
the set, skip an active run or duplicate slots. Complete days reset at UTC midnight;
an existing active run always resumes before current-day practice.

The rating starts at **1200**, with **K=32**, and remains provisional until **20
rated puzzles**. For player rating R and the item's rating snapshotted when the
daily set is created: `E = 1 / (1 + 10^((item_rating - R) / 400))`, then
`R' = R + 32 * (S - E)`. Precision is stored; only display is rounded.
First exposure is committed when its daily-slot run starts. Completing it without
any requested hints gives S=1; hinted completion, failure or abandonment gives
S=0. Wrong moves are allowed within the three-submission limit. Hints do not spend
wrong attempts, but prevent an independent rated win even after changing turns.
Due reviews, repeated puzzles and pre-existing legacy runs are unrated; historical
practice is not replayed into the rating.

Daily failed or assisted completions schedule spaced reviews. Independently solving a
Daily review retires it; independent first solves do not enter the review queue.
Abandonment, legacy runs and mode runs do not schedule reviews. Theme relationships are
versioned heuristics (`puzzle-theme-heuristic-v1`), not diagnoses or mastery;
the reverse hangingPiece relationship is not measured prevention of hanging pieces.
Unknown themes can still appear in reviews or exploration.

Imported Lichess CC0 puzzles are **source verified**: their continuation is legal,
not engine recognition of move quality. The `puzzle-elo-v1` practice rating is
not chess/FIDE strength or evidence of improvement and never changes playing
strength priors or theme mastery.

### Theme, Your mistakes and Solve streak

Opening Puzzles resumes an active run, but never starts a new rated Daily puzzle
automatically. Choose a mode beside **Daily**, then **Start**. Finish or abandon
any active puzzle before switching; reload resumes it first. **Theme** uses the
catalog's actual source tags.
Theme and **Solve streak** choose unseen, never-attempted puzzles nearest your current
puzzle rating, widening from ±200 to ±400 and then the catalog, without difficulty
escalation. The app reports when eligible supply is exhausted. Starting either mode
first reserves today's Daily set and excludes its unclosed puzzles; it never rerolls
Daily membership.

These mode runs are **unrated** and never create, update or retire spaced reviews.
Solves and failures still record ordinary content attempts. A puzzle used in a mode
permanently stops being a rated first exposure or an unseen weakness/exploration
candidate. This consumes future Daily supply and can cause earlier widening or a
shorter Daily set. Today's reservations protect only today's unclosed slots.

**Solve streak** is untimed. Only finished runs started in that mode count: an
unhinted solve adds one, while a hinted solve, failure or abandonment resets it.
Wrong submissions within the three-attempt run budget are allowed. Daily and Theme
neither add nor reset. Current/best and the last reset reason are derived from saved
finished runs, so reloads and repeated submissions cannot mint streak progress.

**Your mistakes** lists eligible owned, trusted, non-retired game lessons in pages,
with source game/ply and remaining lifetime attempts. Excluded lessons appear only
as reason counts, never hidden diagnosis text. **Start mistake at ply N** rechecks eligibility
and stored analysis and opens the existing lesson retry. It reuses the lifetime
attempt budget, hints and assisted-credit rules; it does not copy a catalog puzzle.
Lesson hints remain app-reported assistance, not externally verifiable proof that
no help was used.

Operators must back up player rating, daily membership, mode/theme bindings, progress
and the historical rating-event ledger together before migrations, restore or deletion. Use the
reviewed deletion dry-run, rollback and audit workflow; retain a recoverable backup
before destructive changes. Restore preserves awards rather than reapplying them.
A rollback must restore a matching database/schema backup, not silently recompute
historical awards under new policy or refreshed catalog ratings.

## Review games and content

In **Key moments**, the same [lesson evidence controls](#train-from-diagnosed-positions) preview the example on the review board, including the list of evidence behind a sentence that rests on more than one piece. **Return to game** restores the move you were reviewing.

- **Review** (Your Games) lists player-owned played and imported games. Every game has an analysis deep link.
- **Review → Analysis Board** distinguishes a game that has not been analysed, an analysis in progress or failed, and an analysed game with per-move review. A move can have a review score without a trusted lesson.
- **Library → Opening Explorer** teaches the curated opening families with board-checked missions (see [Explore an opening](#explore-an-opening)). **Library → Your repertoires** holds your [saved repertoires](#practise-a-repertoire).
- **Library → Famous games** lets you guess the moves of historical games (see [Study a famous game](#study-a-famous-game)). Recording a guess requires the studying player's bearer token; another player cannot submit attempts or change that player's skills.
- **Library → Community lesson packs** adds a lesson pack file that other players share and checks every lesson before you can play it (**Ready**, **Not usable** with the reason, **Checking…**). A course shows its chapters and pages in order: **Read** opens a text page, with still diagrams, previous and next page; **Open** opens a lesson. In a course lesson any of the author's accepted moves is correct, its comment appears after it, and the other accepted moves are listed when the line ends; each page shows what it teaches, what it builds on (with a button to the page of the pack that teaches it), and the licence and credit that apply. An opened page takes the place of the pack list; **Back to lesson packs** returns to it. See [the format, provenance and verification guide](lesson-packs.md). Pack play never changes progress, schedules, skills or diagnosis. **Save pack file**, under **Source and installation**, saves a pack's file exactly as it was added. Exported player archives exclude packs: save each pack file, or keep the original, to add it again after restore.
- **Coach** lists the students who share their progress with you, one row each with their most frequent mistake in their last 20 analysed games, recurring pattern and puzzle rating. Open a student to see their skills, recurring pattern, ratings, before and after practice and evidence records; **Back to all students** (or the browser's Back) returns to the list. **Your coach code** is what a student enters to share with you.

### Share with a coach

In **Settings → Share with a coach**, enter your coach's code (shown under **Your coach code** on their **Coach** page) and select **Share**. Your coach then sees your skills, your recurring pattern, your ratings, before and after practice and your evidence records. They cannot open or replay your games, practise for you or change anything. **Coaches you share with** lists each coach; select **Stop sharing** and confirm to remove one, and they lose access at once.

Sharing works when you and your coach use the same Spot64 server. To share from your own computer instead, use **Download for your coach** in this section and send the ZIP.

Deleting your data ends sharing both ways: your coaches lose access to you, and your students stop sharing with you. When you import your exported archive afterwards, it brings back sharing only where you are the student, so an old archive can never undo a student's **Stop sharing**. A student who restores their own archive keeps sharing with the coaches in it. A coach who deletes their data and imports their own archive comes back with no students: each student who still wants to share enters the coach code again.

### Practise a repertoire

Open **Library → Your repertoires**. Under **Add a repertoire**, paste the lines you play as PGN or choose a PGN file, then select **Add repertoire**; side lines (variations) are kept. Each saved repertoire says how many of its positions you have practised and how many are due ("3 of 6 positions practised, 2 due now"); a position at the end of a line has nothing to practise and is not counted. Select a repertoire to browse its lines, then choose **Practise this position** or **Practise next due** and play the move for the side to move. One of your saved moves advances that position's review schedule; a different legal move counts as a miss, and the position comes back sooner.

With a repertoire selected, choose **Compare with your games** to see where your imported games left its saved lines, most often first, and who played the different move. Games you played against Spot64 are not included. **Practise before …** opens the saved position just before that move.

### Explore an opening

Open **Library → Opening Explorer** and choose a family (Italian Game, Queen's Gambit or Caro-Kann Defense). The board plays its line, turned to the side the opening is for, and the line under the board says where the line ends. The panel says what the opening teaches and lists its missions. Continue with your own moves for both sides: after each move Spot64 checks every mission on the board and says **Mission met.** or **Not yet:** with the mission. **Back to the start of the line** returns to the position where the line ends. Missions are checks only: nothing is recorded, and they do not change your skills. When Spot64 cannot be reached, the page shows the openings from your last visit so you can still play through their lines; missions are not checked until you are connected again, and **Try again** reloads the list.

### Study a famous game

Open **Library → Famous games**. Each study names the game, says what it is about and how many questions it has. A study shows the game's moves up to the question with the last move marked, and asks, for example, "Morphy, White, to move: Which queen move increases pressure on f7…?" Answer by moving on the board (or with the board's move form). You get one try: a right move is played with "Correct."; another move is answered with why it was not the game move (with the explanation when it is a good alternative), and the game move is then played on the board. **Show hint** and **Next hint** give hints first; **Show the move** reveals the answer without a try. Only your first answer to each question (or a reveal) counts towards your skills; studying it again later is practice. **Play on from here** starts a game against the level-1 bot from the position on the board, after the game move: you keep the side the question asked about, and the bot replies first.

### Free analysis and variations

Open **Review → Analysis Board** without selecting an owned game to study a position freely. Enter moves on the board or with **Move (UCI or SAN)**. The board takes the height of the window, with the engine lines and the moves beside it. The engine evaluates the current selected position and shows up to three legal continuations. Scores are always from White's perspective: positive favours White, negative favours Black, and **M** indicates mate. Select any move in an engine line to play the entire prefix through that move, not just its final move. With the keyboard, each engine line is one Tab stop; the left and right arrow keys, **Home** and **End** move along its moves.

The line under the board says where you are and what the engine thinks, in plain words: for example "After 3. Bb5. Black to move. White is slightly better (+0.35)." Under 0.5 pawns either way the position is about equal; up to 1.5 one side is slightly better, up to 3 better, and beyond that winning. A forced mate reads "White can force mate in 2", and an ended game reads, for example, "Checkmate. White wins."

Use **First**, **Previous**, **Next**, **Last**, the board move list or **Variations** to revisit positions. Making a different move keeps the old continuation as a sibling variation; making the same move revisits its existing node. The first continuation remains the main line. The annotation symbols, **Promote**, **Delete** and the move comment are under **Annotate** below the moves; the section stays open or closed as you last left it. The **White win probability** graph appears once two positions have a score. **Download PGN** exports the whole tree, including recursive variations and a custom starting FEN when needed. **Copy FEN** and **Play from here** use the selected position.

The analysis stays while the browser tab or app window is open: leaving the Analysis Board, opening it again or reloading the page brings back the moves, variations, symbols, comments and selected move. Closing the tab ends it, and **Settings → Reset learning progress** clears it. It is kept only in this tab and never sent to the server.

**Load FEN** validates the candidate on the server before replacing the tree; the existing board stays usable in the meantime. A valid position starts a new tree, even if the engine is busy: the board then asks the engine again as it does after a move. The note under the field reminds you that loading replaces the current moves. An invalid FEN, authorization error or network failure leaves the tree intact, and the message shows beside the FEN field. Moving or selecting another position cancels a pending load. Analysis runs in a bounded server search, one position at a time, and the board stays usable while it is evaluating. If the engine is still busy with the previous position, the engine panel says "Waiting for the engine to finish the previous position…" and asks again by itself three times over about four seconds; only then does it say the engine is still busy or unavailable, with the server's reason, and offer **Retry**. An engine that cannot analyse at all is reported at once. Ended positions have no legal continuation; the engine panel says how the game ended. Free analysis does not record live-game hint assistance or award learning progress. Owned-game review and puzzle replay remain read-only.

If your profile asks for more lines than the engine supports, the engine panel
shows both counts and asks you to choose a profile within the limit. Open
**Details** for the engine's name and its advertised limit.

#### Position health

The **Position health** panel shows how the selected position stands on eight evaluation factors, one meter each for both sides, with an overall meter above them. It is on by default; turn it off under **Settings → Sound and position health → Position health panel**, and the choice persists. On the Analysis Board it is one line under the engine and the moves, with the overall reading for White and Black (for example "White good · Black fair"); select **Show factors** to open the meters and a short legend. In game review the columns are You and Opponent, for the side you played (White and Black when your side is unknown).

![The Position health panel on the Analysis Board compares White and Black with labelled, segmented health meters.](../assets/position-health.png)

Every meter compares the two sides: it reads this side's value of its factor minus the opponent's, so a factor both sides hold equally (for example material after even exchanges) reads the same for both.

| Meter | What it compares |
|---|---|
| overall | the factor evaluation's total without the side-to-move bonus: every factor below plus material imbalance and endgame scaling, weighed as Stockfish's classical evaluation weighs them |
| king safety | pawn shelter, pawn storm and the attack on each king |
| material | piece values and piece placement on their squares |
| threats | threats each side's pieces make against the other's |
| piece placement | outposts, rooks on open files, trapped rooks, bishops and pawns on the same colour, king protectors |
| mobility | squares each piece can safely reach |
| pawn structure | isolated, doubled, backward and connected pawns |
| passed pawns | passed pawns, their rank, file and blockade |
| space | safe squares behind the pawn chain in the centre (middlegame only) |


Each meter shows its health three ways: how many of its 12 segments are lit, a word (**good**, **fair** or **low**) and a colour from green to amber to red. A ▲ or ▼ marks a meter that rose or fell by at least 0.05 since the previous position. Screen readers read each meter as, for example, "You king safety: low, falling". While the next position loads, the last reading stays on screen, and "Updating" appears beside the heading if the reply takes longer than 200 ms. When the game is over (checkmate, stalemate, insufficient material or the 75-move rule) the panel says so instead of showing meters: the factors score the pieces left, not the result. A draw that is only claimable (fifty moves, threefold repetition) leaves the meters on, and so does a game that ended by fivefold repetition: repetition is not visible from a single position. **Show details** lists each meter's largest nonzero terms, this side's value minus the opponent's, in pawns; for the overall meter, the factors. A meter with no nonzero term says so.

The panel uses Spot64's factor module, a port of the Stockfish Evaluation Guide (Stockfish's classical, hand-written evaluation). It runs no engine search and calls no language model, so it reads the same whichever engine is configured and with no model set up, and it can differ from the engine's score above it. A position is evaluated in about 3 ms.

Each meter maps its value, in pawns from that side's view, to a health between 0 and 1, linear from the value at which it reads empty to the value at which it reads full. Those bounds are fitted on recorded positions (`HEALTH_SCALE` in `src/spot64/explanations/factor_facts.py`; see [the factor calibration report](evaluation/factor-calibration.md#health-scale)). A health of at least 2/3 reads **good**, below 1/3 **low**. Level positions do not read full on every meter: in the starting position several meters read **fair**, because a side reads full only when it is ahead on that factor. The API is `POST /v1/analysis/position/health` with `fen`, `learner` (`white` or `black`) and optional `previous_fen` for the trend.

#### Explain the engine lines

Below the engine lines, select **Explain lines** to have the current position's top three engine lines explained. When the best line shows a coaching idea, the first claim names the pieces and squares involved and explains what the move achieves. In Morphy–Barnes, Black plays `28...e2`. The rook on e8 protects the pawn from behind as it advances. The engine line carries it through to `30...e1=Q`, where it becomes a queen. Select the claim's line label (for example **Line 1 · e2**) to highlight its moves and preview the position at the end of the evidence; its example controls appear under it ([Watch an example](#watch-an-example)). Select the label again to return. Each other candidate has a board-checked observation, such as a capture, a threat or the outcome of its continuation. The engine panel keeps the complete lines available for replay.

Each claim names its line. Hover over a claim or focus its line label to highlight the moves it cites. Select the line label to keep its moves highlighted even when the pointer passes over another claim. Select it again to clear the highlight. In Game Review, selecting a game move or opening another replay also clears the selection. Numerical scores in the wording use White’s perspective, just like the engine rows. Moving to another position discards the explanation.

Every sentence shows where it comes from. A sentence the engine line proves has **Show evidence**: it opens the fact behind that sentence and an example of just the moves it describes, paused at its start on the board, and **Return to position** (or **Return to game** in Game Review) puts the board back where it was. A sentence that states a fact about the position also has **Show evidence**: it shows that position on the board without moves, with the squares the fact names marked when Spot64 knows them (in Game Review, the piece and the weak square it can use), and the same return button puts the board back. A lead-in such as "Look at the position after the move." is marked **Advice**; it is not an engine finding. A sentence whose proof could not be recovered says **Evidence unavailable** and has no example. Game Review links each sentence of a played or preferred line to that line, replayed from the position before your move. With reduced motion turned on, an evidence example has no **Play example**; step through it with **Previous move** and **Next move**.

Each candidate gets one explanation. Stockfish supplies the line and score, and Spot64 checks the board and writes the chess facts. An optional narrator chooses from wordings offered for that candidate. If its choice is missing or unusable, the board keeps the built-in wording for that entry. The panel identifies the wording source. A model explanation can take tens of seconds; the board stays usable while it runs. Moving to another position discards the running explanation, and the new position shows no explanation until you select **Explain lines** again. Spot64 runs one model explanation at a time for each player: selecting **Explain lines** again stops the model's work on the previous request, and that request, for example in another tab, returns an error saying a newer request replaced it. The explanation uses the same bounded search as the engine lines, so a busy engine returns an error and **Explain lines** can be selected again.

The API is `POST /v1/analysis/position/explanation` with `player_id`, `fen` and optional `multipv` (1 up to the hint MultiPV, default 3), `nodes` (up to the hint node budget) and `depth`; a larger budget is rejected with 422, an ended position with 409. Explanations cover standard chess only: a request with any other `variant` is rejected with 422.

### Chess variants on the Analysis Board

Pick a **Variant** above the Analysis Board (crazyhouse, three-check, atomic, antichess, king of the hill, horde or racing kings) and select **Open … board**. The Standard board keeps its moves while a variant board is open; a variant board starts from the variant's start position each time it is opened. The server applies the variant's rules: the board offers only its legal moves, shows whose move it is, check, and how the game ended. Crazyhouse shows each side's **Pieces in hand**: select a piece, then a square, to drop it, or type the drop as UCI (`N@f3`). Three-check shows how many checks each side still needs. Enter moves on the board or with **Move (UCI)**; a move from an earlier position replaces the moves after it. While the next position loads, the board takes no move. **Read board position** lists every occupied square and **Legal moves and notation help** lists the legal moves in UCI, drops included, so the board can be used without seeing it.

Engine lines need an engine that plays the variant, such as Fairy-Stockfish (see `docs/engines.md`, "Chess variants"). With another engine the board still works, and the engine panel says which engine the variant needs and where to set it up, without a **Retry** that could not help. Explanations, diagnosis, lessons, puzzles and bot play cover standard chess only. An imported variant game is saved to Your Games, labelled with its variant and "not analysed".

### Move-by-move game review

Select one of your scored moves and choose **Explain my move**. Both lines start just before your move. **You played** shows your move and how the engine would continue. **The engine preferred** shows its first choice when that differs. Each branch can show its own coaching idea. In Morphy–Barnes, the shorter saved line shows Black’s pawn reaching e2 with the rook behind it. Review points out that e1 is empty and the pawn is one move from promotion. You can see how far that line goes by replaying it. Open **Show moves on the board** under either explanation and select a move to see it on the board, or choose **Before your move** to compare the starting position. Each explanation also has example controls ([Watch an example](#watch-an-example)); **Return to game** puts the game position back.

On both **Explain my move** and **Analysis Board → Explain lines**, the voice you choose in **Settings → Explanations** can change how a verified idea is worded. In Blackburne–Wilson, Black plays `19...Bxd1`. White can then check on e6. Here is how the same line reads in three voices.

| Voice | Explanation |
| --- | --- |
| Terse | White’s queen on e5 reaches the light square e6 with 20. Qe6+ and checks the king on g8. |
| Playful | Where can White’s queen on e5 get in? Try the light square e6. With 20. Qe6+, it checks the king on g8. |
| Built-in | With 20. Qe6+, White’s queen moves from e5 to the light square e6 and checks the king on g8. |

All three explain why the square is weak. “After that move, no black pawn guards e6, and none can reach a square that guards it just by moving straight ahead.” You can replay both moves in every version. If the model is unavailable or its wording fails the check, Spot64 uses the built-in version.

In **Settings → Moves and notation**, choose **Notation** for a running move list or **Score sheet** for side-by-side moves. Use **Notation size** to change the text size. In Game Review, a star marks a key moment. Read its explanation in **Key moments**.

The board, move list, probability graph and key-moment markers share one selection. Use **Previous** and **Next** to step through the game, including the starting and final positions. On desktop, **First** and **Last** jump to either end. With a keyboard, press **Home** to return to the starting position. **Play from here** starts a new game from the selected position. **Copy FEN** and **Download PGN** export the selected position or replay. The graph always shows White's win probability, even when you played Black. Missing scores appear as gaps and hollow points, not 50% or zero loss.

Spot64 scores only your stored owner-colour moves. Let `p_before` and `p_after` be the fast-pass win probabilities for the side to move before and after your move. The side to move switches, so your loss is:

`L = clamp(p_before - (1 - p_after), 0, 1)`

The Spot64 bands are **Sound** for `L ≤ 0.08`, **Inaccuracy** for `0.08 < L ≤ 0.15`, **Mistake** for `0.15 < L ≤ 0.30`, and **Blunder** above `0.30`. Missing either score makes an owner move **Unscored**, not sound. Opponent moves are labelled separately and never enter your accuracy.

**Spot64 accuracy** is `100 * (1 - mean(L))` over scored owner moves only. It is unavailable when no owner move is scored. Read it beside **Coverage** (scored owner moves / all owner moves) and the Sound, Inaccuracy, Mistake, Blunder and Unscored counts; these counts cover your moves, not your opponent's. Older games with unknown owner colour remain explicit: no inferred colour, owner bands, accuracy or learning attribution.

These are coarse **10,000-node fast-pass** estimates, not Elo estimates or a validated measure of improvement. Deeper lesson searches do not replace the fast-pass accuracy inputs. When local endgame tables cover the positions before and after a move, the move panel shows **Exact**: what the player making the move could achieve before and after it, such as **Exact: winning → drawn**. The tables show when a draw needs to be claimed under the fifty-move rule. If the tables show a move gave away the result but the engine rated it sound or only an inaccuracy, or the tables show it kept the result but the engine rated it a mistake or blunder, review explains the difference. The exact result does not change your scores, bands or accuracy. Exact checkmate and automatic draws can still appear at the final position; resigning or claiming a draw does not overwrite the engine score.

When the local tables do not cover a move whose positions have at most seven pieces and no castling rights, the move panel offers **Look up the exact result online**. Only that button sends the positions to a public endgame table service, one move at a time; the answer shows as **Exact (online)** and is not saved. If the service cannot be reached or holds no result, the panel says so and you can try again.

For an older completed analysis without move-review rows, select **Backfill review scores** explicitly. Merely opening the review never searches the engine. Backfill runs one same-budget review-only pass and writes only review rows and position/analysis provenance: no extra learning writes to evidence, diagnoses, observations, lessons or skill state. The subsequent review read may reverify lessons from stored analysis and create an owned retry study session, without an engine search or new lessons.

Up to three key moments explain one trusted cause each, rather than diagnosing every scored error. **Retry this moment** restores the position before that move and uses the same lesson attempt endpoint and three-step hint ladder as Daily Training. The displayed attempts used/remaining are lifetime counts shared with training; reopening a retry does not reset them. Hinted success keeps half credit. Exhausted moments show the explanation and accepted moves, with no further retry.

**Key good moments** separately highlights up to three owner moves with a pure,
legally replayed stored tactical proof, ranked mate first, then material gain and
ply. Imported games qualify. Selecting a highlight loads the actual position
after that move; the existing mistake lessons and retries remain unchanged.
Highlights are display-only: no engine search, skill award, assistance claim or
credit-cap change is made.

A confirmed move allowing mate is never relabelled as a hanging piece, missed direct material threat or missed capture. If **Allowed checkmate** has not cleared its measured trust gate, that move remains scored but the trusted diagnosis pipeline abstains. If it is trusted and selected, the lesson starts before the mistake. Its explanation identifies the threat. **Show continuation** reveals the legally replayed mating line. Ignoring an avoidable existing mate threat qualifies; playing on when mate was already forced does not.

#### Watch an example

Spot64 checks the starting position and game rules before replaying a saved
engine line as evidence. Older explanations can still show built-in wording
when Spot64 cannot trace a line to its original search.

Hints, **Explain my move**, **Explain lines** and lessons with a line show the line as an example beside its words. **Play example** plays it on the board from the position the words describe, one move at a time; **Pause**, **Previous move** and **Next move** stop and step it, and **Replay** starts it again from the beginning. When a move does what the words name, the example stops there: for "Qd4 defends the knight on e5", the queen moves to d4, the example pauses, and rings pulse around the queen and the knight. The line under the controls says it in words ("The queen on d4 now defends the knight on e5."), so the point never depends on colour. Select **Continue** to see the rest. With reduced motion turned on in your system, the rings stay still and the pieces do not glide. On a phone, starting an example brings the board into view and keeps the example's words and controls at the bottom of the screen. An example never changes your game: the board goes back to your position when you return to it.

### Delete games

To remove one saved game, open it in **Review** and choose **Delete game**. To remove several, open **Review → Your games**, select the games individually or select all games shown by the current filter, then choose **Delete selected**. The confirmation identifies the game by title or shows the selected count and date range. Cancel if you want to keep any of them.

Deletion is permanent and all selected games are removed together or none are. Spot64 removes their analyses and analysis jobs, diagnoses, lesson opportunities, game-specific attempts and review schedules, profile observations and pattern evidence. Content also used by remaining games or puzzles is kept. Profile, pattern and strength figures are recalculated without the removed games; deleted games and their lessons no longer appear in Review, Today, Train, Profile or new coach packets.

You can also delete an unfinished game: its active play session and clock end, and Play no longer resumes it. Your account and unrelated games, libraries and puzzle content remain. To remove every saved game along with your learning progress, see [Reset learning progress](#reset-learning-progress).

### Convert the win

Select a winning position in an owned game's review, choose a conversion bot level and select **Convert the win**. Eligibility uses that exact position's stored analysis: at least +300 centipawns from your colour's perspective or a winning mate score, with a legal principal-variation move. A good-moment highlight alone does not qualify. Terminal, unscored and foreign positions cannot start conversion practice. Your original game stays unchanged; the new game preserves the selected FEN, side to move and your owner colour.

Completion displays the server-recorded win, draw or loss and the next FSRS review date. A verified win records **Good**; a draw, loss or resignation records **Again**. Sparring does not collect solve time or hints, so those inputs remain unknown and cannot earn Easy. Retry the same source against the selected bot until converted. Each attempt records a fresh bot seed, although forced replies can remain identical. Restored attempts and observations remain historical and do not replay a review; a new verified completion schedules its own result. These custom-position games do not earn ordinary full-game strength credit.

The review retains the latest result and review date after restart and can resume an unfinished attempt. Imported attempts are explicitly historical, including unfinished attempts that are played to completion after restoration: they never become verified outcomes, create review observations or change the review schedule. Start a new conversion from the source for a verified result. Ordinary continuation from an active conversion creates a separate game, leaving that conversion's board, side and player colour unchanged. Resetting progress clears conversion attempts and schedules while retaining saved source games, reviews and play sessions unless you opt to delete all games; finishing a retained pre-reset session does not recreate deleted learning.

### Profile game insights

Profile's **Accuracy in your games** pools the same probability losses across your moves, rather than averaging
game percentages. Overall, phase, colour and curated opening figures each
show how many of your moves count ("5 of 8" when some could not be scored); tables with no counted moves are left out. Unclassified openings are explicit;
unknown owner colours are excluded. Rows without scored moves say **Not enough moves**, not 0%.
Phase uses the position before the move: the first ten full moves are opening;
after that combined non-pawn, non-king material ≤26 means endgame (Q=9, R=5,
B=N=3), otherwise middlegame.

Time-pressure share is owner moves with a recorded post-move clock ≤30 seconds /
owner moves with a valid clock. Its separate clock coverage is valid-clock /
eligible owner moves in supported real-time TimeControl games (each stage under
24 hours; correspondence, unknown and unlimited controls are excluded).
Stored PGN clocks count only when its initial position and complete mainline
match the game. Clockless or mismatched data is unavailable, never fabricated
zero pressure. Profile reads launch no engines and write no learning records.



## Transfer measurement

Spot64 does not measure at present whether training carries over to positions you have not seen. Earlier versions could add a transfer test to Daily Training once a skill reached the mastery threshold. That test is withdrawn: three of its six positions were lost whatever you played, two were won with every move, and the three about knight forks were almost the same position.

A test you had not answered no longer appears in training. Results you already have stay in your record, your player archive and your training record. The transfer report (`GET /v1/learning/transfer-report`) still shows them and says they are not valid evidence.

No result in Spot64 proves that it improves over-the-board chess performance; that requires real learner studies.

## Data and privacy

**Look up the exact result online** in game review sends the move's positions (no game, player token or progress) to the Lichess endgame table service at `https://tablebase.lichess.ovh` only when you select it; the host also receives normal connection information such as your IP address. **Download five-piece tables** in the desktop app fetches the table files from the same host only when you select it.

Puzzle downloads contact Lichess only after **Download puzzles** is selected. The host receives normal connection information such as your IP address; Spot64 does not send games, player tokens or progress. A desktop app that can update itself checks GitHub Releases ten seconds after launch and every 24 hours when **Automatically check for updates** is on. With it off, it contacts GitHub for updates only when you manually check for updates, download an available update or change channels. **Get Preview builds** selects the Preview feed instead of the Stable feed. These requests carry only normal connection information. Linux `.deb`, read-only or macOS App Translocation installations, and browser and container installs never check for updates.

In **Review → Import games** (also **Library → Import games**, or the button on an empty Review screen), choose **Lichess** or **Chess.com**, enter the public username and a whole-number count from 1 to 50, then select **Import online games**. Spot64 reports new, duplicate and skipped games; **Review** opens each new owned game with analysis already queued. Up to four games are analysed at a time, and the rest wait their turn while the app stays usable; repeated analysis requests for one game wait without delaying other games. Repeating an import does not add duplicate games. PGN paste and its manual side selection remain available below.

Online game import contacts only `https://lichess.org/api/games/user/{username}` or `https://api.chess.com/pub/player/{username}/games/…`, server-side and **only on explicit online form submission**. Opening Import, typing, changing the source or fetching the local player profile does not contact these hosts. The local API receives your selected source, public username and requested count; the selected host receives that username and public-game requests (with the count used to bound retrieval), plus normal connection information such as your IP address. Your Spot64 player token, progress and local games are not sent upstream. Only standard public games are imported: no OAuth, private games or background sync.

The desktop app does not use system proxies or custom certificate authorities; its server clears those environment settings and verifies TLS using the supported default trust configuration. Networks requiring a system proxy or custom CA may therefore prevent online imports.

[Optional local wording](#optional-local-explanation-wording) is off by default. Detecting Ollama sends no chess evidence. Enabling it lets the selected local service receive evidence for new explanations. The service runs separately and can log or forward what it receives.

**Settings → Send feedback** drafts a GitHub issue; Spot64 itself sends nothing.

- **Drafting:** choose a type, enter a summary and optional details, and read the exact preview. The optional version line names your operating system family and whether you use the desktop app or a browser; in the desktop app it also names the Spot64 version. Untick it to leave it out.
- **Opening:** **Open GitHub issue** opens `https://github.com/spot64-chess/spot64/issues/new` in your system browser with that text prefilled. The form accepts plain text only: a summary of up to 100 characters and details of up to 1,500. Text in non-Latin scripts takes more room in the link, so very long details may need shortening. Opening the form sends the drafted text to GitHub inside the link; nothing is published until you submit the form there.
- **Submitting:** this needs a GitHub account and makes the issue public. No games, player data, logs or tokens are attached; only what you type and the optional version line.

All player-reachable game, play-session, position, analysis-job, and lesson-attempt paths are bearer-token owner-authorized. Missing, malformed, ownerless, and non-owned resources use the same not-found response.

### Save and restore your record

**Settings → Save and restore your record** saves two files to your downloads and restores them. Everything happens on your computer.

- **Player archive:** everything of yours, such as games, analyses, lessons, schedules and progress. **Save player archive** writes it. **Restore a player archive…** brings you back when Spot64 no longer has you as a player, for example after its data was lost; then choose **Continue and reload**. If Spot64 still has you, nothing is changed.
- **Training record:** your review schedules and every review, without your games. **Restore a training record…** adds the training that is missing here, for example after you went back to an older copy of your data, and tells you how many records it added, updated and already had. It never counts a review twice.

Only the app or browser that saved a player archive can restore it, because it keeps the access key that proves the archive is yours. Clearing the browser's stored data removes that key. If the archive is of another player whose key this app has, Spot64 asks before it switches to that player; save an archive of the current player first, because restoring it is the way back.

Restoring accepts a player archive of up to 256 MiB and a training record of up to 64 MiB. A larger player archive is still saved in full, with a notice that it cannot be restored as it is. When a file is refused, Spot64 says why and changes nothing. Player archives do not include lesson pack files; save those from **Library → Community lesson packs**. Keep the files private, like your games.

### File formats and the API

A player archive is a named, versioned JSON file (`format: "spot64-player-archive"`, `archive_version` 6) with every record you own, including review histories, schedules and [foundations checkpoint attempts](foundations-path.md#export-and-archive-version-2). [Player archive](player-archive.md) lists its sections, the changes in each version and the compatibility policy; [`schemas/player-archive.schema.json`](../schemas/player-archive.schema.json) describes it.

A training record is a smaller file of its own (`format: "spot64-training-record"`, `format_version` 2): your review schedules, every review, the attempts those reviews come from, transfer tests and study sessions. `GET /v1/players/{player_id}/training-record` exports it with your access token, on your computer only, and `POST` to the same path imports one into a Spot64 that already has you as a player: it adds what is new, skips what is already there, never counts a review twice, and moves a schedule only when the new reviews explain the move. An import that conflicts with your records, names games or lessons this Spot64 does not have, or comes from a newer version is refused and changes nothing. [Training record](training-record.md) lists its sections, the import rules and the compatibility policy; [`schemas/training-record.schema.json`](../schemas/training-record.schema.json) describes it.

The API supports player-scoped export, import, account deletion and [game deletion](#delete-games). An export imports into the same or a later version of Spot64, and every archive written by 0.1.0 or later still imports. A version that finds a newer archive, or a file that is not a player archive, refuses it, asks you to update Spot64 and changes nothing. An archive changed after export, with a field missing, added or of the wrong type, is refused with the name of that field, and changes nothing either. Versions released before this check, such as 0.3.0, import the parts of a newer archive they recognise or report it as malformed records instead. Treat deletion as destructive; existing exports, downloaded coach packets and database backups are separate files and do not change when you delete a game. Use a disposable player and database before testing deletion. Deleting a player ends their coach sharing, and importing their archive brings back sharing only where they are the student: a coach comes back with no students, and each student enters the coach code again ([Share with a coach](#share-with-a-coach)).

The generated API reference at `http://127.0.0.1:8001/docs` documents browser/source request and response schemas; `/openapi.json` is the machine-readable contract. Substitute your chosen browser-server port. The desktop server additionally requires its private per-launch shell token, which must not be copied into logs or shared.

## Manual acceptance walkthrough

1. Start Spot64 with a disposable database.
2. Create a player and play `e2` to `e4`; confirm the opponent reply arrives.
3. Navigate to **Review** and back; confirm the active session resumes.
4. Resign; confirm the game becomes visible in history and completes analysis.
5. Import the hanging-queen PGN above, analyse it, and confirm a diagnosis marker and engine evaluations appear.
6. Complete its Daily Training lesson with an accepted move; confirm **Correct** and recorded success, and that **Profile** names the skill.
7. Start a coach-mode game, make a diagnosed tactical error, complete the interruption, and confirm the profile updates.
8. Run the full local gate:

```sh
scripts/check.sh
```
