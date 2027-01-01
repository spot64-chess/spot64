# Spot64 — System Design

This document describes the current implementation. For player workflows, use the [user guide](user-guide.md); for operating instructions and counting rules, see [How Spot64 works](how-it-works.md).

## Runtime

The normal source entry point, `uv run spot64-cli serve`, serves the built React client and FastAPI on `http://127.0.0.1:8001`. Build the client first; `--host`, `--port` and `--no-browser` control binding and browser launch. `SPOT64_WEB_DIST` can select another built-client directory. API namespaces remain reserved, missing assets return 404, and extensionless client routes fall back to the application's HTML.

The React shell loads screens on demand. In browsers, the service worker caches requested scripts so visited screens can reload offline. Analysis and desktop puzzle-import progress use authenticated streaming HTTP; the desktop updater pushes status through native events. Browsers do not run the updater.

The Dockerfile builds the client and four pinned engines. It bundles Stockfish 18, Caissa 2.0 and Arasan 26.1 for analysis and play, plus classical Stockfish 11 for coaching. The container runs as a non-root user and starts the same command on `0.0.0.0:8001` with `--no-browser`. Its database is `/data/spot64.db`. Preserve the `/data` volume.

The desktop app (macOS arm64, Windows x64, Linux x64) uses a Tauri 2 system-webview window containing that same React client. `scripts/build-server.py` freezes `spot64.desktop_server` through the one-folder `spot64-server.spec`, builds all four pinned engines for the target and verifies the supplied network files. Tauri packages the server folder, engines, networks, corresponding source archives and licences, Spot64 licence and notices as app resources. No Tk or browser process is required. Installers are not code-signed (macOS ad-hoc, not notarized; Windows not Authenticode-signed); update bundles are signed with the updater key and verified by the app.

The shell selects a free loopback port, creates a per-launch shell token, starts the resource-directory server with a cleared, allowlisted environment, and waits up to 30 seconds with three retries. It passes the absolute bundled Stockfish path through `SPOT64_STOCKFISH_PATH` and the bundled Caissa and Arasan profiles' folder through `SPOT64_BUNDLED_ENGINES_DIR`, without modifying PATH, so application folders containing colons work too. The server records on first start which engines the install keeps ([which engines an install uses](engines.md#which-engines-an-install-uses)). Only debug builds accept `SPOT64_SERVER_COMMAND` and `SPOT64_DEBUG_PUZZLE_URL` for development/CI. Startup failure shows the log path and Restart. The server serves no client files, permits only shell origins through CORS and requires the shell token for every request except minimal `/health`; player bearer authorization remains underneath.

The fixed shell origin preserves player local storage across port changes. Data lives under the OS app-data directory `org.spot64.desktop` (macOS `~/Library/Application Support`, Windows `%APPDATA%`, Linux `${XDG_DATA_HOME:-~/.local/share}`), including `spot64.db`, `backups/` and `logs/server.log`; on Windows the webview's local storage, which holds the player token, lives separately under `%LOCALAPPDATA%\org.spot64.desktop\EBWebView`. Older desktop data is not migrated. A second launch focuses the existing window. Quit closes the server's stdin pipe; EOF triggers graceful shutdown and a three-second independent process-tree hard exit. macOS/Linux kill the isolated process group; Windows uses a kill-on-close Job Object, including engine descendants.

For development, `scripts/run.sh` starts two local processes. Only the Vite client hot-reloads; the API runs without `--reload`, so restart the script after Python changes:

```text
FastAPI API:  http://127.0.0.1:8001
React client: http://127.0.0.1:5173
```

The FastAPI lifespan migrates the local schema, initializes learning plugins, idempotently seeds the withdrawn transfer positions that saved tests refer to, creates engine pools when pooling is enabled, and recovers pending/running analysis jobs. Shutdown stops admission work, closes the pools and clears the plugin registry.

The API exposes `GET /health`, generated interactive documentation at `/docs`, and its machine-readable contract at `/openapi.json`. The contract's version is the `v1` in its routes; it changes only as [Changing a specification](../CONTRIBUTING.md#changing-a-specification) says.

## Components

| Component | Implemented responsibility |
| --- | --- |
| `apps/spot64-web` | React client for Today, play, PGN import, game history, per-move review, Daily Training, puzzles, profile, opening explorer, famous-game study, and coach dashboard. |
| `src/spot64/api` | FastAPI routers, bearer-token ownership boundaries, idempotency middleware, lifecycle endpoints, reports, and application orchestration. |
| `src/spot64/chess` | Game/play-session state, engine opponents, analysis jobs, diagnosis candidates, and admission control. |
| `src/spot64/learning` | Evidence, diagnostics, profile updates, spaced review, lesson attempts, transfer measurement, verification, and plugins. |
| `packages/chess-lesson-spec` | Versioned, renderer-independent Pydantic models for `LessonSpec`. |
| SQLite | Default local persistence for players, games, analysis artifacts, evidence, lessons, schedules, study sessions, attempts, transfer measurements, puzzle runs/ratings/daily sets, onboarding, habit evidence, and lifecycle records. |

### Package layers

`src/spot64` is split into layers. A module may import only the layers below its own; modules in the same row share a layer and may import each other.

| Layer | Modules |
| --- | --- |
| Entry points | `api`, `cli`, `benchmarks`, `desktop_server`, `desktop_backups`, `desktop_import`, `puzzle_import_job` |
| Storage | `persistence` |
| Learning domain | `learning`, `explanations`, `content`, `lesson_packs`, `coach` |
| Chess | `chess` |
| Engines and models | `providers` |
| Core | `core`: `core.batches` reads and writes ID lists in batches below SQLite's variable limit (planned: shared models and interfaces) |

`scripts/check.sh python-static` runs import-linter against the contract in `pyproject.toml`. Its `ignore_imports` list records the imports that break the layers today; a change that removes one of them deletes its entry, and a new top-level module must be placed in a layer before the check passes.

The [advisory architecture and UI health report](health-report.md) uses this contract and existing picture evidence to help maintainers review recurring debt. It does not change the gate.

## Owned learning loop

```mermaid
flowchart LR
  Game[Played or imported game] --> Analysis[Stockfish analysis]
  Analysis --> Evidence[Persisted evidence]
  Evidence --> Diagnosis[Diagnosis and opportunity]
  Diagnosis --> Lesson[Owned LessonSpec and review schedule]
  Lesson --> Attempt[Server-verified attempt]
  Attempt --> Profile[Mastery and review update]
```

### Analysis and persistence

A completed or resigned play session can enqueue analysis automatically. Imported games can be analysed through the owned game path. Analysis persists positions, engine analyses, and evidence for every flagged move. Only learning opportunities, lessons, and profile observations are limited to moves by the owner's side; the read paths do not depend on synthetic ownership.

The analysis board renders every ply with persisted fast-pass scores, owner-move bands, accuracy, a graph of White’s chances, and up to three mistakes with a trusted lesson. Review-only backfill is an explicit write for older games; ordinary reads do not search an engine. Retry lessons share their lifetime attempt budget with Daily Training. Analysis keeps at most five lessons at distinct source positions; retained lessons and coarse per-move scores are separate.

### Lessons, review, and transfer

Game Review explains a move on request. `POST /v1/games/{game_id}/review/{ply}/explanation` replays the owned game to that ply and reads the analyses named by its review row. Both branches start before the move. When the source search lacks the played move, Review prefixes it to the best legal reply from the reached position and reverses the reply score to the mover’s perspective. Each displayed branch carries its analysis ID and replayable moves. Both branches share one Stockfish 11 assessment of the starting board. Each claim must agree with its branch’s score, cite that analysis and end on a move the player can replay in that branch.

Review checks both branches before starting one narrator deadline for the response. If time runs out, each branch keeps its move feedback and either its accepted narration or the built-in wording for its verified idea.

A request with `{"coach": "experimental"}` gets the plain description of both lines and, in `lesson`, the lesson of the new coach, written by Sydney Lewis. This coach searches again, because the saved review is too shallow and its lines are often too short. It searches 300,000 positions each for the best move, the played move and up to two other good moves, and the one with the best score is the better move. If the played move's cost is within 3 points of the limit for a mistake, both are searched again with 900,000. Every other search gets 100,000: what the moves and the replies threaten, the other good answers when the move wins or loses something, the same reply after each good move and after no move at all, and the capture that makes a good move look like a blunder. A search runs only when the lesson can use it. Each search starts a new game, and a line that is shorter than ten half-moves or stops in the middle of an exchange is searched on from its end. With one engine thread, the same move gets the same lesson every time.

`lesson.py` finds the reasons that pass its tests, in this order: a mate; a threat of mate that the move allows; a piece left under attack; a piece that was in danger already, so that the reply wins or attacks it also when the player makes no move; a check that the opponent blocks with an attack; something that the moved piece did where it stood, such as guarding a square (`change.py`); a capture that works only after the better move; a protected piece that was taken, or a piece moved to an unsafe square; the wrong piece that took; the wrong piece that was taken; the only guard of a piece; other material, won or lost; what the opponent's reply threatens; a trade that helps the opponent; a piece that got away; what the better move attacks; and last a positional motif from the 243 rules in `src/spot64/explanations/motifs/`. What the move allows counts only if no good move allows it too, and what the better move does only if every good move does it ([the tests and what they change](evaluation/coach-faults.md#changes)). `explain.py` gives the first of them that it can explain in full: how it works, what the better move does about it and a habit that fits. Among the good moves it shows the one whose job is easiest to see. A positional motif has no habit, so at present no lesson gives one. If nothing passes, the lesson says that the coach finds no clear reason. An engine that searches one line at a time never gets a motif, because its test compares other good moves.

`lesson` has a `headline`, the `text` below it, one `habit` for the next game, a `question` with its answer when the board has one, and what `also` was good. `threat` holds the opponent's moves to draw on the board after the played move, when the lesson is about what it allows, and `chance` the better move and what it prepares. `telling.py` puts these facts into the words of `wording.py`, with moves told by `plain.py` as a piece, its squares and what it takes, never in notation. `advice.py` adds what the better move does about the reason, the idea behind the played move, the question and the habit. What the better move does is checked against the line after the same reply: the reply is blocked or loses a piece, a square stays guarded, or the attacked piece has a safe square. When the better move seems to lose a piece, the question explains why it doesn't. A lesson has at most 70 words after its headline, and usually fewer than 50; the player's idea is the first thing to go. A lesson offers up to two good moves besides the best one. One search of 100,000 positions picks eight first moves, the closest ones are scored again by their own search, and a move is good when its chance to win is at most 4 points below the best one's. The played move is a mistake when it lowers the chance to win by 5 points or more, on the curve the review uses, in a game where the better move leaves a chance from 30% to 90%. In any other game the lesson says that it was won or lost already. A mate is always explained. `tone` in the request chooses one of four sets of words, without a language model; a test checks that every tone states the same moves and squares. Every sentence carries the moves that show it, except the one that says why the first matters. Nothing is saved. The search is admitted like a hint, so a busy engine returns a retryable 503, and a newer request from the same player replaces an older one with a 409. The coach is an experiment: the client asks for it only while **Settings → Board → Experimental coach** is on, a choice it keeps on the device, and it names the wrong reason for many positional mistakes.

The service creates a durable opportunity, review schedule, and study session before serving an owned persisted lesson. Lesson moves are checked on the server; a verified attempt updates only the matching active skill and review schedule.

Daily Training derives ordering from active mastery, due review, verified attempt history, fatigue, and an exploration floor. Opening Explorer missions remain a separate, ungraded path.

Owned repertoires keep separate FSRS schedules for each saved decision. Repertoire reviews do not contribute to mastery, rating or diagnosis. Comparing imported games is read-only and matches equivalent legal positions across move orders.

Spot64 shows no transfer test at present. The first one was withdrawn because its positions could not show transfer: none of it is assigned or graded, and Daily Training skips tests saved by earlier versions. `src/spot64/content/transfer_probes.json` holds [verified positions](evaluation/transfer-probes.md) for its replacement, and `src/spot64/learning/blind_test_models.py` the tables for [its results](evaluation/transfer-probes.md#what-spot64-saves). `src/spot64/learning/blind_test.py` chooses [what a test shows](evaluation/transfer-probes.md#how-the-first-test-runs) and when the [second one and the rest before it](evaluation/transfer-probes.md#how-the-second-test-runs) are offered. `/v1/blind-test` gives and grades both without an engine; no screen calls it yet. While ideas rest, Train and **Your mistakes** leave out their lessons. The rows of the old tests, and the six positions they name, stay so that player archives and training records still restore. `GET /v1/learning/transfer-report` reads stored results with `valid_evidence: false` and the reason.

### Coach-mode interruption

Coach mode is explicitly enabled on a play session. During eligible practice moves, the server can run a capacity-bounded diagnosis path. It returns a `CriticalInterruptionRead` only after persisting the owned opportunity, review schedule, and study session. Normal play, independent calculation, and ordinary post-game analysis do not claim this interruption behavior.

### Position hints

`POST /v1/insights/position` requires the player's bearer token, `player_id`, and `step` (1–3), plus exactly one of `play_session_id` (an owned active game, on the player's turn) or `fen` (a valid, non-terminal position). Missing tokens return 401; a different player's identity or session is not disclosed (404); invalid FENs or missing/out-of-range steps return 422 and finished positions/sessions return 409. Session positions are reconstructed on the server, including repetition history.

Only automatic game-over states are terminal here, matching Play: checkmate, stalemate, insufficient material, fivefold repetition, or the 75-move rule. A claimable threefold repetition or 50-move draw does not disable hints while the game remains active.

Each response contains only the requested step's data:

- **Step 1 — nudge:** `step`, a question in `text`, and `visualizations` highlighting one safe cue square. The square is never the origin or destination of any candidate (or any accepted lesson move). Without a safe reason square, the cue is the most valuable legally attacked opponent piece, otherwise the opponent's last-moved piece when history is available, otherwise the opponent king. The question matches the cue; only when none of these squares is available is it text-only with empty `visualizations`.
- **Step 2 — idea:** `step`, `text`, `motif`, `piece`, its origin `square`, filtered `targets`, and square-highlight `visualizations`. Targets exclude every candidate destination; lessons also exclude every accepted move's origin and destination from targets.
- **Step 3 — moves:** `step`, the source `fen`, up to three engine `candidates` within the shared win-probability-loss tolerance of 0.08, and `visualizations`. Candidates include their UCI move, SAN, engine line, numbered drawings, and board-validated reasons or an explicit engine-preference fallback.

Steps 1 and 2 never include candidate SAN/UCI moves, engine lines, or destination drawings. FEN is omitted from those hint-only payloads; the client already has the source board. Lessons use the same three projections in `LessonSpec.hints`. Every step-3 reason carries a legal prefix of its own candidate's line. A mate threat means a new mate-in-one opportunity created by the candidate if the opponent did not respond; a mating move already available before the candidate is not credited. It does not claim the engine's actual reply allows mate. Previewing a line never changes the stored game or submits a move.

Hydrating legacy lesson hints permits at most one fallback analysis per read. Invalid engine results consume that budget and mark the lesson invalid rather than temporarily unavailable; subsequent reads do not search that invalid lesson again.

Hints use only the interactive pool: one hint is admitted at a time, leaving at least one engine available for opponent moves in the default two-engine configuration. Hints have no admission queue, wait at most 250 ms for a checkout, and search with MultiPV 4, 200,000 nodes and a 1.5-second search limit inside a three-second wall deadline (including lazy startup). Busy capacity returns retryable 503 with a visible panel message; hints are explicitly unavailable (503) when pooling is disabled or the interactive pool has fewer than two engines. Background batch work is never used for hints.

Live-session hints persist server-side assistance before disclosure; that canonical source remains ineligible for positive good-move credit after reload or takeback. Candidate reasons separate tactical line proofs from local positional principles; neither engine preference nor a principle is a proof that a move wins. Bounded engine results can be reused without reusing player-specific disclosure or assistance records.

### Puzzles, orientation and habit evidence

Puzzle catalogs are imported explicitly through `spot64-cli puzzles import`, or in the desktop app under **Settings → Downloads**, in **Puzzle library** or **Import a puzzle file**. Desktop-only POST/GET/DELETE `/v1/app/puzzle-import` start, read and cancel one staged job. `GET /v1/app/puzzle-import/events` pushes Download → Read → Import → Save progress to the UI and sidebar. These endpoints require the shell token; browser/container servers return 404. Cancel/failure leaves the catalog unchanged, temporary downloads are removed, and selected local files remain untouched. Startup never downloads puzzles. Source-verified continuations, not Stockfish diagnoses, grade these multi-move runs. The server persists the active cursor, wrong-attempt budget and revealed hints, with revision checks for conflicting tabs. Daily sets are stable for a UTC day; first-exposure rating events use a separate 1200/K32 puzzle scale. Theme and solve-streak modes are unrated, and Your mistakes reuses owned lesson retries.

The first launch opens Play with a new player and no form. A saved bot choice or a suggestion from an older profile sets the initial bot level; neither measures strength. Puzzle rating and Stockfish level/policy result cohorts remain separate. Recurring patterns project retained trusted evidence, and the API marks a diagnosis `provisional` when the engine behind its evidence has no passing gate for that type ([engines](engines.md#which-engines-diagnoses-are-measured)). Mistake rates come from the same pass over saved searches as the comparison before and after practice, read each game once, weigh it by its age (90-day decay) and give a Poisson interval (`learning/mistake_rates.py`), while habit outcome writers record qualifying solves and bounded pattern-target awards. Reads do not mint habit rewards. Puzzle hints are server-tracked; lesson zero-hint status is app-reported. Goals, calendar streaks and targets grant no rating or mastery bonus. See [Daily goals and tracked pattern evidence](how-it-works.md#daily-goals-and-tracked-pattern-evidence) for qualification and coverage limits.

Profile's [What you know](user-guide.md#what-you-know) joins the existing game rates to concept links and reads first verified lesson answers, first finished puzzle runs and verified move credits separately. It writes nothing; old skill rows and player archives keep their existing meaning.

## Authorization and privacy

Player identities receive bearer tokens. Player-reachable game, play-session, position, analysis-job, and lesson-attempt routes resolve the authenticated player before returning or changing owned data. Missing, malformed, ownerless, and non-owned resources intentionally share an undisclosing not-found response.

Player-derived records participate in export, import, and deletion. Deletion is destructive; use a disposable local player and database while testing the lifecycle.

## Engine capacity

The analysis engine is any compatible UCI or XBoard engine selected by an engine profile
(`SPOT64_ENGINE_CONFIG`); source installations without one use Stockfish from
`SPOT64_STOCKFISH_PATH`. Fresh desktop and Docker installations use Stockfish 18 for
analysis and Arasan for the bot ladder; existing installations retain their
engine choice. Configuration, stored line fields, cache identity, per-feature
engine requirements and a measured engine comparison are in [Analysis engines](engines.md).

| Setting | Source | Default | Applies to |
| --- | --- | --- | --- |
| Engine binary | profile `engine.binary_path`, else `SPOT64_STOCKFISH_PATH` | `stockfish` on `PATH` | every pool process and per-call adapter |
| Threads / Hash | profile `engine.threads` / `engine.hash_mb` | 1 / 16 MB | sent only if the engine declares them |
| Extra UCI options | profile `[engine.options]` | none | validated against the engine's declared options at start |
| Hint search | profile `[limits.hint]` | 200,000 nodes, 1.5 s, MultiPV 4 | interactive hints |
| Review / focused / verification search | callers | 10,000-node review; fixed focused and verification budgets | batch analysis |
| Interactive pool size | `SPOT64_ENGINE_POOL_INTERACTIVE_CONCURRENCY` | 2 | hints, and opponents unless a ladder profile is set |
| Ladder pool | `SPOT64_LADDER_ENGINE_CONFIG` | none: opponents use the interactive pool | opponent moves; sized like the interactive pool |
| Batch pool size | `SPOT64_ENGINE_POOL_BATCH_CONCURRENCY` | `max(2, CPUs − interactive − ladder engine threads − 1)`; the ladder term applies when a separate ladder profile is active | analysis jobs and backfill |
| Reviewed coaching group | bundled Stockfish 11, or `SPOT64_COACH_STOCKFISH_PATH` in a source run | one concurrent assessment | The fit selects one of 56 groups. Its detector tests the group’s chess idea against the board and the first 12 plies of the displayed line. The displayed score and Stockfish 11 must favour the same side. In groups 1, 12 and 24, a fork, a piece without a defender or a discovered check in the same moves can also support the explanation. A group without supporting moves keeps the usual explanation. A busy or unavailable sidecar leaves the usual explanation in place. |
| Evaluation trace | profile `[trace]` | none: the engine supplies no trace | the trace cross-check; one short-lived process per position, outside the pools |

Each stored line records the full PV, the cp or mate score and, when reported,
WDL, depth, seldepth, nodes, nps and the MultiPV index; older rows without
those fields load unchanged. Bot-ladder opponents require the configured profile's
strength controls (Skill Level or UCI Elo limits); legacy Skill Level opponents
need the corresponding controls. Engines without required capabilities fail with a
named `EngineCapabilityError`.

When a search is saved, its live FEN and variant must agree with the position
and game it joins. Game Review resolves [each saved line](engines.md#what-every-stored-line-contains)
from those links before replay. Standard batch analysis skips saved searches
from games with other or unknown rules, even at the same FEN.

Engine work uses separate interactive and batch pools by default. Interactive opponent work is isolated from background analysis. Admission control applies a per-player daily quota to immediately admitted analysis games; work beyond the quota remains queued fairly rather than rejected. At most four admitted analysis games run at once per server event loop; the rest wait without holding a database connection, so a bulk import leaves connections for API requests. A job first waits on its game's lock and only then takes a run slot, so duplicate jobs for one game cannot occupy slots that other games need.

Fast and focused analysis passes keep at most the batch pool's engine count of searches in flight, preserve position order, and cancel and await outstanding searches before returning a failure. Without a pool, analysis remains serial and starts only one engine at a time.

Batch game analysis and explicit review backfill reuse ordinary saved analyses
only from positions linked to the same owner's games. Read-only projections are
loaded in bounded FEN batches with autoflush disabled before searching. Keys
include the full FEN (including clocks), executable SHA-256, external network
content when present, all effective UCI defaults/overrides, exact nodes/depth/time
limits and MultiPV. Each engine process identifies its executable once; legacy
unknown or incomplete identities miss. The reported engine name stays unchanged.
A different engine binary always has a different key, so a new engine never
reuses Stockfish rows.

Hits create fresh detached analysis IDs and independent result/config payloads;
source analyses, game links, review occurrences and lesson provenance never move.
Every completed batch call, including intermediate MultiPV 2/4/8 verification
and rejected/sound lesson candidates, is staged on its source position and saved
only in the existing atomic final write phase. Failed or cancelled work does not
publish partial cache rows. There is no cache table, migration, background writer
or hint/opponent cache change; export, import and deletion use the existing
analysis lifecycle.

Runtime controls:

| Variable | Default | Effect |
| --- | --- | --- |
| `SPOT64_DATABASE_URL` | `sqlite:///database.db` | SQLite database URL. |
| `SPOT64_DATA_DIR` | SQLite database directory for puzzle downloads | Overrides the puzzle download directory; does not relocate the database. The desktop app sets it to its app-data directory. |
| `SPOT64_WEB_DIST` | `apps/spot64-web/dist` in a source checkout | Built web-client directory; Docker sets `/app/web`. |
| `SPOT64_BUNDLED_ENGINES_DIR` | unset | Folder of bundled engine profiles (`caissa.toml`, `arasan.toml`) used on a fresh install; Docker and the desktop app set it. |
| `SPOT64_ANALYSIS_DAILY_QUOTA` | `50` | Immediately admitted analysis games per player per day; `0` queues every job. |
| `SPOT64_ENGINE_CONFIG` | unset | Absolute path of an engine profile TOML; selects the analysis engine. See [Analysis engines](engines.md). |
| `SPOT64_STOCKFISH_PATH` | `stockfish` on `PATH` | Stockfish binary when no engine profile is set. |
| `SPOT64_LADDER_ENGINE_CONFIG` | unset | Absolute path of an engine profile TOML for bot moves only; unset, bot moves use the analysis engine. See [Analysis engines](engines.md). |
| `SPOT64_ENGINE_POOL_INTERACTIVE_CONCURRENCY` | `2` | Interactive engine pool size. |
| `SPOT64_ENGINE_POOL_BATCH_CONCURRENCY` | `max(2, available CPUs − interactive pool size − 1)` | Batch engine pool size; uses process affinity where supported, otherwise the system CPU count. An unknown CPU count uses the minimum of 2. |
| `SPOT64_ENGINE_POOL_ENABLED` | enabled | Set `0`, `false`, `no`, or `off` to construct engines per call. |
| `SPOT64_MAIA_CONFIG` | unset | Operator-owned Maia configuration file. |
| `SPOT64_LLM_CONFIG` | unset | Optional explanation-provider configuration file. |
| `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS` | `180` | Deadline for one local Ollama explanation (model listing plus chat), (0, 600]. |
| `SPOT64_LOCAL_LLM_MAX_REQUEST_BYTES` | `262144` | Largest serialised local explanation request, [1024, 16 MiB]. |
| `SPOT64_LOCAL_LLM_MAX_RESPONSE_BYTES` | `262144` | Largest local Ollama response body, [1024, 16 MiB]. |
| `SPOT64_LOCAL_LLM_CONTEXT_TOKENS` | `4096` | `num_ctx` sent to local Ollama; a prompt that fills it is rejected, [4096, 131072]. |
| `SPOT64_LOCAL_LLM_MAX_CONCURRENT_CALLS` | `2` | Ollama explanations in flight across the whole server, local and `SPOT64_LLM_CONFIG` together, [1, 2]. A request over the limit gets the template at once; it does not wait. The server does not start with an invalid value, even when no Ollama model is in use; the error names the variable. |

## Optional providers

Source installations without a profile require Stockfish (`spot64-cli serve` checks for `stockfish` on `PATH`, or the `SPOT64_STOCKFISH_PATH` binary). With explicit analysis or ladder profiles, `spot64-cli serve` checks the configured binaries. Bot play never silently falls back to Stockfish: when the selected ladder engine lacks the required capabilities, bot-move requests return a capability error. The player's committed move stays saved, and the web client shows the reason. Maia is optional and requires operator-provided assets; follow [Maia operator provisioning](maia.md). Optional LLM explanations never replace the deterministic chess-analysis path: generated claims are validated against evidence before use.

The desktop starts with deterministic templates. Settings probes only the fixed Ollama loopback endpoint without chess evidence. Generation requires an installation-local owner grant, rechecked immediately before evidence dispatch. For lessons, the model chooses and orders complete sentences that Spot64 checks against engine and board evidence. The voice guides that choice. Verified lines carry an evaluation for each successfully scored ply; unavailable scores remain unknown. Missing or rejected output falls back to templates, with the fallback recorded by reason. The model never replaces chess analysis or lesson verification. See [Narrator pipeline](narrator-pipeline.md) for details. Disabling changes only future generation, never stored explanations. Operator-supplied `SPOT64_LLM_CONFIG` retains precedence where explicitly configured.

## Deliberate limits

- SQLite is the implemented local storage target; PostgreSQL production verification is not delivered.
- No hosted deployment is documented or supported here.
- Behavioural-habit and context-conditioned profiling are not implemented as calibrated production capabilities.
- The shared board exposes readable coordinates/pieces/side/check/result, legal choices and strict UCI/canonical English SAN entry through the same authoritative chess state and move callback as pointer input. Replay and Famous Game study remain read-only; Famous Game prediction resolves locally and submits canonical SAN to unchanged server grading. Navigation, hints, retries, promotion and responsive controls target WCAG 2.2 AA across shipped routes. Conformance is not certified: human Safari/VoiceOver acceptance is pending owner observation, and no universal AT support is claimed. See [keyboard coverage and limits](user-guide.md#keyboard-touch-and-screen-readers).
- Persisted engine payload retention and compaction are not configurable.
