# Spot64 web client

The Spot64 web client is a React and TypeScript application built with Vite. It opens on Play the first time, without a form. It renders Today, computer play with bot levels/colour choice/take-back and three-step hints, PGN import, game history and per-move review with key-moment retries, Daily Training, Puzzles, Profile, Library (opening explorer and famous-game study), and the linked-student Coach dashboard. Today and Profile expose recurring patterns, daily goals, calendar streaks and tracked practice targets; Puzzles has its own rating, stable daily sets, themes and solve streak.

## Run locally

Follow the [source prerequisites](../../docs/getting-started.md#from-source) first, including Python/uv and Stockfish for the API, and Node.js/pnpm for the client. Install client dependencies from the repository root:

```sh
pnpm --dir apps/spot64-web install --frozen-lockfile
```

For the normal one-port application, build the client and serve it with the API:

```sh
pnpm --dir apps/spot64-web build
uv run spot64-cli serve --no-browser
```

Open `http://127.0.0.1:8001` manually. `--port PORT` changes the port; `SPOT64_WEB_DIST` can select a different build directory. Docker and the macOS app use the same built client.

For hot-reload development, start both servers with the root launcher:

```sh
scripts/run.sh
```

For client-only development, run:

```sh
pnpm --dir apps/spot64-web dev
```

Vite defaults to `http://localhost:5173` and proxies `/v1` requests to the API at `http://127.0.0.1:8001`; client-only development still needs that API. `/health` and the API reference at `/docs` are on the API origin, not the Vite proxy.

### Offline contributor demo

To explore the real app without your player profile, a GPU or an API key, use the same disposable server and data seed as the design picture suite. The one-time prerequisites are those above, including a local CPU Stockfish 18+ and Playwright's Chromium. From the repository root:

```sh
uv sync --locked
pnpm install --frozen-lockfile
pnpm --dir apps/spot64-web exec playwright install chromium
```

The setup commands may need the network once. With these installed (or restored from local caches), the following command needs no downloads:

```sh
DEMO_EXPLORE=1 scripts/offline-demo.sh --headed
```

Wait for the build and three game analyses to finish. Two isolated Chromium windows open: Anna has analysed reference/public-domain games and lessons, and New player has no games or lessons. The same seed imports a fourth unanalysed game, creates a coach link and installs a small CC0 mate-in-one puzzle sample. The input games and puzzle sample are fixed; generated account and game IDs, dates and actual engine responses need not be identical.

Try these paths:

- Anna: **Play**, select bot level 1 and White, start a game, and move the e-pawn. The real local engine replies.
- **Review**: open a reference game, select a key moment and expand its retry. Or open the unanalysed game to see the start-analysis state.
- **Analysis**: enter `e4` in the move field and wait for the engine's evaluation.
- **Train**: request a lesson hint; **Puzzles** also works without downloading a library.
- New player: open **Review** or **Train** for empty states. To see a real import error as Anna, import the unchanged `tests/fixtures/reference_amateur_game.pgn` again as White (it is already in Anna's games).

Resume in Playwright Inspector or stop the command with Ctrl-C to close the demo and its server. Run the demo through the launcher, which owns both processes and stops them together even while Inspector is paused. Set `DEMO_PORT=8267` if 8266 is already occupied; the launcher refuses to reuse a running server. Every run builds and imports into a fresh system temporary directory, ignores inherited `SPOT64_*` settings except `SPOT64_STOCKFISH_PATH`, and opens nonpersistent browser contexts with service workers blocked. It does not read your existing player database or browser profile. The temporary build and database remain in the system temporary directory after shutdown; they contain only this demo's data.

For the focused, unattended check, leave out `DEMO_EXPLORE=1` and `--headed`:

```sh
scripts/offline-demo.sh
```

It drives the real built web app and server: separate empty and populated players, a review retry, a keyboard analysis move, a lesson hint, a pointer move and engine reply, and a real duplicate-import rejection (HTTP 409). It checks that the displayed pages do not scroll sideways and saves screenshots under `test-results/offline-demo/` in the web client. It rejects requests to other web origins and does not substitute any API response. Inspect the pictures as well as the pass/fail result. This is not an operating-system network sandbox: do not choose explicit online operations such as account-name imports, puzzle downloads or installing a model while exploring.

The demo uses real CPU Stockfish, but no local or hosted language model, and does not measure chess strength or explanation quality. Use [offline adapter checks](../../docs/adapter-fixtures.md) for deterministic engine and model protocol failures without Stockfish or Ollama. To check other real engines or an enabled real model, start a **separate disposable** normal source app with the documented [engine profiles](../../docs/engines.md) and [model evaluation setup](../../docs/evaluation/narrator-models.md); the demo launcher deliberately clears these settings. The browser demo neither runs a native desktop shell nor exercises updater/install behaviour: use the platform-specific [release testing guide](../../docs/release-testing.md) for those checks.

## Commands

Run these commands from the repository root:

```sh
pnpm --dir apps/spot64-web build
pnpm --dir apps/spot64-web lint
pnpm --dir apps/spot64-web test
pnpm --dir apps/spot64-web test:e2e
pnpm --dir apps/spot64-web lighthouse:pwa
```

`test:e2e` targets `http://localhost:5173`: Playwright starts Vite when needed and reuses an existing server outside CI. In CI it requires a free port. Stop an unrelated Vite server to avoid testing the wrong application.

The root gate runs the frontend install, build, lint, unit tests and Playwright tests alongside the backend checks. `lighthouse:pwa` is a separate report command, not part of that gate:

```sh
scripts/check.sh
```

## Server types

`src/api/openapi.json` is a snapshot of the server's OpenAPI schema, including the desktop app's puzzle import routes, and `src/api/schema.gen.ts` is generated from it by `openapi-typescript`. After changing an API model or route, regenerate both from the repository root:

```sh
uv run python scripts/export_openapi.py
pnpm --dir apps/spot64-web run gen:api
```

A Python test fails when the snapshot differs from the server, and a unit test here fails when `schema.gen.ts` differs from the snapshot. Commit both files with the change. In the published schema, every field of a response-only model is required, because the server always sends it. A request field with a default stays optional in the generated types.

`src/api/types.ts` gives the generated types the names the client uses: each transport type is an alias such as `export type GameRead = Schemas['GameRead']`, and a client name for a server type under another name points at the server's type. Don't declare a transport type by hand; when the server's model is incomplete, for example a `dict` field, give it a model on the server and regenerate. Only types the server doesn't describe stay hand-written, such as board marks the client draws itself.

## Browser-test contract

Playwright tests use real pointer input for board moves and lessons. Do not replace board interaction coverage with test-only move hooks; pointer input protects against the layout-boundary regression class that previously left a visually rendered board unable to accept moves.

Shared boards also expose readable coordinates, pieces, side to move and legal choices, strict UCI/canonical English SAN entry, and explicit promotion choices. Preserve keyboard, focus, live-announcement, reduced-motion and narrow-screen behavior when changing controls. Human Safari/VoiceOver acceptance remains pending owner observation; automated role/name and touch-emulation checks do not establish assistive-technology conformance.

## Identity system

`src/tokens.css` is the single source of palette, typography, spacing, radius, shadow and motion values. `/style-guide` shows every token and shared component. Playfair Display sets headings, Inter sets text, and JetBrains Mono sets notation. Host Grotesk covers the extended Latin letters that Inter and Playfair Display lack. They are all bundled under `public/fonts` with their Open Font License texts; the client never requests a font CDN. Reading copy uses ink rather than the quieter metadata colour. Board annotations retain written descriptions alongside their visual cues.

Settings → Board → Colour scheme selects System, Light or Dark and remembers the choice in this browser. Navigation uses a 208px sidebar at 1024px, an icon rail at 768px and a two-row bottom tab bar on smaller screens; every destination retains its existing name and route. Settings is available before creating a player.

On short screens, navigation scrolls below the fixed brand rather than underneath it. Every navigation layout reserves space for the complete keyboard focus outline. Filled-primary actions are explicit; being a form submit button does not assign visual priority. Generated live-run images in `artifacts/live-evidence/` are ignored and belong on the separate evidence branch, not in the client source.

Play, Review/Analysis, Puzzles, Daily Training, Famous Games and Explorer share the brown-and-cream board by default, mint selection and last-move highlights, and a board-first workspace. Controls sit beside the board from 900px and stack below it on narrower screens. Main-move, threat and alternative annotations name their kind in the written description and number each candidate once. The neutral main-move label does not claim a source puzzle continuation is engine-best. Their kind stays tied to the original position while previewing a line; colour is never the only cue. The board also fits the usable viewport above mobile navigation, including short landscape screens.

Today, Profile, Coach, Library, game history and PGN import use the same panel and action recipes. Ordinary headings and supporting-game links use readable labels instead of stored record IDs; ownership references remain in requests and link destinations. In game history only, incomplete PGN dates retain the known year rather than substituting the import date; Today keeps its existing recent-game date fallback. The old Coach card stylesheet, starter artwork and temporary palette aliases have been removed.

The optional `scripts/live-evidence.mjs` records six screens at four widths in both grades against the real disposable local server, without API interception. Set `SPOT64_EVIDENCE_DIR` to an external output directory and import the disclosed legal opening-line fixture first. The script handles automatic post-game analysis as well as an offered Analyse action, and requires a scored review before recording it. Captures wait for pending reports, reject error alerts and reset scroll so late-loading content and offscreen fixed elements do not spoil the full-page evidence. The deterministic fixture exercises move entry; it is not a puzzle-quality or chess-improvement measurement.

## User documentation

Use [Get started](../../docs/getting-started.md) for installation, the [player guide](../../docs/user-guide.md) for workflows and [How Spot64 works](../../docs/how-it-works.md#manual-acceptance-walkthrough) for manual acceptance testing.
