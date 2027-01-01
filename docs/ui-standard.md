# UI standard

Every screen of the web client follows these rules, and so does the desktop app, which loads the same web build. [CONTRIBUTING.md rule 33](../CONTRIBUTING.md#screens) points here, and the pull request template asks for it. Automatic checks enforce what they can ([Automatic checks](#automatic-checks)); review covers the rest.

## Labels

- Headings, table headers, terms, legends, summaries, form labels, buttons and tabs are in sentence case: the first letter is a capital, the rest of the label is lowercase except names. Write **Solve streak** and **Position health**, not "solve streak" or "Position Health".
- Chess moves and squares (`e4`, `Nf3`, `O-O`) keep their own case. So do the proper names listed in `PROPER_NAMES` in `apps/spot64-web/src/labels.ts`, such as mpchess.
- Show the name the server sends. Skill codes reach the client with a `skill_names` map; label them with `skillLabel`.
- `src/labels.ts` is the only place that turns a code into words: `codeWords` for a code used mid-sentence (`insufficient material`), `codeLabel` for a label that has no curated name (`Owned saved games`), and `sentenceCase`. Components never spell a code as words themselves, for example with `replaceAll('_', ' ')`.
- Words that sit mid-sentence, such as the narrator's "king safety", stay lowercase in sentences. Only labels start with a capital.

## Plain words

- Lead with what the player can do or learn. Screens show no codes, record IDs, developer commands or internal names such as "server" or the name of a model runtime.
- Show the few numbers that matter on the screen. Counting rules, samples, intervals, thresholds and limits go behind a closed **How this works** disclosure: `Rules` in `src/components/Study.tsx`. Give it a more specific title when one fits, such as **How this is counted**.
- Missing data says so ("Not enough games yet"), never shows as zero ([rule 5](../CONTRIBUTING.md#saved-data-and-migrations)).

## Text sizes

There are four, as tokens in `src/tokens.css`. The size says what a text is for:

| Token | Size | For |
|---|---|---|
| `--type-title` | 32 px | The page's title, and the one number or clock a screen is about |
| `--type-heading` | 22 px | A panel's heading, and a lesson's task |
| `--type-body` | 16 px | What the player reads to play or to understand a move, subheadings, buttons and fields |
| `--type-note` | 13 px | Help, status lines, caveats, field labels and table headings |

- Nothing a player must read is a note, such as an error or a mistake's explanation. A caveat is never as large as the content it belongs to.
- Some controls are notes because they serve what is beside them: the small buttons on the moves, the engine lines, the analysis tools and the board's bar, the headings that sort a table, the names under the phone's icons, disclosures such as **How this works**, and the file picker. So are the FEN and PGN fields, which hold long code.
- A label drawn on the board, such as the number on an arrow, is part of the board. It grows with the board and isn't one of the four sizes. The coordinates are notes.
- Moves follow **Settings → Board → Notation size**, which starts at body size.
- Use `--heading` only for the brand and page titles. Use Inter (`--sans`) at weight 650 for headings, tasks and numbers. FEN, PGN and code use `--mono`.
- No small capitals above a title. If such a line says something, it is a note.

## Look

- Keep the board rich and the table quiet: only boards, frames and board thumbnails use textures or gradients. Use space before adding a hairline, and don't outline a panel inside another panel.
- Use the colour roles in `tokens.css`: ground and surface for the page and panels, surface-2 for inset or hovered content, ink and muted for text, line for hairlines, border for controls, accent for actions and focus, accent-ink for text on accent, and accent-soft for the current row or move. Use warning for mistakes and success for good moves. The move mark or label, not colour alone, tells you which.
- Use `Button` in primary (filled) or secondary (outlined), with at most one primary per region. Icon-only buttons are 44 px squares with an accessible name and tooltip. Use the shared 20 px icons on a 24 px grid.
- Use the six spacing steps: 4, 8, 12, 16, 24 and 32 px. Use an 8 px radius, round corners, or no radius. Action buttons and fields use a 44 px height. What opens or picks something else takes the height of its content: navigation, cards, table rows, the bars around a board, the moves, the engine lines and the symbol keys.
- Use `Menu` in `src/components/Primitives.tsx` for the ⋯ actions beside a screen heading. Give the button a name. Arrow keys move through actions; Escape closes the menu and returns focus.
- Use the one floating shadow for menus, the promotion picker, dialogs and drawers. A piece keeps its lift while you drag it.
- Use `--motion-small` (150 ms) for controls and `--motion-panel` (250 ms) for panels and board effects, with `--ease`. Only a progress bar may repeat while work runs, at its own calm pace.
- Reduced motion stops these effects. The last seconds on the clock use steady warning text. Piece glide and example playback keep their own settings.

## Errors

- Show every error with `ErrorNotice` or `errorNotice(error, action)` from `src/components/ErrorNotice.tsx`. Its words come from `errorWords` in `src/errorWords.ts`: what failed and what to do next ("Couldn't load the famous games. Check your connection and try again."), with the raw text under **Details**.
- Client code never renders `error.message`, `String(error)` or an error in a template string. A new server error code that needs its own advice gets a line in `codeAdvice`.
- No error is swallowed: every failure still shows, in words a player understands.

## Layout

### Canvas widths

- `.app-canvas` holds every page. Its width is one of two tokens in `src/tokens.css`, chosen by the page's layout rather than by the page:
  - **`--canvas-max` (1,360 px):** text pages (Today, Profile, Settings, Coach, Import and the Library's lists), and Puzzles when the selected mode has no board. On every page, no paragraph is wider than 80 characters, so text keeps a readable line in wide windows.
  - **`--canvas-board` (1,720 px):** any page that shows a board, through `BoardWithPanel` or another `.board-workspace`, or Play's table before a game. One rule in `src/App.css` widens the canvas; a page needs no width rule of its own. A text page that opens a board, such as a lesson in Library or Import, repertoire practice, or the style guide's layout example, widens with it. A board kept in the page but `hidden`, such as a closed mistake retry on Puzzles, does not count.
- Board pages (Play, Review, Analysis, a puzzle round, Train, Explorer, a famous game, an open lesson, repertoire practice) put the panel beside the board from 960 px and below it on narrower windows. In a window 1,920 px or wider they use at least 1,600 px of it. The board takes the window's height, up to `--board-max` (1,120 px), leaving room for what sits under it when the page opens (the status line, the moves), so a board page opens without scrolling; the board then keeps its size until the window changes. The panel beside it takes the rest of the width.
- Play opens with the board and the last game's level, colour and time. On a wide window, the board uses the available height and the panel holds the bot and its clock, moves, the player and their clock, then the three game actions. Tools covers the moves and leaves the clocks and actions visible. On a narrower window, the clocks and actions stay against the board and on a phone Tools opens over the game. Keep the board in the same place and at the same size for a coach question and after the game. Send the player to the review for its status.
- Widths, gaps and spacing are tokens in `src/tokens.css`.

### No empty blocks

Items side by side end level: none ends more than 160 px above the tallest item in its row, and a side panel ends with the board beside it. Fix a short item by moving it into its neighbour, letting it span the row, or stacking the row; don't pad it with filler.

### Building blocks

Pages build on three layouts from `src/components/Layout.tsx`, shown under **Layouts** on `/style-guide`:

- **`Column`**: a page in one column: its heading, then its sections one below the other. It keeps the reading canvas, `--canvas-max`, unless it holds a board. Today, Puzzles and the style guide use it.
- **`CardRow`**: cards two to a row that end level with each other, one column on phones. A card without a neighbour, or one that would end far above it, takes the whole row with `data-span="row"`.
- **`BoardWithPanel`**: a board with its side panel, beside the board from 960 px and below it on narrower windows. Beside the board, the panel ends with the board and its content stays at the top. A page that shows one takes the board canvas, `--canvas-board`. Puzzles, Train and Opening Explorer use it.

A new page or a page you rework uses these instead of its own grid. Review asks for the reason when a pull request adds a hand-written page grid instead. Pages that still have their own grids move to them as they are touched.

Settings uses `SettingRow` from `src/components/Primitives.tsx`: the name on the left, at most one note below it, and the control on the right. The style guide shows it under **Setting rows**. Use a dialog when a choice needs a picture or a confirmation.

## Board marks

- A square mark is never colour alone. Hints, the last move, the selected square and check draw two solid rings from `src/tokens.css`: `--board-mark-halo` at the edge and `--board-mark-ring` inside it.
- On every board material (flat, wood, stone), in light and dark, one of the rings reaches 3:1 against each square colour. `src/boardMarkContrast.test.ts` measures it from the real tokens.
- Show a hint or an example on the board as soon as it is opened. Keep the words for the reason and for screen readers. Right-click a square or right-drag an arrow on a live board; drawings clear on the next position.
- Each square spans whole device pixels. The board keeps its size when the panel beside it opens, fills or closes.
- Pieces glide once at `--motion-small` (150 ms), except with reduced motion or **Slide pieces** turned off in Settings. Example playback keeps its reading pace. Promotion choices run along the file from the promotion square.
- Use `Mistake` beside the board, or below it on a narrow window, to compare a played move with a better move. Number and name the coloured arrows, show one sentence, and keep the positions that support it one click away. Play their moves on the board already on the page, not a second board.

## Empty and loading states

- **Loading** says nothing for a second, then shows a thin bar where the content will appear: `LoadingLine` from `src/components/Primitives.tsx`. Its words ("Loading lesson packs…") are for screen readers only. A job the player started, such as a download, shows how far it is (`ProgressBar`).
- **Opening a screen** shows the screen, not a wait: `src/App.tsx` fetches every screen's code after the first one has drawn. A new screen joins its `SCREENS` list.
- **Nothing moves** once a page has opened: what the player already sees stays where it is while the rest arrives. A part whose size depends on data waits for that data, and a board has its size from the first frame.
- **Nothing yet** is one line that says what will appear and how to get there, with the link or button that does it. It is not a set of empty panels, empty tables or several blocks that each say "nothing yet". [#81](https://github.com/spot64-chess/spot64/issues/81) brings Profile's **Before and after practice** to this: "Practise a recurring pattern to see whether it shows up less in your games.", with a link to practise.
- **Not enough data yet** is one line per item with its progress, such as #81's "Before: 3 of 3 games · After: 1 of 3 games".
- A screen with nothing to show at all (no games yet) uses `EmptyState` with one action.

## Automatic checks

| Check | What it rejects | Where it runs |
|---|---|---|
| `spot64-ui/no-code-words` (oxlint) | A code spelled as words outside `src/labels.ts` | `pnpm lint`; CI's web job |
| `spot64-ui/no-raw-errors` (oxlint) | Raw error text shown from client code in `src/` | `pnpm lint`; CI's web job |
| Board mark contrast (`apps/spot64-web/src/boardMarkContrast.test.ts`) | A mark ring below 3:1 against a square of any board, in light or dark, or a mark drawn without both rings | `pnpm test`; CI's web job |
| UI tokens (`apps/spot64-web/src/tokens.test.ts`) | A fifth text size, an unused token, unapproved spacing or colour, textures or shadows outside their roles, insufficient contrast in either theme, or extra motion timing in styles and scripts | `pnpm test`; CI's web job |
| UI layout checks (`apps/spot64-web/tests/design/layout.ts`) | A label that starts with a lowercase letter; a text shown in any other size than the four; an item ending more than 160 px above the tallest item in its grid row; in a window 1,920 px or wider, a board page narrower than 1,600 px or a text page wider than 1,360 px; a paragraph wider than 80 characters; on a desktop, a board page whose first board, with what sits under it, ends below the window; on a desktop, a board that opens below other content (a retry) that is not in a focused board anchor, whose column, measured where the page scrolls it, starts above or ends below the window, or that stays at the 400 px floor with more than 48 px of the window unused under its column; on a phone, a replay bar button past the window's edge | CI's **UI layout checks** job for changes to what a screen can show (the web client, the server code and the files the design suites read); locally `scripts/check.sh ui` |
| Stillness checks (`apps/spot64-web/tests/design/still.ts`) | Play, Train, Puzzles, Library, an opened game or the opening explorer moves something after it has opened, on a desktop or a phone, while the server's answers arrive one by one | With the layout checks |
| UI access checks (`apps/spot64-web/tests/design/access.ts`) | Text below WCAG AA contrast against the pixels behind it, a visible control that Tab doesn't reach or that shows no focus, and movement while reduced motion is on, in light and dark, on a desktop and a phone | CI's **UI access checks and pictures** jobs for the same changes: dark on a desktop for a pull request, and all four projects on `main`; locally `scripts/check.sh ui-access`, or `UI_PROJECTS=<project> scripts/check.sh ui-access` for one project |
| Design picture suite (`apps/spot64-web/tests/design/screens.ts`) | A screen or state the suite can no longer reach, such as a wait for text the page no longer shows; it photographs every screen and state in light and dark, on a desktop and a phone | The same jobs, after the access checks; CI keeps each project's pictures as the `ui-pictures-<project>` artifact for 14 days |

The layout checks open each screen listed in `SCREENS` in `layout.ts` against a real seeded server at 1000 × 800, 1440 × 900, 1920 × 1080, 2560 × 1300 and as a 390 × 844 and a 320 × 640 phone, and attach a picture of each size that fails. A new screen gets an entry there: `board: true` for a board page, `open` for content that sits behind a button, and `opensBoard: true` when `open` opens a board below other content.

The access checks open a sample of screens (`SCREENS` in `access.ts`, plus a game in progress, first launch, the coach view, a format 1 pack lesson, a course text page and a finished course lesson). When a page's wording or controls change, update the waits in `screens.ts` in the same pull request, so the picture suite still reaches every screen.

### Exact-commit visual review

For a pull request affecting the UI area, open its **Visual review (advisory)** workflow and the **Compare exact commits (advisory)** job summary. It lists changed, low-amplitude, added, missing, incomparable and unchanged screens, coverage by project, and links to the exact source artifacts. Download the single linked report artifact, extract it and open `report.html` to see the before/after pictures, highlighted differences and geometry/contrast measurements. `report.json` records the source identities and numeric evidence.

The comparison uses the base and head SHAs from the pull request event, not the synthetic merge checkout. It reuses available exact-commit CI or advisory evidence by project; only missing head projects run the picture suite. To request a fresh capture, choose **Re-run all jobs** on the advisory workflow (not CI). This retains the original event's SHAs; for a newer head use its own run. Actual checkout, fixture version, viewport, job attempt and immutable artifact ID are checked before advisory pictures are used. If base evidence is absent (for example, expired), a capture fails or fixtures differ, the report identifies unavailable or incomparable evidence rather than substituting merge pictures. The advisory job does not run the access suite.

If a project's exact base pictures are unavailable (for example, its main CI run was cancelled before uploading them), re-running the advisory workflow alone cannot recover them. Ask a maintainer to check or re-run existing CI for that base commit, then re-run the advisory workflow. If exact base pictures cannot be obtained, update the PR onto a newer main commit with picture artifacts and use the new report. For additional context you may run the local command below against an earlier ancestor with evidence instead; state that ancestor's SHA and label the result as a **non-exact PR-base comparison**, not evidence that the actual PR base is unchanged. Prefer **Re-run all jobs** over **Re-run failed jobs** on the advisory workflow: the latter may leave successful picture artifacts in an earlier attempt, which the latest attempt cannot use.

Capture noise can affect the same screen in separate runs even on UI-neutral commits. For example, comparison of main CI runs 48166461897 and 48186035411 showed differences in `coach`, `coach-empty`, `play-hint`, `today`, `profile`, `import-lessons` and `training-safe-or-blunder`. Inspect such changes alongside the source diff; they are not automatically excluded.

The report is not a required check and does not change `Gate`, the release gate or the [before/after screenshots required by rule 34](../CONTRIBUTING.md#screens). Pixel differences can include capture noise and unchanged pictures cannot establish behaviour or accessibility. Fork PRs use the normal `pull_request` workflow with read-only permissions, no persisted checkout credentials and no secrets.

For a local, read-only comparison of existing artifacts (after installing the web dependencies and Playwright Chromium), run from the repository root:

```sh
node apps/spot64-web/scripts/visual-report.mjs \
  --base BASE_SHA --head HEAD_SHA --output /tmp/spot64-visual-review
```

Use full SHAs present in local Git; optionally pin `--base-run RUN_ID` and `--head-run RUN_ID` or restrict with `--project light-desktop` and `--screen SCREEN`. Automatic discovery searches the most recent completed runs on each exact commit. Output must be a new directory. The command never starts CI or changes a pull request.

### Adding an exception

- **A proper name** that keeps its own case: add it to `PROPER_NAMES` in `src/labels.ts`. `sentenceCase` and the text-case check both read it.
- **A known failure** of the layout checks: add an entry to `KNOWN` in `layout.ts` with the screen, the check, only the sizes where it happens, a `detail` pattern that matches the failure, and the open issue that fixes it. List the entry in the pull request. An entry that no longer fails at one of its sizes fails the check, so the fix removes it.
- **The lint rules** are off only where the work they protect is done: `no-code-words` in `src/labels.ts`; `no-raw-errors` in `src/labels.ts`, `src/errorWords.ts`, `src/api/` and `src/platform.ts`; both in tests, `lint/` and `scripts/`. Other code goes through those modules instead.
- A sticky item is not checked for empty blocks.
