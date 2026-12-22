# Analysis engines

Spot64 analyses with one UCI engine selected by configuration. The Docker image and desktop app bundle Stockfish 18, Caissa 2.0, Arasan 26.1 and a separate Stockfish 11 for coaching. An installation with no database yet uses Stockfish 18 for analysis and Arasan for the bot ladder; a pre-existing database without an engine record uses Stockfish ([Which engines an install uses](#which-engines-an-install-uses)). A source checkout uses Stockfish on `PATH`. Other open-source UCI engines can replace these for analysis, review, hints, lessons and narrator evidence without a code change, subject to their capabilities.

## Bundled engines

Each engine is built from its pinned source archive. Every source archive,
network and downloaded licence has a SHA-256 in the `Dockerfile`, and
`scripts/build-server.py` reads the pins from there, so a desktop build accepts
nothing the image would not. Source archives and licence texts ship next to each
executable ([THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)).

| Engine | Role | Network | Docker image | Desktop resources |
| --- | --- | --- | --- | --- |
| Stockfish 18 (GPL-3.0) | analysis; bot engine of installs from before Arasan | two NNUE files, embedded | `/usr/local/bin/stockfish` | `stockfish/stockfish[.exe]` |
| Stockfish 11 (GPL-3.0-or-later) | checks the reviewed coaching group | classical evaluation | `/usr/local/bin/stockfish11` | `stockfish/stockfish11[.exe]` |
| Caissa 2.0 (MIT) | alternate analysis | `eval-ml-8-152B-spsa.pnn`, embedded through `EVALFILE` | `/usr/local/bin/caissa` | `caissa/caissa[.exe]` |
| Arasan 26.1 (MIT) | bot ladder | `arasanv8-20261005.nnue`, loaded from the executable's directory | `/usr/local/lib/arasan/arasan` | `arasan/arasan[.exe]` next to the `.nnue` |

The board uses the selected analysis engine for the score and every displayed move. Stockfish 11 supplies a separate assessment on demand. Source installations can build the pinned archive with the commands in [Third-party notices](../THIRD_PARTY_NOTICES.md#stockfish-11-coaching-sidecar) and install the executable as `stockfish11` on `PATH`, or set `SPOT64_COACH_STOCKFISH_PATH` to its full path.

Each package carries one profile for each permissive engine (sources in
[`config/engines/container/`](../config/engines/container/)): `caissa.toml`
(`UCI_ShowWDL` on) and `arasan.toml` (`OwnBook` off, the `elo` ladder of
`config/engines/arasan.toml`). The image has them in
`/usr/local/share/spot64/engines/`. The desktop build stages them in
`engines/` among its resources, with `binary_path` rewritten to the engine
beside them (`../caissa/caissa[.exe]`).

**Provisional score scale.** `caissa.toml` sets no `score_scale`, so an install using Caissa reads its centipawns as Stockfish's. Win percentages and the 150 cp mistake threshold therefore use a provisional scale until calibration is established. Even so, all six mistake types pass the [diagnosis gate](evaluation/engine-gate.md) with Caissa at this scale. New installs analyse with Stockfish 18.

### Which engines' diagnoses are measured

Spot64 names a mistake only if its type passed an accuracy gate, and that result counts only for the engine it was measured on. `PASSED_ON` in `src/spot64/learning/diagnosis/trust.py` lists the types each engine passed:

| Engine that made the analysis | Result |
| --- | --- |
| Stockfish 18, Caissa 2.0 | All six types pass ([engine gate](evaluation/engine-gate.md)) |
| Stockfish 19 | All six types pass ([real-game diagnosis](evaluation/real-game-diagnosis.md)) |
| Any other engine or version, or an analysis that names no engine | None. Its diagnoses are labelled **provisional** |

A build of a listed version shares its result, whatever processor it is built for. The gate itself ran on macOS builds. A provisional diagnosis keeps its lesson, its place in the patterns and its practice; only the label differs.

### Which component judges a move

The selected analysis engine is the only judge of a move. The board uses it for the score and every displayed move. Caissa and Stockfish 18 both evaluate positions with a neural network; the table above names their network files.

Two classical, hand-written evaluations explain that verdict. Neither changes it:

| Component | What it does | When it is used |
| --- | --- | --- |
| Stockfish 11, the coaching sidecar | Prints its evaluation as a table of 13 factors. Spot64 uses the table to place a position in one of 56 reviewed coaching groups ([Assess a fresh position against the reviewed groups](#assess-a-fresh-position-against-the-reviewed-groups)). | Only when Stockfish 11 and the displayed score favour the same side. Otherwise the usual explanation stays ([system design](system-design.md)). |
| The factor module | A Python port of the classical Stockfish evaluation that names the parts of a position, such as king safety or passed pawns ([narrator pipeline, section 15](narrator-pipeline.md#15-factor-module)). It measures which parts changed across a mistake. | A change is stated only when it reaches its size threshold and agrees in sign with the engine's score change ([section 16](narrator-pipeline.md#16-factor-facts)). |

A stated factor names a part of the classical evaluation that moved the same way as the engine's score. It does not prove that this part caused the score.

### Which engines an install uses

A package names its profile folder in `SPOT64_BUNDLED_ENGINES_DIR`: the image
sets it, and the desktop shell passes it. On the first start with that folder
and no engine configured, the server records the install's engines in
`<database>.engines.toml` next to its database (`/data/spot64.db.engines.toml`
in the image, `spot64.db.engines.toml` in the desktop data folder):

| At first start | Recorded | Analysis | Bot ladder |
| --- | --- | --- | --- |
| no database yet (a fresh install) | `engines = "stockfish-arasan"` | Stockfish 18 | Arasan |
| a database already there | `engines = "stockfish"` | Stockfish 18 | Stockfish 18 |

Installs made while Caissa was the analysis default hold `engines = "bundled"`: Caissa for analysis and Arasan for the bot ladder.

Every later start reads the record, so an update never changes an install's
engines: games under way, bot sessions (each plays only under the ladder it
started with) and stored analysis keep the engine they were made with.

To switch an install, stop it and edit the record (`"stockfish-arasan"`, `"bundled"` or
`"stockfish"`); in the desktop app the record is the only switch, because
the shell starts its server with a cleared environment. In a source run or the
image, `SPOT64_ENGINE_CONFIG` or `SPOT64_LADDER_ENGINE_CONFIG` set explicitly
always win, and so does `SPOT64_STOCKFISH_PATH` in the image. Nothing is
recorded on such a start. In the image:

```sh
docker run -e SPOT64_ENGINE_CONFIG=/usr/local/share/spot64/engines/caissa.toml \
  -e SPOT64_LADDER_ENGINE_CONFIG=/usr/local/share/spot64/engines/arasan.toml ...
```

Under the Caissa profile alone bot play is unavailable, since Caissa has no
strength options. Switching the ladder engine ends a bot session started under
the old one with 503 `bot_play_unavailable` on its next move.

Every desktop installer check (`scripts/desktop-package-smoke.py`) requires the
three engine folders and `engines/` with both profiles, checks every pinned file against its Dockerfile digest, and starts
each engine outside its own folder: it must report its `id name` and answer `uci`
and `isready`.

## Selecting an engine

| Variable | Default | Effect |
| --- | --- | --- |
| `SPOT64_ENGINE_CONFIG` | unset | Absolute path of an engine profile (TOML). When set, it fully defines the engine. |
| `SPOT64_STOCKFISH_PATH` | `stockfish` on `PATH` | Stockfish binary used when no profile is selected. Ignored when `SPOT64_ENGINE_CONFIG` is set. |
| `SPOT64_LADDER_ENGINE_CONFIG` | unset | Absolute path of a second profile that plays the bot ladder's moves. Unset, they use the analysis engine. |

Without a profile the engine is Stockfish from `SPOT64_STOCKFISH_PATH`, one
thread, 16 MB hash, no extra options: the same identity as before profiles
existed, so saved analyses keep matching.

A profile:

```toml
[engine]
name = "ethereal"                                  # label for logs; not part of cache identity
binary_path = "~/.local/opt/engines/Ethereal.exe"  # absolute (~ expands), relative to this file, or a bare command on PATH
protocol = "uci"                                   # optional: "uci" (default) or "xboard"
threads = 1                                        # sent as Threads when the engine declares it
hash_mb = 16                                       # sent as Hash when the engine declares it
node_scale = 1.0                                   # optional, in (0, 1]: nodes sent = budget × node_scale
search_deadline_s = 120                            # optional, > 0: wall-clock bound on node/depth-only searches
score_scale = 1.0                                  # optional, > 0: engine centipawns per Stockfish centipawn

[engine.options]          # extra UCI options; each must be declared by the engine
UCI_ShowWDL = true

[limits.hint]             # optional per-use override (nodes and/or time_ms, multipv; no depth)
nodes = 200000
time_ms = 1500
multipv = 4

[ladder]                  # optional: how the bot ladder weakens this engine
strength = "elo"          # "skill" (default) or "elo"
elo = [1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500]  # UCI_Elo for levels 1-8, increasing
movetime_ms = 500         # fixed time per bot move; required with "elo", rejected with "skill"
```

Examples: [`config/engines/`](../config/engines/) (`ethereal.toml`,
`berserk.toml`, `stockfish-wdl.toml`, `arasan.toml`).

Rules (all enforced at load or engine start, failing with the file and key):

- Unknown tables/keys, a missing or relative profile path, and non-positive
  numbers are rejected.
- A `binary_path` without a directory (`stockfish`) is looked up on `PATH`. A
  relative `binary_path` with a directory (`../caissa/caissa`) is resolved
  against the profile file's own folder.
- `engine.options` may not set Spot64-managed options: `Threads`, `Hash`,
  `MultiPV`, `Ponder`, `UCI_AnalyseMode`, `UCI_Chess960`, `UCI_Variant`,
  `UCI_Opponent`, `UCI_RatingAdv`, `Skill Level`, `UCI_LimitStrength`, `UCI_Elo`,
  and the XBoard `cores` and `memory`.
- An option in `engine.options` that the engine does not declare stops engine
  start with `EngineConfigurationError`.
- `Threads`/`Hash` are sent only to engines that declare them (Lc0 has no `Hash`).
- The only per-use override today is `hint` (interactive hints; it still runs
  inside the three-second hint deadline). Review (10,000 nodes), focused passes,
  lesson verification and mate-source searches keep the budgets in their callers.
- `engine.node_scale` (default 1) scales every node budget Spot64 sends to this
  engine: game analysis, focused passes, hints, lesson verification, Analysis
  Board lines, the bot ladder and Skill Level play. The budgets are sized for an
  alpha-beta engine's nodes/second; an engine with slow neural nodes (Lc0,
  Maia-3) sets a value below 1, for example `0.002` so that a 1,000,000-node
  focused search sends 2,000 nodes. The engine receives at least 1 node. Stored
  rows keep the Spot64 budget in `nodes` and record `node_scale` when it is not
  1, so rows from different scales never reuse each other; rows at scale 1 keep
  their pre-existing reuse key.
- `engine.search_deadline_s` (default 120) bounds every analysis search that
  has no time limit of its own (fast pass, focused pass, lesson verification,
  Analysis Board lines). Past it the search is stopped and the request fails
  with `EngineCapabilityError` saying the engine did not finish its node or
  depth limit: an engine that ignores `go nodes` (Rodent V 1.2) reports
  `unavailable` instead of hanging. It is not part of the cache identity.
- A pooled engine whose process exits (`EngineTerminatedError`) fails that
  request and is replaced: the next checkout from the pool starts a new
  process.
- `engine.score_scale` (default 1) is the engine's centipawns per Stockfish
  centipawn. Spot64's win-probability curve (a logistic curve) is fitted to
  Stockfish, so every win probability divides a line's `score_cp` by it
  first; stored `score_cp` stays the engine's own number. Each stored line and
  the row's identity record `score_scale` when it is not 1, so rows at
  different scales never reuse each other and rows at 1 keep their
  pre-existing reuse key. The centipawn thresholds also compare Stockfish's
  centipawns: the 150 cp fast pass and pattern recurrence, the 200 cp coach
  interruption, the evidence and diagnosis rules (100, 200 and 300 cp), the
  300 cp best line a missed check needs, and the 300 cp sparring "winning"
  check. A mate score is never scaled. The real-game reference labels
  (`learning/evaluation/deep_reference.py`) repeat the missed-check cutoff on
  recorded Stockfish searches, so they read raw `score_cp`. The
  swing a game records (`swing_cp`) stays in the engine's own centipawns, like
  its stored scores; evidence also records `stockfish_swing_cp` when the two
  differ. The narrator facts' centipawn thresholds and the numbers they quote
  still read raw `score_cp`.
- `engine.protocol = "xboard"` runs an XBoard (protover 2) engine. The engine
  must declare `ping` and `setboard`; one that sends `setboard=0` (Fairy-Max
  5.0b) fails at start with `EngineCapabilityError`, since every Spot64 search
  starts from a FEN. Spot64 sends `engine.threads` as `cores`
  and `engine.hash_mb` as `memory` when the engine declares `smp`/`memory`.
  XBoard has no MultiPV, so only single-line searches work: game review and
  single-line analysis run; a search for more lines (focused passes, Analysis
  Board lines, hints with MultiPV, the bot ladder) raises
  `EngineCapabilityError` naming the engine, never a single-line substitute.
  Stored rows record `protocol = "xboard"`; UCI rows omit the key.
- Any request the active engine cannot serve answers HTTP 503 with
  `{"detail": {"code": "engine_capability_unavailable", "message": ..., "reason": ...}}`;
  `reason` names the missing option and the engine. If a search requests more
  lines than the engine's declared `MultiPV` maximum, the reason gives both
  counts. The response also supplies `kind: "line_limit"`, `requested` and
  `maximum` for the board's message. An engine that does not play the selected
  variant returns `kind: "unsupported_variant"`. A supported search can still
  return fewer lines when the position has fewer legal moves, or when the engine
  only ever reported its lines with one first move repeated (see
  [rule E6](engine-evidence.md#the-rules)). A background analysis job
  that hits it ends `failed` with that reason as its `error`.
- The profile file is re-read when its modification time or size changes; a
  running pool keeps the processes it started with.
- `[ladder]` selects the bot ladder's strength path. `skill` (the default, and
  the only path without a profile) searches every legal move at full strength
  and picks a move inside the level's error budget, seeded per session; it
  needs `MultiPV`, `Skill Level` and `UCI_LimitStrength`. `elo` sets
  `UCI_LimitStrength = true` and the level's `UCI_Elo`, then plays one move in
  `movetime_ms` with the engine's own randomness (not seeded; the session's
  node budget is unused). It needs `UCI_LimitStrength` and `UCI_Elo`; a level's
  `UCI_Elo` outside the range the engine declares fails the move with
  `EngineCapabilityError` (a 503 the player can act on, not a server error). The `elo` values are what Spot64 sends, not a
  measured playing strength. The analysis reset turns `UCI_LimitStrength` off
  again before every search. Sessions record the path in `bot_policy_version`:
  `stockfish-error-budget-v1` for `skill`,
  `uci-elo-v1:<engine name>:<elo list>:<movetime>ms` for `elo`. A session
  plays only under the policy it recorded: when the server's `[ladder]` or
  engine changes while a bot game is open, the next bot move fails with
  `EngineCapabilityError` naming both policies, so a game is never counted in
  one strength cohort and played under another. Sessions without a recorded
  policy predate the Elo path and play only under
  `stockfish-error-budget-v1`. The opponent's name comes from the recorded
  policy: `Arasan (level 1: First steps)` for an Elo session on the `arasan`
  profile, `Stockfish (...)` for error-budget and unstamped sessions.

## What every stored line contains

To identify a variation, use the search UUID (`EngineAnalysis.id`) and its
zero-based index in the original result list. Skipping a malformed line does
not renumber the others. The search's `position_id` identifies the full FEN,
including clocks. When a position links to a game, the game's PGN headers
supply the variant. The optional engine-reported `multipv` number below is separate.

Use `stored_legal_lines(session, board, analysis_id)` in
`explanations/board_lines.py` to read a saved search. The reader returns no
lines if the board differs from the saved FEN or uses different rules from
the linked game.

Without a linked game, the reader has no saved rules to compare. It checks
the moves under the supplied board's rules. Legal lines from these positions
and from unranked legacy results have `provenance == "unavailable"` and no
citation. They can supply built-in wording but cannot verify a claim.

Built-in board wording (`build_board_lines_facts`) covers standard chess and
every supported variant except Crazyhouse. A drop places a piece from a
pocket, and pockets hold material; the facts describe a moved piece, its
square and the material on the board, so they cannot describe either. A
Crazyhouse board raises `BoardLinesError`, whether or not its search links to
a game. The explanation endpoint accepts standard chess only.

`EngineAnalysis.raw_result` is one dict per MultiPV line, best first. Keys appear
only when the engine reported them (never `null`). [Engine evidence
rules](engine-evidence.md) lists what every search must satisfy and how to
check an engine against them.

| Key | Meaning |
| --- | --- |
| `pv` | Full principal variation, UCI moves. |
| `score_cp` / `score_mate` | Score from the side to move (at most one; some engines send none in a finished position). |
| `wdl` | `[wins, draws, losses]` per mille from the side to move. |
| `depth`, `seldepth` | Nominal and selective search depth. |
| `nodes`, `nps` | Nodes searched and speed. `nps` depends on wall-clock time; never compare or key on it. |
| `multipv` | 1-based line index. |

Rows written before this extension contain only `pv` and a score. They load
unchanged; `EngineAnalysis.lines()` returns typed `EngineLine` values whose
extended fields are `None` for them. No migration is needed: the column is JSON.

Stockfish reports WDL only with `UCI_ShowWDL = true` (see
`config/engines/stockfish-wdl.toml`). That option is part of the engine
identity, so WDL-enabled rows never reuse WDL-free rows and vice versa.

## Cache identity

Batch reuse (`spot64/chess/analysis/reuse.py`) and the per-process hint cache
are keyed on the effective engine inputs:

- `engine_version`: SHA-256 of the executable (embedded networks included).
- `network`: SHA-256 of external network/weights files named by `EvalFile`,
  `EvalFileSmall`, `WeightsFile` or Arasan's `NNUE file` when those files
  exist. A relative path is resolved where its engine loads it: the working
  directory, then the executable's directory, for the first three; only the
  executable's directory for `NNUE file` (Arasan 26.1 `globals.cpp`).
- `options`: every UCI option value the process holds after configuration,
  including profile options, with the full-strength overrides applied.
- `nodes`, `depth`, `time_ms`, `multipv` and the full FEN.

A different engine has a different executable digest and option set, so it
never matches a Stockfish row, even if it reports the same `id name`. This is
covered by `tests/unit/test_engine_config.py` (key separation) and
`tests/integration/test_second_engine.py` (Stockfish rows, then Ethereal rows
for the same owner and positions: no reuse). The profile `name` is not part of
the key. The hint cache key includes the profile fingerprint (name, binary,
threads, hash, options) and the effective hint limits.

## Feature requirements by UCI option

| Feature | Requires | Without it |
| --- | --- | --- |
| Fast pass, review, backfill | any UCI or XBoard engine | — |
| Focused pass, hints, Analysis Board lines, lesson verification (MultiPV 2–8) | `MultiPV` (UCI only) | `EngineCapabilityError` (API: 503 `engine_capability_unavailable`; job: `failed` with the reason). No single-line substitute. |
| WDL in stored lines | engine reports `wdl` (Berserk by default; Stockfish/Lc0 with `UCI_ShowWDL`) | `wdl` key absent. |
| Full-strength reset before analysis | `Skill Level`, `UCI_LimitStrength` where declared (`UCI_Elo` is not sent: it is ignored while `UCI_LimitStrength` is off) | Skipped: an engine without these controls is always at full strength. |
| Bot ladder opponent (levels 1–8), `[ladder] strength = "skill"` | `MultiPV` plus Stockfish's `Skill Level`, `UCI_LimitStrength` | `EngineCapabilityError` naming the missing options; when the engine declares `UCI_Elo` the message names `[ladder] strength = "elo"`. |
| Bot ladder opponent, `[ladder] strength = "elo"` | `UCI_LimitStrength`, `UCI_Elo` | `EngineCapabilityError` naming the missing options. |
| Legacy Skill Level opponent (sessions without `bot_level`) | `Skill Level` | `EngineCapabilityError` naming `Skill Level`. |

The `skill` ladder stays Stockfish-only on purpose: its error budgets,
`SKILL_POLICY_VERSION = "stockfish-error-budget-v1"` and the strength estimate
cohorts (`api/strength.py`) are defined against Stockfish. An engine with
`UCI_Elo` but no `Skill Level` (Arasan 26.1) plays the ladder through
`[ladder] strength = "elo"`. Without `SPOT64_LADDER_ENGINE_CONFIG`, opponent
moves come from the same interactive pool as hints, under the analysis
profile's `[ladder]`. With it, ladder moves come from a pool of the ladder
profile's engine (sized like the interactive pool) under that profile's
`[ladder]`; the analysis profile's `[ladder]` is then unused, `spot64-cli serve`
checks the ladder profile's binary too, and the default batch pool shrinks by
the ladder pool's engine threads. Analysis, hints, review and legacy Skill Level
sessions (no `bot_level`) never use the ladder profile. A ladder profile with
the same engine and `[ladder]` as the analysis profile adds no pool. Setting or
changing it changes the server's ladder policy, so bot games started before
cannot continue (the policy check above). Example: Caissa for analysis, Arasan
for the ladder:

```sh
SPOT64_ENGINE_CONFIG=/path/to/caissa.toml SPOT64_LADDER_ENGINE_CONFIG=/path/to/arasan-ladder.toml uv run spot64-cli serve
```

When the engine that plays bot moves (the ladder profile's, else the analysis
profile's) can play neither ladder, bot play is unavailable;
play never falls back to Stockfish. The play endpoints
(`POST /v1/play-sessions` when the bot moves first, `…/moves`, `…/resume` and
`…/opponent-move`) return 503 with
`detail = {code: "bot_play_unavailable", message, reason}`. `reason` is the
`EngineCapabilityError` text that names the missing options. The player's move
stays committed; a bot-first session is not created. The web client shows
that bot play is unavailable under the active engine profile.

### Measuring the strength of the Arasan ladder

The [`ladder_strength.py`](../benchmarks/engines/ladder_strength.py) benchmark plays each level against Stockfish 18 limited to an anchor `UCI_Elo`: the level's own `UCI_Elo`, raised to Stockfish's minimum of 1320. The configuration uses 10 openings, both colours, 2 rounds, 500 ms a move, and 40 games per level. Draws count half a point; the interval is a 95% Wilson score interval.

The Elo figures it computes are estimates on the Stockfish-anchor scale (`anchor + 400 * log10(score / (1 - score))`), not calibrated human ratings.

linux-5090, 2026-12-09: run `fde6292655b9`, commit `c1eb531` (clean
tree), config `benchmarks/engines/ladder_strength_linux.toml` (SHA-256
`b5f721f8…189050`), profile `config/engines/linux/arasan.toml`. Arasan v26.1
(SHA-256 `0d522d48…35617c`, network `1f98bc6c…31927`) plays Stockfish 18
(SHA-256 `e16866e0…85b73d`), one thread each. The records are
`benchmarks/engines/results/ladder_strength_20261209_040258.jsonl` (320
games); the manifest and the generated summary are the `.manifest.json` and
`.md` files next to it.

| Level | `UCI_Elo` sent | Anchor | W-D-L | Score | Estimated Elo vs Stockfish (95%) |
| --- | --- | --- | --- | --- | --- |
| 1 | 1000 | 1320 | 0-1-39 | 0.013 | 561 (167 to 955) |
| 2 | 1200 | 1320 | 0-0-40 | 0.000 | below what anchor 1320 can measure |
| 3 | 1400 | 1400 | 0-2-38 | 0.025 | 764 (459 to 1068) |
| 4 | 1600 | 1600 | 1-3-36 | 0.062 | 1130 (920 to 1339) |
| 5 | 1800 | 1800 | 1-3-36 | 0.062 | 1330 (1120 to 1539) |
| 6 | 2000 | 2000 | 11-4-25 | 0.325 | 1873 (1760 to 1986) |
| 7 | 2200 | 2200 | 17-5-18 | 0.487 | 2191 (2085 to 2297) |
| 8 | 2500 | 2500 | 34-5-1 | 0.912 | 2907 (2725 to 3089) |

Levels 1 to 6 play below the `UCI_Elo` they are sent (1 to 5 far below),
level 7 plays at it, and level 8 plays above it. No game reached the ply
limit. Levels 1 to 3 score at most one draw in 40 games: a level below
Stockfish's minimum `UCI_Elo` of 1320 needs a weaker reference before it can
be measured.

Both engines stop each move on their own clock (`movetime` 500 ms), so a
paused process would lose search time. The machine's thermal guard
(SIGSTOP at 55 °C) logged no pause during the run. The harness stopped the
run once after 249 games; `--resume` checked the manifest and played the
other 71 games under the same run id.

The ported run `ladder_strength_20261127_231952.jsonl` (run `3c32f49e7444`,
the earlier repository's commit `2b640f76e914`) measured the same profile.
On levels 4 to 8 its estimates differ from this run by 20 to 167 Elo. Four
of them lie inside this run's 95% interval; level 7 does not (2358 then,
2191 now).
[Rebuild either summary from the stored games](../benchmarks/engines/PORTED.md).

## Chess variants

Spot64 reads variant positions with python-chess's variant boards: crazyhouse, three-check (`3check`), atomic, antichess, king of the hill, horde and racing kings. Searching a position requires an engine that declares the variant. [Variants](#variants) describes engine selection, Fairy-Stockfish and the compatibility probe.

- **API.** `POST /v1/analysis/position` takes an optional `variant` (the names
  above; default `chess`). The FEN is parsed under that variant's rules: a FEN
  that is not a position of the variant is a 422 before any engine access. The
  reply names the variant it was searched under. The explanation endpoint
  covers standard chess only and rejects any other `variant` with 422.
- **Engine check.** Before any search (see "How the variant is selected"),
  Spot64 compares the board's variant with the engine's declared variants:
  the `UCI_Variant` choices over UCI, or the `variants` feature over XBoard,
  where antichess is `giveaway`. An undeclared variant is an
  `EngineCapabilityError`, answered as 503 `engine_capability_unavailable`
  whose `reason` names the variant and Fairy-Stockfish. Without the check
  python-chess raises a plain `EngineError`, which the endpoint reports as a
  generic analysis failure.
- **Hint cache.** The cache key includes the variant: the same FEN is a
  different position under another variant's rules.
- **Not covered.** Diagnosis, lessons, puzzles, the narrator's explanations,
  bot play and position health read standard chess only.
- **Tests.** The tests use the fake UCI engine
  (`tests/fixtures/engines/fake_uci.py`, `FAKE_UCI_VARIANTS`), which plays by
  python-chess; no test runs Fairy-Stockfish. The probe in "Variants" runs it
  directly, not through Spot64's endpoints.
- **Variant games.** A PGN with a supported `Variant` tag is stored with its
  variant. Game analysis, review and backfill refuse it with 409
  `variant_not_covered`; the web import says the game is saved and not
  analysed, and Your Games labels it "<variant>, not analysed".

## Stockfish-specific assumptions outside the engine provider

Found with `grep -rn -i stockfish src/` plus review of score, limit and option
handling. "Profile-driven" means the code constructs `StockfishConfig()`, which
is now `EngineConfig` and reads the active profile.

| Location | Assumption | Status |
| --- | --- | --- |
| `api/app.py:74` | Pools built from `StockfishConfig()` | Profile-driven. |
| `chess/analysis/jobs.py:131,470`, `api/learning.py:141`, `cli/analyse.py:46` | Per-call `StockfishAdapter(StockfishConfig())` | Profile-driven. |
| `chess/analysis/orchestration.py`, `reuse.py`, `learning/exercises/sound_moves.py` | Import `EngineAdapter` protocol from `providers.stockfish.adapter` | Engine-neutral protocol; also exported from `providers.engine.adapters`. |
| `providers/stockfish/identity.py` | `engine_name` fallback `"Stockfish"`; networks only `EvalFile`/`EvalFileSmall` | Fallback is now the executable stem; `WeightsFile` added. Stockfish identity unchanged. |
| `providers/stockfish/pool.py` (before this change) | `Skill Level`/`UCI_LimitStrength`/`UCI_Elo`/`Threads`/`Hash` sent unconditionally | Sent only when declared; profile options validated. |
| `chess/opponents/bot_policy.py` | Configures `Skill Level 20`, `UCI_LimitStrength`, `UCI_Elo 1320`; error text names Stockfish | Stockfish-only; pool converts the failure into `EngineCapabilityError`. |
| `chess/opponents/stockfish_opponent.py` | Legacy path clamps strength to 0–20 `Skill Level`; non-pool path calls `popen_uci` and sets Stockfish options directly | Stockfish-only. |
| `api/play.py:51,69–74,248–262`, `chess/games/play_session_service.py:100–162`, `chess/games/participants.py:28–39`, `api/data_lifecycle.py:1989`, `api/strength.py:29–122` | Opponent provider name `"stockfish"`, display names "Stockfish (level …)", strength cohorts | Opponent labels; unchanged (Stockfish-only opponents). |
| `chess/games/clocks.py:266–285` | Clocked opponent uses `StockfishOpponentProvider(StockfishConfig())` | Same as opponents. |
| `learning/tolerance.py:11` | `win_probability` uses a logistic curve on `score_cp` | Fitted to Stockfish; divides `score_cp` by the profile's `engine.score_scale` first (`stockfish_cp`). Ethereal and Berserk declare a `Normalize` option (default on); other engines' scales can differ. |
| `chess/analysis/orchestration.py` (`white_cp`, fast-pass swing 150 cp), `learning/evidence/composer.py`, `learning/diagnosis/arbitration.py` ("Eval drop >= 2.0"), `coach_interruption.py` (200 cp), `learning/sparring.py` (300 cp), `learning/pattern_recurrence.py` (150 cp) | Centipawn thresholds and mate-to-score mapping | Compared on Stockfish's scale through `engine.score_scale` (see its entry above); mate scores are not scaled. |
| `chess/analysis/review.py:12` (`REVIEW_NODES = 10_000`), hint 200k nodes / 1.5 s, focused-pass nodes, `learning/evidence/composer.py` (mate source `nodes == 1_000_000`) | Node budgets sized for Stockfish's nodes/second | Hint budget overridable per profile; every budget scales by `engine.node_scale` for engines with slow nodes (Lc0, Maia-3). |
| `learning/exercises/exact_replay.py:42` | `Verification(engine="stockfish")` label | Label only; does not record the actual engine. Follow-up. |
| `learning/evaluation/tactics_holdout_protocol.py:18`, `motif_holdout_protocol.py:30`, `lichess_themes.py:718` | Measurement protocols pinned to "Stockfish 19" | Intentional: frozen evaluation protocols. |
| `cli/serve.py` | Checks the active profile's binary: `stockfish` on `PATH` (or `SPOT64_STOCKFISH_PATH`) for the default profile, the profile's `binary_path` otherwise | Profile-driven; the error names the profile that needs the missing binary. |
| `cli/main.py:27`, `cli/bots.py` | `calibrate --stockfish` and calibration output | Calibration is Stockfish-only by design. |
| `Dockerfile`, `scripts/build-server.py`, `spot64-server.spec`, desktop shell | Bundle Stockfish 18, Caissa 2.0 and Arasan 26.1 with their networks, plus classical Stockfish 11 for coaching. The shell passes `SPOT64_STOCKFISH_PATH` and `SPOT64_BUNDLED_ENGINES_DIR`. | A fresh install selects Stockfish 18 and Arasan ([Which engines an install uses](#which-engines-an-install-uses)). Stockfish 11 checks supported coaching ideas on demand. |
| `SPOT64_ENGINE_POOL_*` | Pool sizes | Engine-neutral. |

## Building a second engine

No C toolchain is assumed. The following build commands use Zig 0.17.1's bundled clang on Windows 11 x64 (`uv tool run --from ziglang python -m ziglang cc`, target `x86_64-windows-gnu`, AVX2 flags) and place executables in `~/.local/opt/engines/`:

| Engine | Commit | Build |
| --- | --- | --- |
| Ethereal 14.40 | `0e47e9b` | `cc -std=gnu11 -O3 -DNDEBUG -DUSE_NNUE=0 -DUSE_POPCNT -DUSE_PEXT -DUSE_AVX2 -mavx2 -mfma -mbmi2 -mpopcnt src/*.c src/pyrrhic/tbprobe.c -lpthread -lm` (classical evaluation; no network download) |
| Berserk 20261114 | `1d2354d` | makefile `SRC` list with `-DEVALFILE="berserk-6fd12bbd95c8.nn"` (network downloaded from `jhonnold/berserk-networks`, SHA-256 prefix verified, embedded) |
| Obsidian dev-16.15 | `720614a` | `c++ -std=c++17 -O3 -DEvalFile="net89perm.bin" src/*.cpp` + `src/fathom/src/tbprobe.c` |
| Koivisto 9.2 | `6de225a` | `c++ -std=c++17 -O3 -DEVALFILE="../networks/default.net"` over `src_files/*.cpp`, networks submodule |

Then point a profile at the binary (for example `config/engines/ethereal.toml`)
and set `SPOT64_ENGINE_CONFIG`. `tests/integration/test_second_engine.py` runs a
stored game through the production analysis job and the hint pool with
Ethereal (or `SPOT64_TEST_SECOND_ENGINE`). Outside CI it skips when no binary
exists.

Tests never read the developer's engine selection: an autouse fixture in
`tests/conftest.py` removes `SPOT64_ENGINE_CONFIG`, `SPOT64_LADDER_ENGINE_CONFIG`
and `SPOT64_STOCKFISH_PATH` before every test, so tests that run Stockfish use the `stockfish` on `PATH`.
A test that needs a profile or a Stockfish path sets it itself.
`SPOT64_TEST_SECOND_ENGINE` is a test input and is kept.

### How CI provides the second engine

CI does not build a second engine. The `Run repository quality gate` step in
`.github/workflows/ci.yml` sets `SPOT64_TEST_SECOND_ENGINE` to
[`tests/fixtures/scripted_uci_engine.py`](../tests/fixtures/scripted_uci_engine.py):

| Property | Value |
| --- | --- |
| `id name` | `Spot64 Scripted UCI Fixture` (does not start with `Stockfish`) |
| Declared options | `Threads`, `Hash`, `MultiPV` only (no `Skill Level`, no `UCI_Elo`) |
| Moves and scores | Legal moves only; two-ply material search; `mate 1` for a mating move |
| Each `info` line | `depth`, `seldepth`, `multipv`, `score`, `nodes`, `pv` |
| Engine identity | The `sha256:` digest of the script file, so its rows never match Stockfish rows |

The fixture checks the configuration path, the stored line fields and cache
separation. It does not check chess strength or the score scale of a real engine.

With `CI` set (GitHub Actions sets it), the tests do not skip. A missing second
engine or Stockfish fails both tests. A `SPOT64_TEST_SECOND_ENGINE` path that is
not a file fails the tests everywhere.

Why not Ethereal in CI: the Ethereal build above (commit `0e47e9b`, classical,
`gcc -O3 -DUSE_POPCNT`) passes both tests locally. On the GitHub `ubuntu-latest`
runner (AMD EPYC 9V74) the same build crashed with a segmentation fault on its
first `go`. The engine pool then did not shut down, and the job hung for 45 minutes.
An `-O1` ASan build did not crash there, so the cause is not found.

Run the test locally against a real engine:

```bash
commit=0e47e9b67f345c75eb965d9fb3e2493b6a11d09a
curl -fL -o ethereal.tar.gz "https://github.com/AndyGrant/Ethereal/archive/$commit.tar.gz"
echo "46ac749697f33271c24afb0d501092ab4f3b6986b37573f6c42cd728d34766bf  ethereal.tar.gz" | sha256sum --check
mkdir ethereal && tar -xzf ethereal.tar.gz -C ethereal --strip-components=1
(cd ethereal/src && gcc -std=gnu11 -O3 -DNDEBUG -DUSE_NNUE=0 -DUSE_POPCNT -mpopcnt *.c pyrrhic/tbprobe.c -lpthread -lm -o ../../Ethereal)
SPOT64_TEST_SECOND_ENGINE="$PWD/Ethereal" uv run pytest tests/integration/test_second_engine.py
```

Run it against the CI fixture:

```bash
SPOT64_TEST_SECOND_ENGINE="$PWD/tests/fixtures/scripted_uci_engine.py" uv run pytest tests/integration/test_second_engine.py
```

## Comparison of open-source UCI engines

The [`compare_engines.py`](../benchmarks/engines/compare_engines.py) benchmark and [`engines.toml`](../benchmarks/engines/engines.toml) configuration use five fixed positions, 1,000,000 nodes, MultiPV 3, one thread, 64 MB hash, `UCI_ShowWDL` on where declared, and a fresh game per position. PV length depends on the node budget and when each engine sends its last `info` line. The benchmark compares variation length and detail, not playing strength. Neural and alpha-beta engines' nodes are not directly comparable.

Measured on 2026-11-25 (`benchmarks/engines/results/results_20261125_224843.jsonl`); one run on one Windows machine, so variation length and detail only. The records hold no commit, configuration digest or binary digest. These results were recorded before the project moved to this repository; the commits they name are not in its history.

| Engine | Licence | UCI | MultiPV | WDL | Strength options | PV length per line: start / Ruy Lopez / Kiwipete / Lucena / mate-in-one | Median PV length | Median depth / seldepth |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Stockfish 18 | GPL-3.0 | yes | yes | with `UCI_ShowWDL` | Skill Level, UCI_LimitStrength, UCI_Elo | 21-16-18 / 25-1-16 / 19-26-17 / 18-13-14 / 1-23-23 | 18 | 19 / 33 |
| Ethereal 14.40 (classical) | GPL-3.0 | yes | yes | no | none | 16-18-17 / 17-14-16 / 17-18-17 / 29-32-29 / 1-15-19 | 17 | 15 / 29 |
| Berserk 20261114 | GPL-3.0 | yes | yes | with `UCI_ShowWDL` | none | 18-19-21 / 15-18-17 / 13-21-24 / 22-22-32 / 1-21-20 | 20 | 18 / 24 |
| Obsidian dev-16.15 | GPL-3.0 | yes | yes | no | none | 2-18-4 / 1-4-20 / 2-5-3 / 25-25-1 / 1-22-18 | 4 | 17 / not reported |
| Koivisto 9.2 | GPL-3.0 | yes | **no** | no | none | 17 / 17 / 27 / 33 / 1 | 17 | 19 / 27 |

Start a new comparison with `uv run python -m benchmarks.engines.compare_engines benchmarks/engines/engines.toml`.
The configuration names Windows executables. Missing binaries are recorded as
"not installed". `--resume <results.jsonl>` continues an interrupted run. It
first compares the run identity in `<results>.manifest.json` (commit and dirty
state, config digest and settings, each executable, network and UCI option)
and refuses any difference before it writes output. The benchmark refuses to
append to a tracked file.

## Engine compatibility set

[`benchmarks/engines/compat.py`](../benchmarks/engines/compat.py) runs every
engine in [`compat.toml`](../benchmarks/engines/compat.toml) through Spot64's
own features, each at its production entry point and budget, and records one
of: `works`; `violation` (any analysis the feature searched, hints included,
breaks an [engine evidence rule](engine-evidence.md), or python-chess dropped
a PV it could not read; listed in `violations`, even if the feature then
failed or met a missing capability); `unavailable` (an `EngineCapabilityError`,
with its exact reason, which the API returns as 503
`engine_capability_unavailable`); `blocked` (the focused pass, when game
analysis did not work); `error` (any other exception: a bug). The bot ladder
and the Skill Level opponent search only to choose a move, never stored as an
analysis, so the evidence rules do not cover their searches. Each engine is
selected through its profile in
[`config/engines/compat/`](../config/engines/compat/), as a user selects it.

```
uv run python -m benchmarks.engines.compat benchmarks/engines/compat.toml
uv run python -m benchmarks.engines.compat benchmarks/engines/compat.toml --only Lc0
uv run python -m benchmarks.engines.compat CONFIG --resume RESULTS.jsonl
```

A run writes its identity to `<results>.manifest.json` before the first
record: the commit and dirty state, the config digest, the node budgets, and
each engine's profile digest, executable digest, resolved network digests and
UCI options. Every record carries its `run_id`. `--resume` recomputes the
identity and refuses a different code, configuration, profile, binary or
network before it writes output; start a fresh file when an input changes.
`compat_20261209_040053` predates this check: its manifest holds no run
identity, so it cannot be resumed.

Features: `game_analysis` (fast pass, `REVIEW_NODES`), `focused_pass`
(1,000,000 nodes, MultiPV 4), `hints` (play assistance), `lesson_verification`
(MultiPV 2/4/8 widening), `analysis_board` (hint search, scored legal lines),
`bot_ladder`, `skill_level_opponent`.

Every record carries its provenance: the Spot64 `commit`, `dirty` (uncommitted
changes under `src/` or `benchmarks/`), and the SHA-256 of the profile file and
of the resolved engine binary. A profile whose binary is missing records `not
installed`.

Spot64 downloads and bundles none of these engines. Each user installs the
engine and points a profile at it.

| Engine | Source | Licence | Behaviour it stresses |
| --- | --- | --- | --- |
| Alexandria | https://github.com/PGG106/Alexandria | GPL-3.0 | no MultiPV; unusual centipawn scale |
| Minic | https://github.com/tryingsomestuff/Minic | GPL-3.0 | MultiPV capped below 8; non-standard WDL option |
| Obsidian | https://github.com/gab8192/Obsidian | GPL-3.0 | truncated PVs |
| Triumviratus | https://github.com/Tors3/Triumviratus | GPL-3.0 | network from an external file |
| Fairy-Max | Debian package `fairymax` | public domain; also GPL or MIT (see below) | XBoard only; no MultiPV, Hash or Threads |
| Fairy-Stockfish | https://github.com/fairy-stockfish/Fairy-Stockfish | GPL-3.0 | several protocols; evaluation-term trace ([traces](#evaluation-traces)) |
| Rodent V | https://github.com/nescitus/Rodent-V | GPL-3.0 | large option list; personality files |
| PZChessBot | https://github.com/kevlu8/PZChessBot | AGPL-3.0 | lower-case option names |
| Lc0 | https://github.com/LeelaChessZero/lc0 | GPL-3.0 (network licence not stated) | slow neural nodes; no Hash |
| Maia-3 | https://github.com/CSSLab/maia3 | AGPL-3.0 (weights licence not stated) | Python UCI wrapper; rating options |

Fairy-Max's licence is the notice at the top of `fairymax.c` in the Debian
source package `fairymax_5.0b.orig.tar.gz` (unchanged by the Debian patches):
"Fairy-Max 5.0 is free software, released in the public domain so that you have
my permission do with it whatever you want, whether it is commercial or not, at
your own risk. Those that are not comfortable with this, can also use or
redistribute it under the GNU Public License or the MIT License." The notice
names no GPL version. The package's `debian/copyright` gives upstream files the
custom licence `fairmyax-license` (sic), whose text is the older Fairy-Max 4.8
grant: "Fairy-Max 4.8 is free software, and you have my permission do with it
whatever you want, whether it is commercial or not." It does not mention the
GPL or MIT. Both texts add that configuring patented variants needs the patent holders' permission and that there is no warranty.

### Results

These results were recorded before the project moved to this repository; the commits they name are not in its history.

Windows smoke (windows-4080, 2026-11-27): Stockfish 18 and Ethereal 14.40 from
the comparison above, and the XBoard test engine
`tests/fixtures/engines/fake_xboard.py`. No record of this run is stored, so the table cannot be recomputed.

| Engine | game_analysis | focused_pass | hints | lesson_verification | analysis_board | bot_ladder | skill_level_opponent |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Stockfish 18 | works | works | works | works | works | works | works |
| Ethereal 14.40 | works | works | works | works | works | unavailable¹ | unavailable² |
| XBoard test engine | works | unavailable³ | unavailable³ | unavailable³ | unavailable³ | unavailable⁴ | unavailable² |

1. "The bot ladder requires UCI option(s) Skill Level, UCI_LimitStrength,
   which Ethereal 14.40 (PEXT) does not declare". The table was recorded before
   5732be7, when the reset also required `UCI_Elo`; the message quoted here is the later one.
2. "Skill Level opponent play requires UCI option(s) Skill Level, which … does
   not declare".
3. "4 analysis lines need MultiPV, which FakeXBoard 1 cannot provide over
   XBoard" (lesson verification: 2 lines).
4. As 1, plus `MultiPV`.

Linux run (linux-5090, 2026-12-09, commit `c1eb531`, clean tree): 18
engines from `benchmarks/engines/compat-linux.toml` (SHA-256 `d156df71…c3c19`)
with the profiles in `config/engines/compat/linux/`. The states are from
`benchmarks/engines/results/compat_20261209_040053.jsonl`: 126 records, every
one with `dirty: false`, the profile SHA-256 and the binary SHA-256. The
`.md` file next to it gives the reason for every `unavailable` and `blocked`
cell. `compat_20261209_040053.manifest.json` adds the config digest and each
engine's version. The binary digests equal those in
[`benchmarks/engines/linux-builds.md`](../benchmarks/engines/linux-builds.md),
which gives sources, builds and networks. Every state equals the ported
records `compat_20261127_202247.jsonl` and `compat_20261127_233522.jsonl`
(the earlier repository's commits `edda2ed` and `747152f`). The records'
`seconds` field is wall time and includes thermal pauses; no table here uses
it. This table replaces nothing above.

| Engine | Version | Protocol | node_scale | game_analysis | focused_pass | hints | lesson_verification | analysis_board | bot_ladder | skill_level_opponent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Stockfish 18 | 18 | UCI | 1 | works | works | works | works | works | works | works |
| Alexandria | 9.1.0 | UCI | 1 | works | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| Minic | 3.46 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Obsidian | 16.0 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Triumviratus | 8.1 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Fairy-Max | 5.0b | XBoard | 1 | unavailable | blocked | unavailable | unavailable | unavailable | unavailable | unavailable |
| Fairy-Stockfish | 14 | UCI | 1 | works | works | works | works | works | works | works |
| Rodent V | 1.2 | UCI | 1 | unavailable | blocked | works | unavailable | works | unavailable | unavailable |
| PZChessBot | 8.0 | UCI | 1 | works | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| Lc0 | 0.32.1 (T1 net) | UCI | 0.12 | works | works | works | works | works | unavailable | unavailable |
| Lc0 (BT4) | 0.32.1 (BT4 net) | UCI | 0.013 | works | works | works | works | works | unavailable | unavailable |
| Maia-3 | 0.1.0 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Caissa | 2.0 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Arasan | 26.1 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Stockfish 11 | 11 | UCI | 1 | works | works | works | works | works | works | works |
| Ethereal | 14.40 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Berserk | 14 | UCI | 1 | works | works | works | works | works | unavailable | unavailable |
| Koivisto | 9.0 | UCI | 1 | works | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

- `unavailable` on the multi-line features (Alexandria, PZChessBot, Koivisto):
  "N analysis lines need the UCI option MultiPV, which … does not declare".
- `bot_ladder` and `skill_level_opponent` are `unavailable` on every engine
  without `Skill Level` (and, for the ladder, `UCI_LimitStrength`); Stockfish 18,
  Stockfish 11 and Fairy-Stockfish declare them.
- Fairy-Max: "does not declare the XBoard setboard feature", so no feature runs
  and `focused_pass` is `blocked`.
- Rodent V ignores `go nodes N`; with the profile's `search_deadline_s = 30`
  its node-only searches (`game_analysis`, `lesson_verification`) are
  `unavailable` after 30 s and `focused_pass` is `blocked`. Hints and the
  Analysis Board have a time limit and work.
- Arasan 26.1 stops after about 6k nodes for any N and Maia-3 ignores node
  limits, so their node-budget features `work` with less search than asked
  (see [Follow-ups](#follow-ups)).
- Lc0's `node_scale` is measured nodes per second against Stockfish 18 (T1
  0.12, BT4 0.013); Maia-3 stays at 1.

The Linux configuration uses the profiles in `config/engines/compat/linux/`. Build instructions, sources, and profiles are described in [`benchmarks/engines/linux-builds.md`](../benchmarks/engines/linux-builds.md).

## Evaluation traces

Some classical engines print a breakdown of their evaluation for the UCI
command `eval`: material, pawns, mobility, king safety and other parts, for
White and for Black. Spot64 can read that table as a second factor source and
compare it with its own factor module
([`explanations/factors`](../src/spot64/explanations/factors/__init__.py)).

A profile says that its engine prints a trace with a `[trace]` table. Spot64
never assumes it. Without the table, reading a trace raises
`EvalTraceUnavailableError` (an `EngineCapabilityError`, kind `no_eval_trace`).
The same error comes for a variant board, for a side in check (the engines print
no table there), and when the output is not a whole table:

- there is no table of that format;
- the table stops early, or its rows are not exactly the rows that a supported
  version prints, in that order. A release of Stockfish or Fairy-Stockfish is
  checked against its own rows;
- the total row's White and Black cells are not as printed;
- a value is missing where the engine always prints one, is not a finite number,
  or is over 1000 pawns;
- the engine prints more than 256 KB on either stream;
- the engine gives no `id name`. The profile's name is only an alias, so it is
  never used as the source.

Spot64 never returns part of a trace.

```toml
[engine]
name = "stockfish-11"
binary_path = "/path/to/stockfish11"

[trace]
format = "stockfish"
# Optional: more UCI options, sent for the trace only.
# options = { "Use NNUE" = false }
```

| Engine | Format | Licence | What the trace needs |
| --- | --- | --- | --- |
| Stockfish 2.1 to 11 | `stockfish` | GPL-3.0 | nothing |
| Stockfish 12 to 15.1 | `stockfish` | GPL-3.0 | `Use NNUE` false (set by Spot64) |
| Fairy-Stockfish | `stockfish` | GPL-3.0 | `Use NNUE` false (set by Spot64); standard chess only |
| RubiChess | `rubichess` | GPL-3.0 | `Use_NNUE` false (set by Spot64) |
| Vajolet2 | `vajolet` | GPL-3.0 | nothing: its trace is always classical |
| Rodent V | `rodent` | GPL-3.0 | run from its own folder (Spot64 starts it there) |
| Laser | `laser` | GPL-3.0 | nothing; the table goes to standard error, and Spot64 reads it there |

Every row is tested against a recorded output of a real build. For
Stockfish 2.1 to 15.1 those are 2.1, 8, 11 and 15.1; the row names of the other
versions were read from their source (`sf_2.1` to `sf_15.1`).
Stockfish 16 and later have no classical evaluation, so they print no table.
Ethereal, Stash, Weiss and Berserk need a tuner build to print one, so they are
not supported.

Spot64 bundles none of these engines. The user installs the engine and points
a profile at it. The trace runs in its own short process: `uci`, the trace
options, `position fen`, `eval`, `quit`, with a 10-second bound, and 2 more
seconds at most to stop the engine. It never uses
the analysis pools, so the trace options never reach the analysis engine.

What Spot64 keeps from a trace:

- every row of the table, in pawns, from White's point of view (Rodent V and
  Laser print centipawns; Spot64 divides by 100);
- the engine's `id name` (its name and version) as the source;
- the final evaluation, where the engine labels it "white side" (Stockfish) or
  "From White's point of view" (Rodent V).

Each trace stays apart from the factor module's values, under its own source,
and is never merged into them. Rows map to the factor module's groups: for
example, Knights, Bishops, Rooks and Queens are Pieces, King safety is King,
and Initiative (Stockfish 11) is Winnable. A row with no group (Rodent V's
Other, Fairy-Stockfish's Variant) keeps its own name only.

### Cross-check report

The report lists each position and group where the trace and the factor module
point in opposite ways, for the middle game and the end game. A value under
0.05 pawns has no sign.

The report states the unit of each source. The factor module's pawn is 206
internal units. Stockfish 15.1 prints its values divided by 361, not by its own
end-game pawn (208) as Stockfish 12 to 15 do. The report multiplies its values
by 361 / 206, so both columns and the 0.05 pawn limit are in the factor module's
pawns. The other engines print pawns of their own, and the report does
not convert them.

The end-game value of the `Winnable` row (Stockfish 12 to 15.1 and
Fairy-Stockfish) includes the end-game scale factor. The report puts the factor
module's own scale factor into its Winnable value for that row.
Stockfish 11's `Initiative` row has no scale factor, so its value is compared
without one.

```
uv run python -m spot64.explanations.trace_check --profile engine.toml --fens positions.txt
```

`positions.txt` has one FEN per line. A position counts as compared only with a
whole trace. Positions with a side in check, with a damaged or missing table, or
where the engine does not answer in time are listed as skipped, with the reason.
The report also names the groups that a trace does not print.

Run on linux-5090 (2026-12-09, commit `f094da4`, a clean tree) over the 324
positions of `tests/fixtures/factors/positions.json`, in file order (#9). Of
those positions, 34 are in check and skipped. The units and the `Winnable`
row are compared as described above.

| Engine | Positions compared | Positions with a sign disagreement | Group rows |
| --- | --- | --- | --- |
| Stockfish 11 | 290 | 13 | 14 |
| Fairy-Stockfish 14 | 290 | 19 | 20 |
| Rodent V 1.2 | 290 | 190 | 345 |
| Stockfish 2.1 | 290 | 195 | 401 |
| Stockfish 8 | 290 | 119 | 169 |
| Stockfish 15.1 | 290 | 13 | 13 |
| RubiChess 20261103 | 289 | 219 | 413 |
| Vajolet2 3.2 | 280 | 202 | 392 |
| Laser 1.8 beta | 281 | 204 | 472 |

[RubiChess](https://github.com/Matthies/RubiChess), [Vajolet2](https://github.com/elcabesa/vajolet) and [Laser](https://github.com/jeffreyan11/laser-chess-engine) print no table for some end games, where a
shortcut gives the evaluation (for example a known draw or a clear win).
The report lists those positions as skipped: 1 for RubiChess, 10 for
Vajolet2 and 9 for Laser. No engine failed to answer in time.

Each count is the same as the last one recorded before the project moved to
this repository (2026-11-28 and 2026-11-29, commits `543f74f` and `94a4524`
of the earlier repository).

The exact inputs of the run:

- Positions: `tests/fixtures/factors/positions.json` with SHA-256
  `f0002e5bbd16e78ae9185191049ed00f8bc99e81cc25af58a34ae4490979eac5`. To
  prepare the input for `--fens`, run
  `jq -r '.positions[].fen' tests/fixtures/factors/positions.json > positions.txt`.
- Engines: the binaries below, also listed in the
  [fixture README](../tests/fixtures/engine_traces/README.md). The builds of
  Stockfish 11, Fairy-Stockfish 14 and Rodent V 1.2 are in
  [`benchmarks/engines/linux-builds.md`](../benchmarks/engines/linux-builds.md).
- Profiles: `name`, `binary_path` and the `[trace]` format of the table above.
  They set no other options, so Spot64 sent only `Use NNUE` or `Use_NNUE` false.
  Rodent V's profile points at the binary; Spot64 starts it in its own folder.

| Engine | Binary (under `~/.local/opt/engines`) | SHA-256 |
| --- | --- | --- |
| Stockfish 11 | `stockfish11/stockfish11` | `4d3ae69a83fe356e9a20e33bbbebbec839e7f122e9048d4a182c0a21f1049474` |
| Fairy-Stockfish 14 | `fairy-stockfish/fairy-stockfish_x86-64` | `ab6b85823152e78654092dc2fbb154956a559c6ef0455d728268544390ee150f` |
| Rodent V 1.2 | `rodent-v/rodent_v` | `9987fb98c14ea21d8667a57f68175e9503048980af27d57f025ee9e00142e55f` |
| Stockfish 2.1 | `stockfish2.1/stockfish` | `70feeb4a857d1821cbbdc0291ab259df51857220345f8a53342f1d6df3df4242` |
| Stockfish 8 | `stockfish8/stockfish` | `69b96d34a2fd4094ac82958f447619f3b971193ab69df451a4ad32c6c82431c9` |
| Stockfish 15.1 | `stockfish15.1/stockfish` | `8cc39c1c5a6026c336a452a69b5fa9e3af99b42d5ae40ec0c6b24b0ed3a83b14` |
| RubiChess 20261103 | `rubichess/RubiChess` | `bb47b63605134af573338c202dfa0421a8fa233eecf85df544de1799089afc2a` |
| Vajolet2 3.2.0 | `vajolet2/Vajolet` | `22f96fa9fd7962ea2af7293116f2ec2075ac02bec28fdd2bd16870504d3524fa` |
| Laser 1.8 beta | `laser/laser` | `b84ea8aab57f61c55ea7c8764f7bd9c977a0f84fd8fde61724b8a750bf98f4b1` |

The raw reports of this run are not stored; the inputs above reproduce them.

The same run collected the Stockfish 11 factor comparison again
([`tests/fixtures/factors/sf11_comparison.md`](../tests/fixtures/factors/sf11_comparison.md)).
Its 324 traces equal the ported ones, and
`tests/fixtures/factors/sf11_trace.json` now records the commit and the
SHA-256 of the binary, the positions and the script.

The test fixtures are in
[`tests/fixtures/engine_traces/`](../tests/fixtures/engine_traces/README.md).
Each file is a recorded output of a real build. The README lists the build
commit and command of each engine, or the release for Fairy-Stockfish 14. The
exact `ARCH=` argument of the Stockfish 11 build was not kept.

### Assess a fresh position against the reviewed groups

From the repository root, give Stockfish 11 a starting FEN and, when available,
the moves played since that position. For example, this replays registry position
12 with its six moves of history:

```sh
uv run python -m spot64.explanations.reviewed_groups --engine /path/to/stockfish11 \
  'r2q1rk1/1p1bbpp1/p3pn1p/8/Pn1P3B/2N2N2/1P2QPPP/1BR2RK1 b - - 8 17' \
  --moves d7c6 f1d1 f6d5 h4g3 a8c8 f3e5
```

The JSON result gives the 13 factors in pawns, the depth-12 score in centipawns
from White's point of view, and the full legal line in UCI notation. This example
scores −54 and belongs to group 53. Python callers can pass a board with its move
stack to `await assessment(binary, board)` in the same module.

Each assessment starts Stockfish 11 with a fresh hash, one thread, 16 MiB of hash,
zero contempt and analysis mode enabled. It blends each row of the static
evaluation table by game phase and divides the blended factors by the signed
search score in pawns for group assignment. Scores strictly between −50 and +50 cp
are set aside. Positions outside the fitted parent group and positions without
a usable assessment also return a null group and a reason.

## Follow-ups

- Separate the opponent engine from the analysis engine (app/play wiring) so a
  non-Stockfish analysis profile keeps Stockfish bot play.
- `exact_replay.py` should record the actual engine name in `Verification`.
- The bot ladder fails on engines with MultiPV but no strength controls
  (Ethereal): it requires the Stockfish reset options even where the engine is
  always at full strength.
- The pool-less legacy Skill Level opponent (`stockfish_opponent.py`) still
  starts the engine with `popen_uci` and sets `Hash` unconditionally.
- The bot ladder's node-limited MultiPV search and Skill Level play do not
  go through the search deadline yet; `[limits]` accepts only `hint`.
- The legacy Skill Level opponent (sessions without `bot_level`) has no
  `UCI_Elo` path; it still needs `Skill Level`.
- A bot game open when `[ladder]` or the engine changes cannot continue (see
  the ladder section); it stays in its recorded cohort, and the player starts
  a new game.
- An engine that stops far short of `go nodes N` can report `works` in the compatibility benchmark while performing less search than requested.
- Profiles have no working directory, environment variables or command-line
  arguments (Rodent V, Triumviratus and Maia-3 need wrapper scripts on Linux),
  and option values get no `~` expansion (both Lc0 profiles use a wrapper that
  passes `--weights` from `$HOME`).

## Variants

This section describes engine selection for the variants Spot64 recognizes.

### Engines

| Variant | python-chess board | `UCI_Variant` |
| --- | --- | --- |
| Crazyhouse | `CrazyhouseBoard` | `crazyhouse` |
| Three-check | `ThreeCheckBoard` | `3check` |
| Atomic | `AtomicBoard` | `atomic` |
| Antichess | `AntichessBoard` | `antichess` |
| King of the hill | `KingOfTheHillBoard` | `kingofthehill` |
| Horde | `HordeBoard` | `horde` |
| Racing kings | `RacingKingsBoard` | `racingkings` |

An engine must declare the corresponding value in its `UCI_Variant` option to support a variant.

Fairy-Stockfish (https://github.com/fairy-stockfish/Fairy-Stockfish) is
GPL-3.0. Spot64 does not download or bundle it: the user installs the release
binary and points a profile at it, for example
[`config/engines/linux/fairy-stockfish.toml`](../config/engines/linux/fairy-stockfish.toml)
(`fairy-stockfish_x86-64` in `~/.local/opt/engines/fairy-stockfish/`). Spot64 has no bundled variant engine.

### How the variant is selected

The board selects the variant. python-chess sends `UCI_Variant` before every
search from the type of the board it is given (`CrazyhouseBoard` sends
`crazyhouse`) and raises `EngineError: cannot set UCI_Variant which is
automatically managed` when a caller sets it. `UCI_Variant` is therefore one
of the Spot64-managed options a profile may not set (see the rules above);
a variant engine's profile is an ordinary profile. Before a search, read the
values the engine declares (`engine.options["UCI_Variant"].var`). Without
that check python-chess raises `EngineError` ("engine does not support
UCI_Variant" for an engine without the option, "invalid value for combo option
'UCI_Variant'" for a value it does not list), not a capability message.

### Probe method

[`benchmarks/engines/variants_probe.py`](../benchmarks/engines/variants_probe.py)
analyses the start position and two or three fixed positions per variant,
including crazyhouse positions with pieces in hand and three-check positions
after checks (one where the side to move has a check left that wins). Each
search: 300,000 nodes, MultiPV 3, one thread, 16 MB hash, a fresh game per
position. The probe never sets `UCI_Variant`; a variant the engine does not
list is recorded as `not declared` and not searched. Every move of each raw
`pv` the engine sent is replayed on the python-chess variant board; an empty
`pv` counts as not legal (python-chess itself drops a `pv` it cannot play, so
its parsed lines cannot show an illegal move).

linux-5090, 2026-12-09, commit `c1eb531` (clean tree), Fairy-Stockfish 14
release binary `fairy-stockfish_x86-64` (SHA-256 `ab6b8582…e150f`, no
network file: `EvalFile` unset), python-chess 1.11.2, CPUs 0-47, one search
at a time. Raw records:
`benchmarks/engines/results/variants_probe_20261209_040037.jsonl` (run
`dcb580a03d8c`); the manifest (commit, config, profile and executable
digests) and the per-position table (scores included) are the
`.manifest.json` and `.md` files next to it. One run on one machine; PV
length and time are not playing strength.

The time column is the engine's own `time` from the best line's last `info`
line, not wall time; the search budget is nodes, so a thermal pause of the
process does not change the result.

| Variant | Positions | Lines per position | PV lengths in plies, per position | All PV moves legal | Engine time per position |
| --- | --- | --- | --- | --- | --- |
| Crazyhouse | start, fried-liver, alekhine, scandinavian | 3 | 14-16-17 / 2-8-12 / 2-11-11 / 13-2-11 | yes | 0.344–0.365 s |
| Three-check | start, white-two-checks, black-two-checks | 3 | 2-2-13 / 2-2-2 / 1-2-12 | yes | 0.317–0.336 s |
| Atomic | start, knight-threat, pinned-knight | 3 | 6-2-11 / 1-3-3 / 3-5-2 | yes | 0.011–0.299 s |
| Antichess | start, forced-capture, middlegame | 3; 1 in forced-capture | 15-2-16 / 12 / 12-14-2 | yes | 0.306–0.337 s |
| King of the hill | start, king-walk, italian | 3 | 11-13-10 / 10-2-13 / 14-2-14 | yes | 0.344–0.394 s |
| Horde | start, opening, pawn-wedge | 3 | 15-13-12 / 13-13-2 / 15-14-15 | yes | 0.341–0.382 s |
| Racing kings | start, race, knights-out | 3 | 13-12-2 / 9-8-13 / 11-12-9 | yes | 0.330–0.344 s |

- The forced-capture antichess position has one legal move, so it returns one
  line.
- Mates end the line: black-two-checks (`...Bb4#`, the third check) and
  knight-threat (`Nxf7`, whose explosion takes the e8 king) are `mate 1` with a
  one-ply first line, and pinned-knight is `mate 2`. Knight-threat stopped at
  49,445 nodes.
- Many lines are 2 plies long. The probe does not show why; standard-chess
  engines also return short MultiPV lines (Stockfish 18's 1-ply second line in
  the comparison above).
- Every PV length and best score equals the ported record
  `variants_probe_20261128_002851.jsonl` (commit `f10d6d6` of the earlier
  repository, CPUs 32-39).

Stockfish 18 through the same probe (`variants_probe_20261209_040047.jsonl`,
run `70633c074f09`, commit `c1eb531`, profile
`config/engines/compat/linux/stockfish-18.toml`, SHA-256 `e16866e0…85b73d`):
every position is `not declared` ("Stockfish 18 declares no UCI_Variant
option") and no search starts. The ported control
`variants_probe_20261128_002924.jsonl` has the same result.

Both 2026-12-09 manifests record CPU affinity 0-47 and batch concurrency 2
(the ported ones record CPUs 32-39). The commands were:

```
uv run python -m benchmarks.engines.variants_probe benchmarks/engines/variants_probe_linux.toml
uv run python -m benchmarks.engines.variants_probe benchmarks/engines/variants_probe_linux_stockfish.toml
```

A run writes `variants_probe_<UTC stamp>.jsonl`, its `.manifest.json` and a
`.md` summary under `benchmarks/engines/results/`; there is no resume. The
manifest records the commit and dirty flag (the whole tree, the results
directory excluded), the engine's name, executable SHA-256 and option values,
its declared `UCI_Variant` values, the config and profile SHA-256 and a config
digest over them and every position, and the python-chess version. Its digest,
`run_id`, is in every record. `--summarise` rebuilds the summary from the
manifest and records alone and re-checks every PV's legality from the
recorded FEN and moves. `tests/unit/test_variants_probe.py` covers the
`not declared` path and the legality check with a scripted UCI engine
(`tests/fixtures/engines/fake_variant_uci.py`). To replay the archived summaries,
follow the [copy and summarise commands](../benchmarks/engines/PORTED.md).

### What Spot64 lacks for variants

Not done yet:

- Narration: the explanation endpoint refuses a variant with 422.
- The variant Analysis Board cannot load a FEN or an imported variant game;
  it starts from the variant's start position.
- Game analysis (`ingest_pgn` raises `NonStandardVariantError`), review,
  diagnosis, lessons, puzzles, bot play and position health stay standard
  chess; variant games are stored, labelled and refused with 409
  `variant_not_covered`.
