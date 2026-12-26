# How Spot64 works

This contributor reference describes how Spot64 runs, grades moves, counts progress and handles saved data. For what to do in the app, use the [player guide](user-guide.md). For implementation boundaries, see [System design](system-design.md).

## Install and start

### Install on your OS

Follow [Get started](getting-started.md) for source, Docker or the desktop app. Desktop installers are attached to each release on [GitHub Releases](https://github.com/spot64-chess/spot64/releases/latest). Desktop CI artifacts are temporary test builds only, not release downloads; a successful pull-request run does not make its artifacts trusted.

Desktop installers bundle Python and four engines, including Stockfish 11 for coaching: fresh installs analyse with Stockfish 18 and play the bot levels with Arasan 26.1 ([engine selection](engines.md#which-engines-an-install-uses)). Win percentages and mistake detection use a provisional scale for Caissa: its centipawns are read as Stockfish’s ([provisional score scale](engines.md#bundled-engines)). The updater verifies separate signatures for the macOS `.app.tar.gz`, Windows `-setup.exe` and Linux `.AppImage` bundles. A `.sig` is not a platform code-signing certificate.

### Desktop first run and data

Closing the window stops the desktop server and engines, and so does **Quit Spot64**. A second launch focuses the existing window. The window keeps its size, place, and whether it was maximised or full screen. Games survive relaunch in `spot64.db` under the OS app-data directory:

- macOS: `~/Library/Application Support/org.spot64.desktop`
- Windows: `%APPDATA%\org.spot64.desktop`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/org.spot64.desktop` (normally `~/.local/share/org.spot64.desktop`)

`logs/server.log`, the database backups and the temporary puzzle downloads live under the same directory. Keep the app's local storage to retain your player token; on Linux it is in the same directory, in `localstorage/`, and on Windows it is in `%LOCALAPPDATA%\org.spot64.desktop\EBWebView`. The shell uses a fixed origin, so a different server port does not sign you out. Data from the older desktop app is not migrated.

The desktop window cannot shrink below 960 logical pixels wide. Navigation stays on the left, including when zooming; bottom navigation is reserved for narrow browser windows. The compact sidebar overlays content rather than resizing the board. Wide windows persist the expanded or collapsed choice.

### Browser and source operation

The development-only `scripts/run.sh` instead uses the API on port 8001 and Vite on 5173.

The one-port source command is `uv run spot64-cli serve` after building the web client. It serves the UI, API and API reference at `http://127.0.0.1:8001`; use `--port PORT` to choose another port and `--no-browser` to suppress browser launch. Docker serves the same application on container port 8001 and keeps its database in `/data/spot64.db`; retain the `/data` volume. Source operation defaults to `database.db` in the working directory unless `SPOT64_DATABASE_URL` is set. Browser identity is tied to the exact browser origin, so changing hostname or port does not carry the stored token across.

Spot64 creates the player once and keeps their key in the browser’s local storage. Use a separate browser profile for a separate player.

### Where things are

The client loads screens on demand and preloads their code after the first screen draws. A failed screen load offers **Reload screen**. Browser installs can cache screen code for offline reuse; an uncached screen needs a connection. Cached code does not make live server operations available offline. See the [UI standard](ui-standard.md#empty-and-loading-states).

## Play a game

### Choose a bot level

Play offers eight server-defined levels from `GET /v1/bots`; Analysis board's play-from-here and Famous games' **Play on from here** default to level 1. The API takes `opponent_config: {"bot_level": "1"}` for Stockfish and optional `player_color` (`white`, `black` or `random`). Omitted colour uses the position's side to move. All eight levels use the same session-seeded MultiPV candidate policy with decreasing error budgets. They are calibrated relative to each other, **not Elo-anchored**, and show no Elo figure. This describes the Stockfish ladder; a fresh desktop or Docker install plays the levels with Arasan at a fixed `UCI_Elo` per level ([engines](engines.md#which-engines-an-install-uses)). Stockfish's native reduced-strength move generator has no seed control, so it is not used for these levels. Maia's rating-based `strength` is unchanged. Stored older Stockfish sessions still resume using their original native skill setting.

A live opponent move and a background analysis use separate engine pools. Analysis beyond the per-player daily admission quota remains queued; it is not silently discarded.

Run `uv run spot64-cli bots calibrate` to play 20 fixed-seed, node-limited games per adjacent level pair, with each opening from both colours. Live play and calibration share the default budget of 1,000 nodes per move. The command independently repeats every game and compares the full move records, then prints the Stockfish version and each higher level's score against the level below; it fails if a repeat differs or any score is below 60%. Repeat the command with the same Stockfish version for identical results. Calibration is a relative engine test, not a human-rating estimate.

### Resuming a game

A tracked-pattern link can open a different unfinished game without replacing the
browser's previously stored game. Return to **Play** without a `session` query to
resume that stored game. Ended or missing session links are consumed automatically
and fall back to the stored game when one exists.

Your accepted move is saved before Spot64 waits for its bot reply. Do not replay an accepted human move or reuse an expired grade.

### Board controls

- **Premove (Play only):** while the bot thinks, drag your next move. It is queued locally, then checked against the bot's reply and submitted only if legal. An illegal premove is discarded. Use **Cancel premove**, Escape inside the board controls, or right-click the board to cancel. Promotion choices appear when the premove becomes legal. Premoves are disabled during coach interruptions, hint previews, offline play or queued-move synchronization, and in puzzles and lessons.
- **Your annotations:** right-drag on any board for a purple arrow; right-click a square for a purple circle. Click the board to clear your drawings. These unnumbered marks stay on your device and are separate from numbered coach/hint arrows; clearing them does not remove server annotations.
- **Move sounds:** Moves, captures, checks and game endings make a quiet sound after your first interaction. Looking back through a line is silent. Turn sounds off in **Settings → Board → Move sounds**, and the movement of the pieces with **Slide pieces** below it. Your choices survive restarts.
- **Replay bar:** Review, Analysis, the Opening Explorer, Your repertoires, Famous games, lesson packs and a puzzle’s solution have the same step buttons and slider under the board. The arrow keys, **Home**, **End** and the wheel over the board do the same.

The board’s **Flip board** control changes the viewing side without changing the position, player colour or legal moves.

### Timed play

Bot turns consume actual thinking time with a bounded visible delay; the bot’s existing playing policy is unchanged.

The server owns balances, increments and flag-fall. A clock reaching zero on screen does not declare the result: the app refreshes the authoritative state. The opponent wins on a flag unless it lacks mating material, in which case the result is a draw. Flag draws use an insufficient-material check, not general position-aware dead-position detection. Reloading, navigating, closing the browser or restarting the server does not reset or pause a deadline. Hints, Candidates, blunder-guard checks and coach interruptions do not pause clocks. A failed connection can leave an already accepted human move awaiting the bot; refresh/resume uses the retained position and clock instead of replaying the move. Timed takebacks are unavailable.

At zero, the single deadline refresh waits for the server's clock transaction to commit; it does not poll for clock status. If that wait exceeds 15 seconds, the board shows a refresh error and offers a retry. Time continues to run while waiting.

Supported archives preserve and validate clock state; importing an active game retains its original deadline, so time spent outside the app still counts. Timed exports declare their timed session IDs alongside the clock rows; an incomplete declared clock set is rejected, while historical static clock settings remain untimed. Resetting learning progress without deleting games preserves the game's clock without restarting it; deleting the game or player removes the clock. Before downgrading a database with retained timed games, use the reviewed pre-migration backup: the downgrade refuses to discard clock state. The [desktop backup policy](#back-up-before-upgrading-or-rolling-back) still applies; source/CLI operators must retain their own pre-migration copy.

**API compatibility:** new `clock_config` requests use numeric integer `initial_seconds` (1–86,400) and `increment_seconds` (0–60), not string values or the old static `time_remaining_ms` key. Timed move and opponent-resume commands carry `expected_clock_version` matching the returned `clock.version`; protected moves also retain their assistance-generation check. Move and opponent-resume commands return their own committed move/status/clock transition; retrieve the full current session with `GET /v1/play-sessions/{id}`. Optional `after_clock_version` waits once, up to five seconds, for an active timed clock version to change; it returns the authoritative snapshot without driving the opponent or changing clock state. Historical archives without an authoritative clock row remain untimed.

### Candidates and blunder guard

Both features require a connection. Their protected moves never enter the offline queue. A changed position or expired verdict requires a fresh check. Candidates and guard verdicts count as full engine assistance before results appear, including after cancellation, reload or takeback. Assisted positions earn no good-move credit, and assisted games do not count toward bot strength. This records in-app assistance, not whether external help was used.

### Hints during play

Live hints are recorded on the server before they are revealed. Any hint step excludes good-move credit for that canonical position, including after reload, takeback or revisiting it with different move counters. Closing the panel does not erase assistance. If the position changes while a hint is being prepared, request a new hint; the stale hint is not disclosed. Standalone FEN study hints remain available without claiming live-game assistance history.

Run `uv run python -m spot64.learning.evaluation.hint_coverage` to report tactical, principle-only and fallback shares of candidate moves over the original 40 recorded real games, without launching an engine. Each reached position uses its deepest available recording (deep source, focused reply, or fast search); at most three tolerance-qualified candidates count per position. Tactical takes precedence when a candidate also has a principle. These shares measure explanatory coverage, not correctness or learning outcomes, and have no pass threshold.

### Position meters during play

**Tools → Position meters** gives a reading without suggesting a move. It shows the same meters as the [position health panel](#position-health), with columns for you and your opponent: king safety, material, threats, piece placement, mobility, pawn structure, passed pawns, space and an overall meter. The meters update after every move, yours and the opponent's, and a ▲ or ▼ marks a meter that rose or fell with the last move. They never show a move, a square to move to or an engine line, and they need no language model or engine search. While you step through earlier positions, the meters keep reading the live position and the panel says so.

By default, reading the meters does not count as taking a hint: hint statistics and good-move credit are unchanged. Turn on **Count the meters as a hint** to count them. Then, with you to move, the server records the position as the first hint level before the meters show, like the first **Hint** press. This excludes good-move credit for that position. A position is counted once, however long the meters stay on screen. If the meters cannot be read, the position is not counted. If the position cannot be counted, its meters stay hidden and the panel says why; you can still move. If you move while the position is being recorded, it stays counted. Counting a position does not clear an open Candidates or blunder guard result: you can still play it. The API is `POST /v1/play-sessions/{session_id}/health-hint` with `player_id` and `fen`.

### Use coach mode

Coach mode is an explicit practice option, not an always-on analysis engine. When the server completes an eligible diagnosis within interactive capacity, Spot64 returns an interruption with an owned lesson and study session. The resulting attempt is verified and recorded exactly as for Daily Training.

An arbitrary mistake does not guarantee an interruption. Ordinary play, independent calculation, and completed-game review do not use the coach interruption path.

## Review games and content

### Import and analyse a PGN

PGN analysis progress arrives through a live authenticated stream. Leaving Import or Review stops its listener without cancelling the saved analysis job. Import reports a disconnected stream or too many open streams; Review reconnects and checks the job's status while it waits. Deleting the player closes their open analysis streams.

For a deterministic manual diagnosis walkthrough, import this game:

```pgn
[Event "Manual diagnostic test"]
[White "Manual Tester"]
[Black "Opponent"]
[Result "0-1"]

1. e4 e5 2. Qh5 Nc6 3. Qxe5+ Nxe5 0-1
```

The analysis identifies the hanging queen as `board_awareness.hanging_piece`. Lesson answers depend on the engine analysis, not a hard-coded move.

### When a mistake says provisional

A mistake or pattern ends in **(provisional)** if the analysis engine has not passed Spot64’s check for that kind of mistake or an old analysis does not identify the engine. See [which engines were checked](engines.md#which-engines-diagnoses-are-measured).

### Measure diagnosis precision offline

Run `uv run python -m spot64.learning.evaluation.real_games` from the repository root. It prints precision, prediction support (TP + FP), true/false positives and missed reference labels for every skill code, without launching Stockfish. `--check`, also run by `scripts/check.sh`, rejects regressions of the frozen trusted-code allowlist: precision must be at least 0.80 with support of at least 10.

Game analysis and coach interruptions show exactly one measured primary cause, with no secondary codes. Only the frozen trusted codes generate these lessons, explanations and diagnosis-derived profile updates. Untrusted detections remain stored evidence; existing skill rows are not deleted. Game lessons without the required real-game fast-proof marker are hidden even when their code is trusted. Patterns, weekly summaries and opening error rates use the same visibility policy. Hidden rows remain stored but reserve neither lesson slots nor source positions. A hanging-piece lesson must replay a legal fast reply that wins its named piece in the target-local exchange, with whole-line profit only a secondary check. Calculation signals remain explicitly unvalidated hypotheses, not claims about where a human stopped thinking. Curated Opening Explorer and famous games use author-assigned teaching codes, not detector diagnoses.

The committed `tests/fixtures/real_games/real_games.pgn` contains the first 40 qualifying games from the January 2013 Lichess CC0 archive: both ratings 600–1600 and at least 20 plies. `recorded.json` records the source URL, published source checksum, selection rule, engine identity and fixed node limits. Reference labels use only the first principal variation from separate **1,000,000-node, MultiPV-4** source and reply searches. The hardened detectors use 10,000-node signals instead. The oracle module does not import evidence composition or detector predicates. For a capture, only consecutive captures on its target square establish the named piece's exchange-local gain; profit elsewhere later in the line cannot justify calling an evenly traded piece hanging. Whole-line material gain is only a secondary check. Each detector is arbitrated separately for measurement, so competitors cannot conceal false positives. This remains an engine-derived operational reference, not independent coach review or proof of rating gains. Calculation is operationalised as material lost only later in a line; development as an engine move developing a home minor while at least three remain home in the first ten moves. These labels do not reveal where a person stopped thinking or prove that an opening choice caused a loss.

To reproduce recordings, download the compressed source named in provenance and run `uv run python scripts/record_diagnosis_reference.py SOURCE.pgn.zst` with Stockfish and `zstd` on PATH. The recorder verifies the published archive SHA256 before streaming decompression. `--augment-before` preserves existing output and records only missing deep source positions.

The preregistered fresh sample comprises the next 80 qualifying games in source order, not a selection of mate examples. The original 40 games are development evidence, not the fresh trust test. **Allowed checkmate** (`threat_processing.allowed_mate`) requires a legal engine mating line in at most three moves after the mistake and a 1,000,000-node source search that does not find an already forced mate against the mover. This source-depth confirmation is the exception to the fast-only detector policy above. The trust threshold is precision ≥0.80 and support ≥10; the fresh sample alone decides promotion, and insufficient support does not trigger more games. See [the implementation and limits](evaluation/allowed-mate.md) and [the measurement report](evaluation/real-game-diagnosis.md).

The trust holdout tests **Missed capture** on a separate corpus: qualifying ordinals 121–200 from the same archive, with unchanged filters and engine budgets. The first 120 games are development data for this code. Only the holdout decides its trust status, using precision ≥0.80 and support ≥10; other codes retain their gates. Neither detector evidence nor the reference may call a capture "missed" when its proposed move is the move actually played. The source-depth/reference-label limitations and committed preregistration are documented in [real-game diagnosis](evaluation/real-game-diagnosis.md). `--trust-holdout` records this separate corpus and refuses to overwrite it.

Historical habit credits and pattern awards restore using the bounded history of trust at award, not today's allowlist. Current pattern/training eligibility still uses current trust; withdrawal does not delete or rewrite earned evidence. The preregistered trust holdout result is **78 TP / 15 FP, precision 0.839, support 93** (29 missed reference labels), so **Missed capture is trusted**. Its puzzle practice mapping, pattern and habit eligibility are active. This is engine-derived agreement, not coach validation.

### Move-by-move game review

On both **Explain my move** and **Analysis board → Explain lines**, the voice you choose in **Settings → Downloads → Local explanations → Configure** can change how a verified idea is worded. In Blackburne–Wilson, Black plays `19...Bxd1`. White can then check on e6. Here is how the same line reads in three voices.

| Voice | Explanation |
| --- | --- |
| Terse | White’s queen on e5 reaches the light square e6 with 20. Qe6+ and checks the king on g8. |
| Playful | Where can White’s queen on e5 get in? Try the light square e6. With 20. Qe6+, it checks the king on g8. |
| Built-in | With 20. Qe6+, White’s queen moves from e5 to the light square e6 and checks the king on g8. |

All three explain why the square is weak. “After that move, no black pawn guards e6, and none can reach a square that guards it just by moving straight ahead.” You can replay both moves in every version. If the model is unavailable or its wording fails the check, Spot64 uses the built-in version.

The board, move list, probability graph and retry markers share one selection. Use **Previous** and **Next** to step through the game, including the starting and final positions. On desktop, **First** and **Last** jump to either end. With a keyboard, press **Home** to return to the starting position. In **Review tools (⋯)**, choose **Play from here** to start a game at the selected position. **Copy position (FEN)** copies it, and **Download game (PGN)** saves the replay. The graph always shows White's win probability, even when you played Black. Missing scores appear as gaps and hollow points, not 50% or zero loss.

Spot64 scores only your stored owner-colour moves. Let `p_before` and `p_after` be the fast-pass win probabilities for the side to move before and after your move. The side to move switches, so your loss is:

`L = clamp(p_before - (1 - p_after), 0, 1)`

In the move list, ?! marks an inaccuracy, ? marks a mistake, and ?? marks a blunder. A move with no score has no grade. Opponent moves do not count towards your accuracy.

The grade follows the winning chance a move gave away: more than 8 points is an **inaccuracy**, more than 15 a **mistake** and more than 30 a **blunder**.

**Accuracy** is 100 minus the average of what your checked moves gave away, so a perfect game scores 100%. It uses only your checked moves. If the score is missing, you see **Accuracy needs more checked moves**. A game that doesn’t say which side you played has no accuracy or mistakes; you can still replay it.

When local endgame tables cover the positions before and after a move, **Exact** shows what the player making it can achieve. For example, **Exact: winning → drawn** means the move lets the opponent draw. The exact result does not change the grade or accuracy.

When the local tables do not cover a move whose positions have at most seven pieces and no castling rights, the move panel offers **Send this move’s positions to look up the result online**. Only that button sends the positions to a public endgame table service, one move at a time; the answer shows as **Exact (online)** and is not saved. If the service cannot be reached or holds no result, the panel says so and you can try again.

### Watch an example

Spot64 checks the starting position and game rules before replaying a saved
engine line as evidence. Older explanations can still show built-in wording
when Spot64 cannot trace a line to its original search.

### Convert the win

Select a winning position, then choose **Review tools (⋯) → Practise this win** and pick a bot level. Eligibility uses that exact position's stored analysis: at least +300 centipawns from your colour's perspective or a winning mate score, with a legal principal-variation move. A good-moment highlight alone does not qualify. Terminal, unscored and foreign positions cannot start win practice. Your original game stays unchanged; the new game preserves the selected FEN, side to move and your owner colour.

Reopen **Practise this win** at the same position to see your latest result. Choose **Continue win practice** to finish a game you started there. Restored practice games do not change your review schedule.

### Free analysis and variations

Open **Review → Analyse a position** to study a position freely. Enter moves on the board or with **Move to play**. The board takes the height of the window, with the engine lines and the moves beside it. The engine evaluates the current selected position and shows up to three legal continuations. Scores are always from White's perspective: positive favours White, negative favours Black, and **M** indicates mate. Select any move in an engine line to play the entire prefix through that move, not just its final move. With the keyboard, each engine line is one Tab stop; the left and right arrow keys, **Home** and **End** move along its moves.

The line under the board says where you are and what the engine thinks, in plain words: for example "After 3. Bb5. Black to move. White is slightly better (+0.35)." Under 0.5 pawns either way the position is about equal; up to 1.5 one side is slightly better, up to 3 better, and beyond that winning. A forced mate reads "White can force mate in 2", and an ended game reads, for example, "Checkmate. White wins."

Use **First**, **Previous**, **Next**, **Last**, the board move list or **Variations** to revisit positions. Making a different move keeps the old continuation as a sibling variation; making the same move revisits its existing node. The first continuation remains the main line. The annotation symbols, **Promote**, **Delete** and the move comment are under **Annotate** below the moves; the section stays open or closed as you last left it. Once two positions have a score, **Analysis tools (⋯) → Show win graph** opens the graph. **Analysis tools (⋯) → Download game (PGN)** exports the whole tree, including variations. **Copy position (FEN)** and **Play from here** use the selected position.

The analysis stays while the browser tab or app window is open: leaving the Analysis board, opening it again or reloading the page brings back the moves, variations, symbols, comments and selected move. Closing the tab ends it, and **Settings → You → Start over** clears it. It is kept only in this tab and never sent to the server.

Open **Analysis tools (⋯) → Load position** to enter a **FEN**. If the position cannot load, your moves stay on the board. If the engine is still busy after trying again, select **Retry**.

If your profile asks for more lines than the engine supports, the engine panel
shows both counts and asks you to choose a profile within the limit. Open
**Details** for the engine's name and its advertised limit.

### Position health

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


Each meter shows how many of its 12 segments are filled and labels the level **good**, **fair** or **low**. A ▲ or ▼ marks a meter that rose or fell by at least 0.05 since the previous position. Screen readers read each meter as, for example, "You king safety: low, falling". While the next position loads, the last reading stays on screen, and "Updating" appears beside the heading if the reply takes longer than 200 ms. When the game is over (checkmate, stalemate, insufficient material or the 75-move rule) the panel says so instead of showing meters: the factors score the pieces left, not the result. A draw that is only claimable (fifty moves, threefold repetition) leaves the meters on, and so does a game that ended by fivefold repetition: repetition is not visible from a single position. **Show details** lists each meter's largest nonzero terms, this side's value minus the opponent's, in pawns; for the overall meter, the factors. A meter with no nonzero term says so.

The panel uses Spot64's factor module, a port of the Stockfish Evaluation Guide (Stockfish's classical, hand-written evaluation). It runs no engine search and calls no language model, so it reads the same whichever engine is configured and with no model set up, and it can differ from the engine's score above it. A position is evaluated in about 3 ms.

Each meter maps its value, in pawns from that side's view, to a health between 0 and 1, linear from the value at which it reads empty to the value at which it reads full. Those bounds are fitted on recorded positions (`HEALTH_SCALE` in `src/spot64/explanations/factor_facts.py`; see [the factor calibration report](evaluation/factor-calibration.md#health-scale)). A health of at least 2/3 reads **good**, below 1/3 **low**. Level positions do not read full on every meter: in the starting position several meters read **fair**, because a side reads full only when it is ahead on that factor. The API is `POST /v1/analysis/position/health` with `fen`, `learner` (`white` or `black`) and optional `previous_fen` for the trend.

### Explain the engine lines

Below the engine lines, select **Explain lines** to have the current position's top three engine lines explained. When the best line shows a coaching idea, the first claim names the pieces and squares involved and explains what the move achieves. In Morphy–Barnes, Black plays `28...e2`. The rook on e8 protects the pawn from behind as it advances. The engine line carries it through to `30...e1=Q`, where it becomes a queen. Select the claim's line label (for example **Line 1 · e2**) to highlight its moves and preview the position at the end of the evidence; its example controls appear under it ([Watch an example](#watch-an-example)). Select the label again to return. Each other candidate has a board-checked observation, such as a capture, a threat or the outcome of its continuation. The engine panel keeps the complete lines available for replay.

Each claim names its line. Hover over a claim or focus its line label to highlight the moves it cites. Select the line label to keep its moves highlighted even when the pointer passes over another claim. Select it again to clear the highlight. In Game Review, selecting a game move or opening another replay also clears the selection. Numerical scores in the wording use White’s perspective, just like the engine rows. Moving to another position discards the explanation.

**Show on the board** opens an example at the position the sentence describes. Squares named in a fact may be marked on the board even when there are no moves to play. Choose **Return to position** in Analysis or **Return to game** in Review to put the board back. A sentence without **Show on the board** has no example to play. With reduced motion on, use **Previous move** and **Next move** to step through it.

Each line gets one explanation. **Written by your local model** appears when your model supplied the wording. **Some lines are written by your local model** appears when some use the built-in wording. You can keep moving while an explanation is prepared. Moving to another position clears it.

The API is `POST /v1/analysis/position/explanation` with `player_id`, `fen` and optional `multipv` (1 up to the hint MultiPV, default 3), `nodes` (up to the hint node budget) and `depth`; a larger budget is rejected with 422, an ended position with 409. Explanations cover standard chess only: a request with any other `variant` is rejected with 422.

### Chess variants on the Analysis board

Engine lines need an engine that plays the variant, such as Fairy-Stockfish. You can still play through the game without engine lines. Imported variant games appear in Your Games.

### Delete games

Deletion is permanent and all selected games are removed together or none are. Spot64 removes their analyses and analysis jobs, diagnoses, lesson opportunities, game-specific attempts and review schedules, profile observations and pattern evidence. Content also used by remaining games or puzzles is kept. Profile, pattern and strength figures are recalculated without the removed games; deleted games and their lessons no longer appear in Review, Today, Train, Profile or new coach packets.

You can also delete an unfinished game: its active play session and clock end, and Play no longer resumes it. Your account and unrelated games, libraries and puzzle content remain. To remove every saved game along with your learning progress, see [Reset learning progress](#reset-learning-progress).

## Train from diagnosed positions

### Lesson grading

- A lesson is served only with durable player-owned opportunity and study-session context.
- In a small endgame the tables can prove the best result, including when the fifty-move rule lets a player claim a draw. Any move that keeps that result is correct, even if the engine did not suggest it. A move that gives up the result is wrong, even if the engine rated it as good. The feedback says when the endgame tables checked the answer.
- In other positions, a good move found by the engine is correct. A lesson about allowing checkmate asks you to prevent mate, not just delay it.
- A verified attempt advances only its matching review schedule and active skill state.

- Opening Explorer missions are checked on the board and not recorded, so they do not change this profile path.

Lesson hint usage is app-reported; a recorded unhinted answer does not prove independent solving.

### Safe or blunder

Select **Safe or blunder** to choose between the move you actually played and a good move from the same diagnosed position. Answer with one of the two move buttons; the board is read-only. Until you answer, the lesson names the game and move number but not the move you played. One answer ends the drill: with two choices, a wrong answer gives the other away. After the answer the buttons are labelled **Your game move** and **The good move**, and the explanation opens. The three-try limit is shared with other training modes. Spot64 offers the drill only when the endgame tables or saved engine analysis can show that your game move was worse. It does not start a new engine search to find a drill. Already-exhausted, retired, unsupported or ambiguous positions are not offered.

### FSRS review scheduling

Eligible lesson, daily-puzzle and conversion-sparring reviews use FSRS 6.3.3 with timing fuzz disabled. A verified failure is **Again**; a successful answer with recorded hints is **Hard**. An unassisted success is **Easy** only when hints are recorded as zero and solve time is recorded within 30 seconds for lessons/transfer tests or 60 seconds for puzzles; other successes are **Good**. Missing historical hints or time remain unknown, not zero, and cannot earn Easy. Lesson and transfer hints/time are app-reported; puzzle hints/time are server-recorded. Results remain server-verified. Fixed transfer-test timing, award rules and review-mode eligibility do not change.

Upgrading an existing database or restoring a pre-0.11 player archive preserves every schedule's exact due date, last-review time and retirement state without inventing past grades. Current archives retain FSRS state and review observations; progress reset and account deletion clear them only for the selected player. A schema downgrade is refused after FSRS reviews have been recorded to prevent data loss; retain the pre-migration database backup and exported player data for recovery.

### Study the foundations

On first open and when a new version ships, Spot64 checks the path’s positions with the local engine. Pages and checkpoints open when all positions are ready. The file saved by **Save the path file** contains all positions and answers, not the player’s progress, and the built-in path ID cannot be reimported as a community lesson pack. See [Foundations path](foundations-path.md) for the checkpoint selection, grading, state and archive rules.

### Transfer measurement

Spot64 does not measure at present whether training carries over to positions you have not seen. Earlier versions could add a transfer test to Daily Training once a skill reached the mastery threshold. That test is withdrawn: three of its six positions were lost whatever you played, two were won with every move, and the three about knight forks were almost the same position.

A test you had not answered no longer appears in training. Results you already have stay in your record, your player archive and your training record. The transfer report (`GET /v1/learning/transfer-report`) still shows them and says they are not valid evidence.

No result in Spot64 proves that it improves over-the-board chess performance; that requires real learner studies.

## Practise imported puzzles

### Puzzle attempts

The board starts after the opponent's setup move, with your solving side facing you. The board marks the opponent’s last move.
Play the complete source continuation, including choosing the exact promotion piece; a legal alternative checkmate is also accepted.
After each correct move, the opponent replies automatically. A wrong move stays marked on the board. Choose **Try again** to return to the puzzle position. **Last try.** appears when you have one try left.

**Hint** reveals the next of three levels without spending a wrong attempt. Asking for a hint while a wrong move is shown returns the board to the puzzle position, where the hint marks are.
Previously requested hints remain visible for that turn, including after reload.
The third hint shows the candidate move and any reasons. Select **Show solution line** to see the remaining moves. Hints reset on the
next solving turn. These hints come from the imported puzzle, not the live game's
engine-hint endpoint.

Choose **Explain this move** to see a reply and whether your move also works. In a rated puzzle, this counts as using a hint.

If another tab changes the run, the screen loads the conflict response's current
state without replaying your action. Other request failures do not spend attempts
locally: choose **Retry** to reload canonical state before acting again. Puzzle
mutations require a connection; they are not queued for offline submission.

### Daily selection and separate puzzle rating

**Solve** on **Today** opens Puzzles when a daily puzzle is available or a run is active. A stable set contains at most 10 puzzles per UTC day,
targeting 4 due reviews, 5 related to weaknesses and 1 exploration. Available
candidates can change the mix or leave a shorter set.
New puzzles start within ±200 of your puzzle rating, explicitly widening to ±400
and then the catalog when necessary. Refresh, Start and Next cannot regenerate
the set, skip an active run or duplicate slots. Complete days reset at UTC midnight;
an existing active run always resumes before current-day practice.

The rating starts at 1200, with K=32, and remains provisional until 20
rated puzzles. For player rating R and the item's rating snapshotted when the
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

Imported Lichess CC0 puzzles are checked for legal moves, not for whether each move is best.
The `puzzle-elo-v1` practice rating is
not chess/FIDE strength or evidence of improvement and never changes playing
strength priors or theme mastery.

### Themes, Your mistakes and Streak

Themes and Streak choose unseen, never-attempted puzzles nearest your current
puzzle rating, widening from ±200 to ±400 and then the catalog, without difficulty
escalation. The app reports when eligible supply is exhausted. Starting either mode
first reserves today's Daily set and excludes its unclosed puzzles; it never rerolls
Daily membership.

These mode runs are unrated and never create, update or retire spaced reviews.
Solves and failures still record ordinary content attempts. A puzzle used in a mode
permanently stops being a rated first exposure or an unseen weakness/exploration
candidate. This consumes future Daily supply and can cause earlier widening or a
shorter Daily set. Today's reservations protect only today's unclosed slots.

A streak is untimed. Only finished runs started in that mode count: an
unhinted solve adds one, while a hinted solve, failure or abandonment resets it.
Wrong submissions within the three-attempt run budget are allowed. Daily and Theme
neither add nor reset. Current/best and the last reset reason are derived from saved
finished runs, so reloads and repeated submissions cannot mint streak progress.

Operators must back up player rating, daily membership, mode/theme bindings, progress
and the historical rating-event ledger together before migrations, restore or deletion. Use the
reviewed deletion dry-run, rollback and audit workflow; retain a recoverable backup
before destructive changes. Restore preserves awards rather than reapplying them.
A rollback must restore a matching database/schema backup, not silently recompute
historical awards under new policy or refreshed catalog ratings.

## Library

For saved opening lines, [System design](system-design.md) covers repertoire scheduling and [System overview](system-overview.md) covers the comparison with imported games. For community content, see the [lesson-pack formats, verification and licensing](lesson-packs.md). Player archives do not include the pack files.

## Read your progress

### Game insights

**Accuracy in your games** pools the same probability losses across your moves, rather than averaging game percentages. Select **Phase**, **Colour** or **Opening** to change the grouping. Each supported figure shows how many of your moves count. Unclassified openings are explicit; unknown owner colours are excluded. A figure without enough games does not show a zero.
Phase uses the position before the move: the first ten full moves are opening;
after that combined non-pawn, non-king material ≤26 means endgame (Q=9, R=5,
B=N=3), otherwise middlegame.

Time-pressure share is owner moves with a recorded post-move clock ≤30 seconds /
owner moves with a valid clock. Its separate clock coverage is valid-clock /
eligible owner moves in supported real-time TimeControl games (each stage under
24 hours; correspondence, unknown and unlimited controls are excluded).
Stored PGN clocks count only when its initial position and complete mainline
match the game. Clockless or mismatched data is unavailable, never fabricated
zero pressure. Opening **Your progress** launches no engines and writes no learning records.

Bot results count finished games from the normal starting position, without coach mode or recorded help. Coach shows ratings for students who share their progress.

### Your skills and What you know

Open **Your progress → More progress → Your skills** to see how often each mistake happens in 100 of your own moves, with a likely range and the number of moves and games counted. **Where … showed up** opens the game at that move. Skills you have practised or seen in older games appear below the counts without a number.

In **Your progress → More progress → What you know**, open an idea to see its results: mistakes per 100 moves in your games, first tries at lessons from your games, and first tries at new puzzles. Part of an idea has its own line. Evidence shared by several ideas shows how many puzzles it comes from, without a figure.

**Good moves** shows checked moves from your games and opens them in Review. **Ideas to practise** lists ideas with no results of their own yet, also when they share some with another idea.

See [System design](system-design.md) for how these figures use saved searches and verified results.

### The pattern with its evidence

**Your progress** shows your most frequent recurring mistake. Open **More progress** to see the moves. A pattern needs trusted lessons in at least three of your analysed games, including unfinished games. Opponent moves, invalid lessons, retired lesson schedules and retired skills do not count.

**See the cost of these moves** adds up the winning chances the scored moves lost, and says how many of the moves have a score. It is a description of a few of your moves, not of every mistake in your games: Spot64 keeps at most five lessons a game.

Each supporting link opens your owned Review at that move. The pattern supplies its diagnosis template; the moves in **Your mistakes** have an explanation and may offer **Retry**. Other supporting moves remain inspectable without expanding that limit. Linked coaches can see the pattern, observed cost and coverage, but receive no student Review or practice actions.

Pattern practice opens an available same-code **Your mistakes** retry, or picks a related theme for you. **Start theme** begins unrated practice, not a diagnosis or mastery result. If no related puzzle is available, **Daily puzzles — may be unrelated** opens the Daily board, which may be unrelated. This does not reorder today's slots, regenerate the set, or extend retry budgets. Failure observations, practice results and capped positive game-move credit remain distinct.

### Before and after practice

In **Your progress → More progress**, **Before and after practice** compares saved online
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

Qualifying comparisons show how often the pattern appears before and after per
**100 of your moves**, for example "21 → 5 times per 100 moves", with two bars.
**See the games counted** shows the number of games and moves on each side.
A lower rate does not prove that practice caused the change.
Use **Refresh** there to reload this section, or **Try again** if loading failed.

### Daily goals and tracked pattern evidence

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

The calendar-day streak is separate from **Streak** in Puzzles.
A missed day breaks the calendar streak only after that day ends. Stored day
goals, qualifying source keys and point-in-time trust-at-award
snapshots make
historical met days immutable. Later source withdrawal or retirement is annotated
in the day history, but does not un-meet a day or break its historical streak.
Game and player deletion are exceptions: evidence removed by deletion no longer contributes to the player's history.
Later review backfills do not rewrite a snapshot's original grading loss or create
new historical credit.

Habit evidence uses versioned policy **`habit-v1`** with a persisted effective timestamp (cutover). Results before cutover receive no retroactive credit. Player archives preserve policy/version/cutover, scheduled goals, daily source/trust snapshots, targets, practice/window references, invalidity reasons and awards. Each award keeps exactly five ordered game/analysis-job references with their server timestamps, plus any separate analysis barrier that released the award. Restore validates that saved evidence against the archive; it does not reconstruct a new window from today's game ordering. Lesson and pattern evidence may describe the position reached after the played move; restore checks its exact connection to the owned source move and stored analyses without rewriting the evidence or replaying rewards. Missing or inconsistent award evidence is rejected. Restore rejects repeated game, position, engine-analysis, analysis-job, lesson-opportunity, lesson-attempt and evidence IDs before writing, even without positive-move credits. Restore uses the archived cutover, not the destination's migration time, and never replays rewards or recalculates Elo. Keep both a player archive and a stopped-server database copy before migration or rollback; retain legitimate learning and rating history rather than trying to subtract habit rewards.

### Track a pattern without claiming a cure

On a qualifying recurring-pattern card, choose **Track my progress on …**. The server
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

The card says **Practice goal reached** when the mistake is not found in the five games counted.

Opening **Your progress** only shows the current record; it does not
persist invalidation, grade practice or mint awards. **Refresh progress for …**
is an explicit authenticated write that saves any current invalidity reason; the
next target write does so too. Withdrawn pattern evidence marks current status
invalid, while the award remains labelled historical and met calendar days stay
unchanged. These records belong to the player and are covered by owned
export/restore/deletion; shared catalogs are not removed with a player.

## Settings

### Board appearance

For board standards, artwork credits and software licences, open **Settings → About → Licences → Read licences and board standards**. See the [licence manifest](licence-manifest.md) and [third-party notices](../THIRD_PARTY_NOTICES.md) for the terms applying to bundled and optional content.

### Import a puzzle catalog

In a browser, **Settings → Downloads → Puzzle library** shows how many puzzles are installed. To add puzzles to a browser installation, run one of these commands with the application's database environment (`SPOT64_DATABASE_URL`):

```sh
uv run spot64-cli puzzles import /path/to/lichess_db_puzzle.csv.zst --json
# Or explicitly download the complete database, then import it:
uv run spot64-cli puzzles import --download --json
# In an already running local Docker container:
docker exec <container> spot64-cli puzzles import --download --json
```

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

### Endgame tables

Spot64 includes tables for positions with up to four pieces. The optional five-piece download is 934 MiB. Removing it does not remove the included tables. Resetting learning progress or deleting player data does not remove the download. Drills graded with the five-piece tables pause until the tables are available again.

If you use Spot64 in a browser, whoever runs it can [place the files in the data folder](endgame-tables.md#install-and-remove-the-five-piece-set). Spot64 checks the files before using them.

See [Endgame tables](endgame-tables.md) for the verification, fifty-move rule, download and lookup contracts.

### Updates

**Automatically check for updates** is on by default. The app checks ten seconds after launch and every 24 hours while it stays open, but downloads nothing until the player chooses **Update**. Turn the box off to check only when you choose **Check for updates**, use the application menu or change the update channel. You must always explicitly choose **Restart to update**, which stops the local server before installation and relaunch.

**Get Preview builds** is off by default. Stable builds are tested on every platform before release, usually every few weeks. Preview brings the newest features, usually every day or two. Your data is backed up before every update. Changing this choice checks the selected channel immediately. When you switch back to Stable, Spot64 stays on your installed Preview version until a newer Stable release is available. Both checkboxes are saved across launches.

Where it can update itself, the app contacts **GitHub Releases** (`github.com/spot64-chess/spot64`, with GitHub's release-asset download hosts) to check for and download updates. These requests disclose normal network metadata such as your IP address; they do not upload your games or database. Updates must pass signature verification against the app's compiled-in public key.

Before a newer desktop version can run database migrations, the server creates a consistent SQLite copy in the data directory's `backups/` folder, retaining the newest three. First launch records the version without a backup. If a required backup fails, startup stops rather than migrating unprotected data. There is no automatic application-bundle rollback: reinstall an earlier trusted release if a new app cannot start, and keep the database backups safe.

### Optional local explanation wording

In **Settings → Downloads → Local explanations → Configure**, choose **Look for a language model on this computer** (it looks for Ollama), select an installed local model, and confirm before enabling it. Spot64 does not download models or connect to a cloud provider from this setting. Detection lists the models at `127.0.0.1:11434` without sending chess evidence. The section names the wording in use, for example "Explanations are worded by gemma4:12b-mlx on this computer, in the Coach voice" or "Explanations use the built-in wording", and confirms each change beside the button you chose.

For lessons, the local model chooses and orders sentences that Spot64 has checked. It cannot add its own claims. Without a local model, or without a GPU that can run one, Spot64 uses its built-in wording.

Once a model has worded some of your lessons, the section also shows how often its wording passed Spot64's checks, for example "ollama/gemma4:12b-mlx worded 18 of the 25 lesson explanations it tried (72%, likely between 52% and 86%)", and why the rest used the built-in wording: the wording failed a check, the model took too long, or the model could not be reached. A lesson too long to send to the model, even after Spot64 leaves out its least important facts, uses the built-in wording and is listed apart, for example "2 lessons were too long to send to it and used the built-in wording"; it does not count as tried. Each model is counted on its own; the one in use is listed first. Spot64 shows a rate only from 20 tried explanations; before that it shows the counts. The counts come from your saved lessons in Spot64's database and are not sent anywhere. Lessons saved before Spot64 recorded where their wording came from are not counted. On a server whose operator chose the model, the section shows the same counts for your lessons.

To see the counts for every player from the command line, run `uv run spot64-cli narrator stats` (add `--player ID` for one player, or `--json`). It reads the database that `SPOT64_DATABASE_URL` names without changing your saved data; SQLite may leave its `-wal` and `-shm` files beside the database.

When enabled, Spot64 sends checked lesson sentences and facts for other new explanations to the selected local service. For Analysis board and Game Review explanations, Spot64 checks the model's claims against the evidence before showing them. Ollama is a separate process and can log or forward what it receives. Enable this setting only if you trust the service. Missing, slow or rejected replies use the built-in wording. Coach mode keeps its short response budget, so a cold or slow model falls back without delaying the move beyond that budget.

Before you turn on the language model, you can choose an **Explanation voice**:

| Voice | Tone |
|---|---|
| Coach (default) | calm and encouraging |
| Terse | few words, no filler |
| Playful | light and cheerful |

The voice guides which checked sentences the local model chooses for a lesson and whether it adds an opener. It also sets the tone of local-model wording in Analysis board and Game Review. The same chess facts and checks apply to every voice. To change the voice, choose **Look for a language model on this computer** again, choose the voice, tick the agreement again and select **Use this language model**. While a model is in use, the agreement and **Use this language model** only switch to a different model or voice. An operator sets the voice with `voice` in the `[llm]` table of the configuration file.

**Use built-in wording** turns it off; that prevents new evidence requests from being dispatched; requests already dispatched cannot be recalled, and saved explanations do not change. The choice belongs to the current player on this installation. Resetting learning keeps it, exporting/restoring an account does not transfer it, and deleting the account removes it. In an operator-run installation with explicit explanation configuration, the operator's choice takes precedence.

### The recommended narrator model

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

Then choose **Look for a language model on this computer** in **Settings → Downloads → Local explanations → Configure**. Settings preselects the recommended model when it is installed, unless you already enabled another model; your saved choice stays until you change it. Spot64 turns the model’s thinking mode off (`think: false`) on every request. The model was measured with Ollama 0.40.18. If `ollama create` fails on an older Ollama, update Ollama and try again.

### Share with a coach

Sharing works when you and your coach use the same Spot64 server. To share from your own computer instead, use **Download for your coach** in this section and send the ZIP.

Deleting your data ends sharing both ways: your coaches lose access to you, and your students stop sharing with you. When you import your exported archive afterwards, it brings back sharing only where you are the student, so an old archive can never undo a student's **Stop sharing**. A student who restores their own archive keeps sharing with the coaches in it. A coach who deletes their data and imports their own archive comes back with no students: each student who still wants to share enters the coach code again.

From **Settings → You → Share with a coach**, **Download for your coach** explicitly saves one local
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

## Keyboard, touch and screen readers

The shared board reports the selected review or preview position without disclosing unrevealed hints, puzzle solutions or engine recommendations. Entering an illegal or ambiguous move does not spend a server attempt. Promotion without a UCI piece suffix opens the board picker. Move input is unavailable during opponent turns, pending requests, promotion and read-only replay or previews. Lesson hints, feedback and marked squares have text equivalents; an Import retry returns focus to its **Review** button when closed.

These controls cover Play, Review, Analysis board, Train, Puzzles, Opening Explorer, Your repertoires and Famous games. Today, Library, Import, Your progress and Coach use the same navigation, labels, focus and responsive shell. At narrow widths or zoom, controls and text reflow rather than requiring horizontal scrolling in the document or main area; the two-dimensional board fits its container. Reduced-motion preference disables decorative animation and transitions.

**Acceptance limits:** WCAG 2.2 AA is the target across shipped routes, not a certification. The human macOS Safari/VoiceOver position, move, promotion, hint, review and puzzle pass is **pending owner observation**. Keyboard/role-name and emulated touch/reflow checks do not substitute for that pass or establish support for every screen reader, real iPhone or browser. Record actual OS/Safari/VoiceOver versions and results before treating assistive-technology acceptance as complete; no unavailable AT results are claimed.

See the [player controls](user-guide.md#keyboard-touch-and-screen-readers) and the [UI standard’s automatic checks](ui-standard.md#automatic-checks).

## Data and privacy

**Send this move’s positions to look up the result online** in game review sends the move's positions (no game, player token or progress) to the Lichess endgame table service at `https://tablebase.lichess.ovh` only when you select it; the host also receives normal connection information such as your IP address. **Download five-piece tables** in the desktop app fetches the table files from the same host only when you select it.

Puzzle downloads contact Lichess only after **Download puzzles** is selected. The host receives normal connection information such as your IP address; Spot64 does not send games, player tokens or progress. A desktop app that can update itself checks GitHub Releases ten seconds after launch and every 24 hours when **Automatically check for updates** is on. With it off, it contacts GitHub for updates only when you manually check for updates, download an available update or change channels. **Get Preview builds** selects the Preview feed instead of the Stable feed. These requests carry only normal connection information. Linux `.deb`, read-only or macOS App Translocation installations, and browser and container installs never check for updates.

Online game import contacts only `https://lichess.org/api/games/user/{username}` or `https://api.chess.com/pub/player/{username}/games/…`, server-side and **only on explicit online form submission**. Opening Import, typing, changing the source or fetching the local player profile does not contact these hosts. The local API receives your selected source, public username and requested count; the selected host receives that username and public-game requests (with the count used to bound retrieval), plus normal connection information such as your IP address. Your Spot64 player token, progress and local games are not sent upstream. Only standard public games are imported: no OAuth, private games or background sync.

The desktop app does not use system proxies or custom certificate authorities; its server clears those environment settings and verifies TLS using the supported default trust configuration. Networks requiring a system proxy or custom CA may therefore prevent online imports.

[Optional local wording](#optional-local-explanation-wording) is off by default. Detecting Ollama sends no chess evidence. Enabling it lets the selected local service receive evidence for new explanations. The service runs separately and can log or forward what it receives.

**Settings → About → Send feedback** drafts a GitHub issue; Spot64 itself sends nothing.

- **Drafting:** choose a type, enter a summary and optional details, and read the exact preview. The optional version line names your operating system family and whether you use the desktop app or a browser; in the desktop app it also names the Spot64 version. Untick it to leave it out.
- **Opening:** **Open GitHub issue** opens `https://github.com/spot64-chess/spot64/issues/new` in your system browser with that text prefilled. The form accepts plain text only: a summary of up to 100 characters and details of up to 1,500. Text in non-Latin scripts takes more room in the link, so very long details may need shortening. Opening the form sends the drafted text to GitHub inside the link; nothing is published until you submit the form there.
- **Submitting:** this needs a GitHub account and makes the issue public. No games, player data, logs or tokens are attached; only what you type and the optional version line.

All player-reachable game, play-session, position, analysis-job, and lesson-attempt paths are bearer-token owner-authorized. Missing, malformed, ownerless, and non-owned resources use the same not-found response.

### Save and restore your record

- **Player archive:** everything of yours, such as games, analyses, lessons, schedules and progress. **Save player archive** writes it. **Restore a player archive…** brings you back when Spot64 no longer has you as a player, for example after its data was lost; then choose **Continue and reload**. If Spot64 still has you, nothing is changed.
- **Training record:** your review schedules and every review, without your games. **Restore a training record…** adds the training that is missing here, for example after you went back to an older copy of your data, and tells you how many records it added, updated and already had. It never counts a review twice.

Only the app or browser that saved a player archive can restore it, because it keeps the access key that proves the archive is yours. Clearing the browser's stored data removes that key. If the archive is of another player whose key this app has, Spot64 asks before it switches to that player; save an archive of the current player first, because restoring it is the way back.

Restoring accepts a player archive of up to 256 MiB and a training record of up to 64 MiB. A larger player archive is still saved in full, with a notice that it cannot be restored as it is. When a file is refused, Spot64 says why and changes nothing. Player archives do not include lesson pack files; save those from **Train → Library → Community lesson packs**. Keep the files private, like your games.

### File formats and the API

A player archive is a named, versioned JSON file (`format: "spot64-player-archive"`, `archive_version` 6) with every record you own, including review histories, schedules and [foundations checkpoint attempts](foundations-path.md#export-and-archive-version-2). [Player archive](player-archive.md) lists its sections, the changes in each version and the compatibility policy; [`schemas/player-archive.schema.json`](../schemas/player-archive.schema.json) describes it.

A training record is a smaller file of its own (`format: "spot64-training-record"`, `format_version` 2): your review schedules, every review, the attempts those reviews come from, transfer tests and study sessions. `GET /v1/players/{player_id}/training-record` exports it with your access token, on your computer only, and `POST` to the same path imports one into a Spot64 that already has you as a player: it adds what is new, skips what is already there, never counts a review twice, and moves a schedule only when the new reviews explain the move. An import that conflicts with your records, names games or lessons this Spot64 does not have, or comes from a newer version is refused and changes nothing. [Training record](training-record.md) lists its sections, the import rules and the compatibility policy; [`schemas/training-record.schema.json`](../schemas/training-record.schema.json) describes it.

The API supports player-scoped export, import, account deletion and [game deletion](#delete-games). An export imports into the same or a later version of Spot64, and every archive written by 0.1.0 or later still imports. A version that finds a newer archive, or a file that is not a player archive, refuses it, asks you to update Spot64 and changes nothing. An archive changed after export, with a field missing, added or of the wrong type, is refused with the name of that field, and changes nothing either. Versions released before this check, such as 0.3.0, import the parts of a newer archive they recognise or report it as malformed records instead. Treat deletion as destructive; existing exports, downloaded coach packets and database backups are separate files and do not change when you delete a game. Use a disposable player and database before testing deletion. Deleting a player ends their coach sharing, and importing their archive brings back sharing only where they are the student: a coach comes back with no students, and each student enters the coach code again ([Share with a coach](#share-with-a-coach)).

The generated API reference at `http://127.0.0.1:8001/docs` documents browser/source request and response schemas; `/openapi.json` is the machine-readable contract. Substitute your chosen browser-server port. The desktop server additionally requires its private per-launch shell token, which must not be copied into logs or shared.

### Reset learning progress

Open **Settings → You → Start over** to start fresh without deleting your account, imported libraries or settings. Reset clears puzzle and lesson results, learning ratings and strength estimates, streaks, mastery, achievements, review schedules and the answers of your [blind tests](evaluation/transfer-probes.md), including active learning sessions. Train can then offer the first test again. Configured goals are kept. By default, saved games and analyses are also kept. To remove them as part of the reset, tick **Also delete all saved games and analyses** (off by default). The confirmation lists whether games will be deleted and requires the exact phrase **RESET PROGRESS** before the permanent reset button becomes available.

Reset cannot be undone. After success, choose **Continue and reload** to load fresh state; reload other open Spot64 tabs too.

When games are kept, historical games remain reviewable. Reanalysing or finishing a game created before the reset does not restore its old strength, mastery or review schedules. New learning attempts can still use preserved content. When games are included, they are permanently removed using the same boundary as [Delete games](#delete-games), including active play sessions.

### Back up before upgrading or rolling back

Before a database migration, save both a **player archive** ([save and restore](#save-and-restore-your-record)) and a **database-file copy**. Stop Spot64 before copying SQLite so the backup is consistent; keep the copy outside the live data directory. The player archive preserves owned progress and credit/hint provenance, while the database copy also preserves shared data. Keep the matching application version and verify the recovery path on a disposable copy before touching your working database.

The desktop app refuses to downgrade a live database, and a release from before Stockfish 18 became the default can't start on data made by a newer install. Preserve the database, player archive and matching application version before attempting recovery. A restored pre-upgrade copy contains none of the games, practice or settings changes made after that copy was taken.

## Manual acceptance walkthrough

1. Start Spot64 with a disposable database.
2. On **Play**, select **Start game** and play `e2` to `e4`; confirm the opponent reply arrives.
3. Navigate to **Review** and back; confirm the active session resumes.
4. Resign; confirm the game becomes visible in history and completes analysis.
5. Import the hanging-queen PGN under [Import and analyse a PGN](#import-and-analyse-a-pgn), analyse it, and check that **Your mistakes** lists the queen move.
6. Complete its lesson in **Train → Your lessons** with an accepted move; confirm **Correct** and recorded success, and that **Your progress → More progress → Your skills** names the skill.
7. Start a coach-mode game, make a diagnosed tactical error, complete the interruption, and confirm the profile updates.
8. Run the full local gate:

```sh
scripts/check.sh
```
