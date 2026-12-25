# Configuration

Spot64 has no settings file of its own. Learners change their preferences under **Settings** in the app. Operators configure a source or Docker server through environment variables, some of which point at TOML files. The desktop app starts its server with a cleared environment and sets only the variables in [Set by the desktop app](#set-by-the-desktop-app), so the others do not reach it. Every variable below is read by the code named in its row, and an invalid value is never replaced by a default. Most stop `spot64-cli serve` at start. `SPOT64_MAIA_CONFIG`, `SPOT64_LLM_CONFIG` and the `SPOT64_LOCAL_LLM_*` limits are checked on first use and fail that request. `SPOT64_ENGINE_POOL_ENABLED` treats any value other than `0`, `false`, `no` or `off` as on.

The desktop app sets its own server variables (marked *desktop*). Do not set those yourself.

## Server and data

| Variable | Default | Effect | Read in |
| --- | --- | --- | --- |
| `SPOT64_DATABASE_URL` | `sqlite:///database.db` in the working directory | SQLAlchemy URL of the database. Blank is an error. Example: `sqlite:////absolute/path/to/spot64.db`. The desktop app sets it to `spot64.db` in its data directory. `spot64-cli narrator stats` reads the same database. | `persistence/database.py`, `cli/narrator_stats.py` |
| `SPOT64_DATA_DIR` | puzzles: the SQLite database's directory, else `./data`; narrator: `./data`; endgame tables: bundled only if unset | Where `spot64-cli puzzles import --download` saves the puzzle file, where `spot64-cli narrator install` downloads the model (`<dir>/narrator`), and where Spot64 checks for extra endgame tables (`<dir>/tablebases`). The desktop app sets it to its data directory (*desktop*). | `cli/puzzles.py`, `cli/narrator.py`, `providers/engine/tablebase.py`, `desktop_server.py` |
| `SPOT64_WEB_DIST` | `apps/spot64-web/dist` in the checkout | Directory of the built web client that `spot64-cli serve` serves. The Docker image sets it to `/app/web`. | `api/web.py` |
| `SPOT64_ANALYSIS_DAILY_QUOTA` | `50` | Games per player per day whose analysis starts at once. Later games queue round-robin across players; none are rejected. `0` queues every game. | `chess/analysis/admission.py` |

`spot64-cli serve` takes `--host` (default `127.0.0.1`), `--port` (default `8001`) and `--no-browser`. Spot64 is built for loopback use only; it is not a hardened LAN or hosted server.

Where the desktop app keeps its data on each system is listed in the [user guide](user-guide.md#desktop-first-run-and-data).

## Engines

| Variable | Default | Effect | Read in |
| --- | --- | --- | --- |
| `SPOT64_ENGINE_CONFIG` | unset | Absolute path of an engine profile (TOML) for analysis, hints and grading. | `providers/engine/config.py` |
| `SPOT64_LADDER_ENGINE_CONFIG` | unset | Absolute path of a second profile that plays the bot ladder's moves. Unset, the bots use the analysis engine. | `providers/engine/config.py` |
| `SPOT64_STOCKFISH_PATH` | `stockfish` on `PATH` | Stockfish binary used when no profile is selected. | `providers/engine/config.py` |
| `SPOT64_BUNDLED_ENGINES_DIR` | unset | Directory of bundled engine profiles. The desktop app and the Docker image set it; a new install then records which engines it uses. | `providers/engine/install_defaults.py` |
| `SPOT64_ENGINE_POOL_ENABLED` | on | `0`, `false`, `no` or `off` starts a fresh engine process for each call instead of reusing pooled engines. | `providers/stockfish/pool.py` |
| `SPOT64_ENGINE_POOL_INTERACTIVE_CONCURRENCY` | `2` | Engines kept for live bot moves and on-demand review. At least 1. | `providers/stockfish/pool.py` |
| `SPOT64_ENGINE_POOL_BATCH_CONCURRENCY` | CPUs − interactive engines − ladder threads − 1, at least 2 | Engines for game analysis. At least 1. | `providers/stockfish/pool.py` |

The profile format, the bundled engines and which engines a new install uses are in [Analysis engines](engines.md#selecting-an-engine).

## Opponents

| Variable | Default | Effect | Read in |
| --- | --- | --- | --- |
| `SPOT64_MAIA_CONFIG` | unset | Absolute path of a Maia configuration (TOML) naming `lc0` and operator-owned checkpoints. Unset or invalid, the server still starts and the first Maia bot move fails with HTTP 500. | `api/play.py`, `chess/games/play_session_service.py` |

The file format and the checks are in [Maia opponents](maia.md#configure-spot64).

## Explanation wording

Built-in explanations need no model. Local wording is turned on by the learner under **Settings → Downloads → Local explanations** ([user guide](user-guide.md#optional-local-explanation-wording)); an operator can instead fix the provider for every player.

| Variable | Default | Effect | Read in |
| --- | --- | --- | --- |
| `SPOT64_LLM_CONFIG` | unset | Absolute path of an `[llm]` TOML file (`template`, `ollama` or `openai` provider). When set, it overrides every player's local grant. The server does not start if the file is missing or invalid, nor with an invalid `SPOT64_LOCAL_LLM_*` value. | `explanations/settings.py`, `explanations/assembly.py`, `providers/llm/config.py` |
| `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS` | `180` | Deadline for one local explanation, model listing included; at most 600. | `providers/llm/local_ollama.py` |
| `SPOT64_LOCAL_LLM_MAX_REQUEST_BYTES` | `262144` | Largest chat request sent to the local model; 1 KiB to 16 MiB. | `providers/llm/local_ollama.py` |
| `SPOT64_LOCAL_LLM_MAX_RESPONSE_BYTES` | `262144` | Largest response body accepted; 1 KiB to 16 MiB. | `providers/llm/local_ollama.py` |
| `SPOT64_LOCAL_LLM_CONTEXT_TOKENS` | `4096` | Context size sent as `num_ctx`; 4096 to 131072. A request may use 2,048 tokens less than this; a longer one uses the built-in wording. | `providers/llm/local_ollama.py` |

The `[llm]` format, the default narrator model and context limits are in the [narrator pipeline](narrator-pipeline.md#local-ollama-limits).

## Set by the desktop app

The desktop shell starts the server with `SPOT64_PORT`, `SPOT64_SHELL_TOKEN`, `SPOT64_APP_VERSION`, `SPOT64_DATA_DIR`, `SPOT64_BUNDLED_ENGINES_DIR` and `SPOT64_STOCKFISH_PATH`. The server then sets `SPOT64_DATABASE_URL` and `SPOT64_DISTRIBUTION=desktop` itself (`desktop_server.py`). The other `SPOT64_*` names in the code (`SPOT64_SERVER_COMMAND`, `SPOT64_DEBUG_PUZZLE_URL`, `SPOT64_UPDATER_*`, `SPOT64_UPDATE_SMOKE_*`, `SPOT64_SMOKE_*`) are test and build switches, not settings.
