# Contributing to Spot64

We welcome contributions! To ensure compliance with our governance model, we require that all contributions are accompanied by a Developer Certificate of Origin (DCO) sign-off.

## Choosing what to work on

The [roadmap](docs/ROADMAP.md) lists the features Spot64 is expected to grow into, as a checklist grouped by pillar and module with each item's dependencies and size. An item is ready to start when its required dependencies are all finished and it is not waiting on a decision. Comment on the item's issue, or open one titled with its ID, before starting, and follow the roadmap's steps for picking up an item.

## Developer Certificate of Origin (DCO)

All commits must include a `Signed-off-by` line, and a commit that contains work by more than one person adds a `Co-authored-by` trailer for each other author. The organisation's [Contributing](https://github.com/spot64-chess/.github/blob/main/CONTRIBUTING.md#developer-certificate-of-origin-dco) guide explains both, with examples.

[`AUTHORS`](AUTHORS) lists Spot64's authors, and `pyproject.toml` lists the same people. [Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md) describes how the maintainers make decisions and look after the project.

## Making Changes
- Follow the existing code style.
- Ensure all tests pass.
- Write tests for any new functionality.

## Local development

Use [Get started from source](docs/getting-started.md#from-source) for the source prerequisites and one-port application. From the repository root, `scripts/run.sh` runs the API on `127.0.0.1:8001` and the hot-reload web client on port 5173. The [web client guide](apps/spot64-web/README.md) lists frontend commands and the browser-test contract; [system design](docs/system-design.md) explains the implementation boundaries.

Use disposable data when developing, especially for import, restore or deletion:

```sh
export SPOT64_DATABASE_URL=sqlite:////tmp/spot64-contributing.db
export SPOT64_DATA_DIR=/tmp/spot64-contributing-data
```

`SPOT64_DATA_DIR` selects the puzzle download directory, not the database. Keep browser local storage if you need to retain the player bearer token, and back up a stopped database before testing migrations on real data.

## Checks and documentation

CI runs the jobs that a pull request's changed files can affect, as chosen by `scripts/ci_areas.py`: Python tests and static checks on Linux, the web client, the UI layout checks and the UI access checks and pictures (both for changes to what a screen can show: the web client, the server code, the schemas, the dependency files and the fixtures the design suites load; not for scripts, Python tests, benchmarks or engine profiles), and the desktop shell. The UI access checks and pictures run in one project on a pull request, dark on a desktop. After the merge, `main` runs all four at once (light and dark, desktop and phone), and a nightly Preview waits for them, so a fault that shows only in light mode or on a phone appears there. Before the merge, your own runs of the screens you touched find it ([rule 35](#pull-request-flow)). Python on macOS runs on a pull request only for code that touches the operating system (desktop server, persistence, engine and model processes, SQLite locking, puzzle import, data export and import, coach packets, the command line and the Python locks); `tests/unit/test_ci_areas.py` fails when a module that starts processes or handles files, archives or SQLite is missing from that list, or when a file the design suites read doesn't run the UI suites. The Desktop workflow's installer dry runs and smoke tests run only for desktop and packaging changes. A file that no rule recognises runs every job. Every push to `main`, which happens once per merge, runs all of them on every platform, and so do the CI and Desktop runs that the nightly Preview build starts on `main` ([Desktop release workflow](#desktop-release-workflow)). The CI follow-up workflow reruns a job that no hosted runner picked up, once. The `Gate` job reports the result as the one required check. The **Repository checks** job runs on every pull request, whatever its files: it fails when two tracked paths differ only in case (TypeScript module names compared without their extensions), which breaks the Windows and macOS builds, or when `CHANGELOG.md` has a line under `[Unreleased]` that the release notes can't read. Locally, run the checks that cover your change ([rule 9](https://github.com/spot64-chess/.github/blob/main/CONTRIBUTING.md#rules)); for the UI suites, that means only the screens the change touches ([rule 35](#pull-request-flow)). `scripts/check.sh --changed` runs the sections CI would select for your branch, uncommitted files included; or name the sections you need, and run all of them only before a release or when no narrower check covers the change:

```sh
scripts/check.sh --changed                    # the sections CI would select for this branch
scripts/check.sh python-tests python-static   # sections: repository, python-tests, python-static, web, ui, ui-access, desktop; none runs all
UI_PROJECTS=light-desktop scripts/check.sh ui-access   # one of the four projects, as each CI job runs it
```

It covers the repository checks (`repository`: paths that differ only in case, and a committed `CHANGELOG.md` the release notes can read), backend tests excluding `real_model` (in four pytest-xdist workers), Ruff, strict typing, package layers, recorded diagnosis precision, dependency licences, the production web build, frontend lint/unit tests and Playwright, the UI layout checks on every screen against a real server (`ui`: labels start with a capital, no empty blocks, wide windows used; known failures and their issues are listed in `apps/spot64-web/tests/design/layout.ts`), the access checks and the design picture suite (`ui-access`: contrast, keyboard access and reduced motion on a sample of screens in light and dark, desktop and phone, then a picture of every screen and state in `docs/design/screens/check/`, which CI keeps as one `ui-pictures-<project>` artifact per project), and the desktop shell's cargo format, Clippy and tests. The checkpoint-dependent [Maia operator gate](docs/maia.md#verify) and the web client's Lighthouse report are separate.

Keep board coverage based on real pointer interaction, alongside keyboard UCI/SAN, readable-position, promotion, focus and responsive controls; do not replace it with test-only move hooks. Human macOS Safari/VoiceOver acceptance is still pending owner observation, not an automated pass. Record actual versions and observations when completing that acceptance.

Update existing user and architecture documentation when behavior changes, and describe evidence limits without claiming measured chess improvement. Release changes belong in the versioned changelog when preparing a release.

## Engineering guardrails

Each rule below comes from a real failure, review finding or repair round in Spot64's development. Check a design against them before you start and a pull request against them before you ask for review. The [roadmap](docs/ROADMAP.md#2-principles-every-item-keeps) lists the product principles every change keeps; these rules are how the code keeps them.

### Saved data and migrations

| # | Rule | What it prevents |
|---:|---|---|
| 1 | Decide at design time whether the change persists anything new. A change that needs a migration gets one; never hide new persisted state in a JSON column to avoid it. | State that export, reset and downgrade paths cannot see |
| 2 | Chain a new Alembic revision after the latest revision on `main` when the pull request merges, not the one that existed when the branch started, and re-chain if another migration lands first. Earlier revisions and historical test fixtures stay unchanged; never re-pin an old test to the new head. | Forked migration graphs and silently weakened upgrade tests |
| 3 | Every new persisted record joins account export and import, Reset Progress and Delete Data in the same pull request. Restored records are historical: never replay scheduling or award learning from them. | Lost progress after a restore, or learning recreated after a reset |
| 4 | A downgrade refuses while data depends on the revision. Recovery means opening the pre-migration backup with the older version, never deleting live rows to force a downgrade. | Data loss during rollback |
| 5 | Missing data is "unavailable", never zero. Unsupported saved input means missing coverage, never zero occurrences. | Statistics that report absent evidence as evidence of absence |
| 6 | Measurements are immutable. Reproduce an old result from its pinned data commit, never by rescoring it with corrected rules, and never rewrite historical trust. When the proof is weak, reject it; do not relax the gate. | A trust table that changes without a new measurement |
| 7 | Derived records are new rows linked to their source. Never mutate a source game's provenance. | Evidence whose origin can no longer be stated |

### Authoritative state and concurrency

| # | Rule | What it prevents |
|---:|---|---|
| 8 | The server decides anything that settles a result: answers, clocks, flag-fall and terminal states. The client displays them. | A client that can award itself progress or a win |
| 9 | Commit the accepted player action (move, clock debit, deadline) before awaiting engine or diagnostic work. | A bot failure or restart that loses the player's move |
| 10 | A mutation carries the generation or clock version it was computed against. Stale and ABA commits return 409; foreign resources return the same 404 as missing ones. | Moves committed against a board the player never saw |
| 11 | Build a response from one committed value snapshot, not from ORM reads after the commit. | A concurrent resignation landing between commit and response and producing a mixed reply |
| 12 | Waits derived from UTC deadlines are bounded and re-check wall-clock time on every wake. | Early or late flag-fall after the system clock changes |
| 13 | Deadlines are event-driven, persisted and recovered at startup. A GET never starts engine work; a pending bot turn resumes through an owned mutation. | Engine work triggered by reads, and clocks that stop on restart |
| 14 | Engine capacity is bounded. Reuse the interactive and batch Stockfish pools and surface busy (503) or rate-limited (429) states; never add a pool for one feature. | A feature starving play of engine time |

### Push, streams and clients

| # | Rule | What it prevents |
|---:|---|---|
| 15 | Push progress over authenticated fetch NDJSON with the bearer and shell-token headers. Never put credentials in URLs; never weaken authentication to use `EventSource`. | Credentials leaking through URLs and logs |
| 16 | Register a listener before reading the current snapshot; publish only committed transitions; bound and coalesce queues; release subscriptions on terminal state, disconnect and owner deletion; cap concurrent streams. No transaction or thread per waiting listener and no hidden server polling. | Missed terminal states, leaked listeners and resource exhaustion |
| 17 | Mutate shared client storage atomically: an IndexedDB read-modify-write is one readwrite transaction (`idb-keyval` `update`, as in `apps/spot64-web/src/api/offlineQueue.ts`). | Lost offline moves when two tabs write the queue at once |
| 18 | Split code at real route boundaries; a static import of a lazily loaded module defeats the split. | Bundles that silently stop splitting |
| 19 | Treat imported files as untrusted: bound them before parsing, reject rather than coerce, render text only, and re-verify every lesson with the local engine before it appears. | Third-party content becoming trusted evidence |
| 20 | Consent is per installation: it never travels in an archive and never enables another player. The frozen desktop build never reads developer configuration from the environment. | Opt-ins that spread beyond the person who gave them |

### Tests

| # | Rule | What it prevents |
|---:|---|---|
| 21 | Integration tests that involve background workers use the shared `db_session` fixture in `tests/integration/conftest.py`: a per-test file database built through the production engine factory. A shared in-memory `StaticPool` connection lets an independent worker session roll back a test's uncommitted rows. | Tests that fail or pass because a worker closed its session |
| 22 | Race tests inject the competing write at the exact boundary, after the read and before the compare-and-swap. No sleeps, retries or skips. | Race tests that pass by timing luck |
| 23 | Assert after the call, outside any production exception boundary. An assertion inside a callback that production code catches proves nothing. | Tests that cannot fail |
| 24 | Test watchdogs exceed the combined phase budgets. Cancel pending tasks and await them before closing the client. | Teardown races reported as product failures |
| 25 | Concurrency regressions use real components: two browser pages with independent IndexedDB connections, real Stockfish for pool contention. No mocked IndexedDB. | Mocks that serialise what production interleaves |

### Pull requests, CI and releases

| # | Rule | What it prevents |
|---:|---|---|
| 26 | A CI watcher's exit status is not a check result. Read each check's conclusion on the exact head commit. | Merging on a cancelled job |
| 27 | A hosted-runner capacity cancellation is a failed required check, not a source failure. Ask a maintainer to rerun the failed jobs; do not change source for it. | Source "fixes" for infrastructure failures |
| 28 | Do not request automated bot reviews; the configured reviewer runs on its own. A skipped, neutral or rate-limited automated review is not a review. | Treating "review skipped" as "review passed" |
| 29 | When a round of fixes ends with new review findings, take the approach back to the issue instead of starting another open-ended round. | Unbounded fix-and-review cycles |
| 30 | Every change pull request adds one bullet under the appropriate `### Added`, `### Changed`, `### Deprecated`, `### Removed`, `### Fixed` or `### Security` heading of `## [Unreleased]` in `CHANGELOG.md`, on one line. A change in behaviour gets a new line; edit an existing line only to fix its wording. Cherry-pick that line with a fix. Stable release preparation renames `[Unreleased]` to `[X.Y.Z] - date` and starts a new empty `[Unreleased]`; it may include an AI-assisted rewrite reviewed in the owner's preparation pull request. Use the preceding promoted Stable tag, not the preceding Preview, as the release notes baseline. Version files stay out of feature pull requests. | Release notes that miss or repeat changes |
| 31 | Release versions are numeric `X.Y.Z` SemVer. Automated Preview builds after Stable 0.3.0 increment its patch version; earlier Preview tags keep their legacy `X.Y.Z-preview.YYYYMMDD.N` spelling until promotion, so existing installations can upgrade to 0.3.0. On Linux, automatic Preview builds ship the AppImage only; Stable candidates also ship the `.deb`. The GitHub pre-release flag and the Preview reservation annotation identify the update channel, not the spelling of the version. | A final release that installs as a downgrade or an untested Preview entering Stable |
| 32 | The desktop app has two update channels. **Preview:** the Release workflow builds `main` each night starting just after 00:00 UTC. Once 0.3.0 is Stable, the next unused patch in the latest promoted Stable's series (`v0.3.1`, `v0.3.2`, …) is published as a GitHub pre-release only when `main` changed since the last published build, that UTC day has no Preview reservation, and CI and Desktop passed for that exact commit on that day. The immutable tag annotation records the UTC day and publishing run. The gate waits up to five and a half hours and starts missing runs or retries failed jobs; after three failed attempts it reports a skip. Publication pauses during owner release preparation and while a candidate is under test. No one tests automatic Preview builds by hand; players opt in under **Settings → Updates**. **Stable:** only Tom, who looks after releases ([Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md#areas-of-responsibility)), prepares and publishes it. **Release prep:** Tom chooses the next major or minor version with patch 0, updates the source version files and prepares the Stable change log section (rule 30); the preparation pull request merges into `main`, and Tom creates `release/X.Y` from that commit. **Release candidate:** create the owner-annotated `vX.Y.0` tag from `release/X.Y` and publish it as a GitHub pre-release; the workflow builds and signs it, Preview players receive it, and Stable players don't. Keep `main`'s source version at this series until the next owner release preparation. **Test:** Tom and Sydney test it on their machines ([Testing a release candidate](docs/release-testing.md)), and Tom runs the complete integration test. **Fix:** every defect becomes an issue. Its fix merges into `main` first; a second pull request cherry-picks it onto `release/X.Y` (`git cherry-pick -x -s`), which takes nothing else. If a candidate fails or a Stable patch is necessary, select the next unused patch above both prior candidates and automated Preview tags, prepare its Stable section against the last promoted Stable, publish the new owner-annotated candidate and test again. Keep main's Stable history aligned with the promoted release without leaving already-released lines under `[Unreleased]`. **Release:** promote the last clean candidate to Stable without rebuilding it. Tom deletes the previous release branch once the next minor or major version is Stable. | Releasing a Stable build nobody tested, publishing an untested Preview as Stable, skipping valid retries, or creating a downgrade |

### Screens

| # | Rule | What it prevents |
|---:|---|---|
| 33 | Screens follow the [UI standard](docs/ui-standard.md): sentence-case labels from `src/labels.ts`, plain words with numbers and rules behind **How this works**, errors through `src/errorWords.ts`, no empty blocks, and one-line empty and loading states. A new screen joins the automatic UI checks; a failure they report is fixed, or listed in their `KNOWN` list with the open issue that fixes it and named in the pull request. | Lowercase labels, codes, raw errors and empty blocks coming back to screens that were fixed |
| 34 | A pull request that changes what a screen shows includes screenshots of the change, in its description or a comment: before and after, at each size it changes (desktop window, phone browser narrower than 768 px), in the state the change affects. A change only to the automatic UI checks or to pictures nobody sees needs none. | UI changes reviewed and merged without anyone seeing them, and extra or missing controls found only after merge |

### Pull request flow

| # | Rule | What it prevents |
|---:|---|---|
| 35 | Locally, run the UI suites only for the screens a change touches. From `apps/spot64-web`, `pnpm exec playwright test -c tests/design/playwright.config.ts -g '<screen>'` runs them: with `--project layout` the layout checks; with `--project light-desktop --project light-phone --project dark-phone` the access checks, and their pictures when `SCREENS_SET=check` is set. On a pull request CI runs every screen, but only in the layout checks and in `dark-desktop`; `main` runs all projects. So these local runs are what finds a fault in light mode or on a phone before the merge. Run a whole suite locally only to reproduce a failure CI reported, and then only the failing project (`UI_PROJECTS=<project> scripts/check.sh ui-access`). | Waiting twice, about 15 minutes each time, for the same suites on your machine and in CI |
| 36 | Don't wait for CI or a review with nothing else to do. Once a pull request is pushed, start the next ready ticket in its own worktree and come back when a result arrives. Pick tickets that change different files: two open pull requests that add the top line of the same `CHANGELOG.md` heading, or touch the same code, conflict, and the second to merge needs a rebase and a new review. | A machine sitting idle on CI for hours a day |
| 37 | Ask for the fresh review as soon as the pull request is open. The review runs beside CI; the reviewer reads whatever CI results exist and leaves the rest to `Gate`, which `main` requires anyway. Before asking, run the review procedure's required probes yourself and list them under **Checks** in the pull request, so the review confirms them instead of finding what they would have found. | Reviews that wait for CI, and findings the author could have found first |
| 38 | Answer a review in one push. Fix every Blocker, Critical and Major finding in that push; if you dispute one, answer it in the pull request instead, and a maintainer who agrees merges by hand ([review procedure](https://github.com/spot64-chess/.github/blob/main/review-procedure.md), step 8). A Minor finding you don't take on gets an issue instead of another push. Stack a pull request on another only when it needs the other's code, because every rebase of a stacked pull request needs CI and a new review. | Repeat reviews after every small fix, and rebases that exist only because of a stack |
| 39 | A pull request into `main` that changes no path in `.github/CODEOWNERS` may be set to merge itself once its review passed: `gh pr merge <N> --auto --squash --match-head-commit <reviewed head> --subject "<title> (#<N>)"`. GitHub merges it as soon as `Gate` passes; a later push removes the reviewed status, so nothing unreviewed merges. Auto-merge stays on through pushes by anyone with write access, though, so turn it off before pushing to a pull request that has it (`gh pr merge <N> --disable-auto`) and set it again for the new head once its review passed. A passing review has no Blocker, Critical or Major finding. Everything else merges only when a maintainer says so: the `CODEOWNERS` paths (saved data and migrations, authentication, data export, import, reset and deletion, the desktop shell, builds, dependencies, release tooling, CI and the rules), release preps and cherry-picks. The organisation's [rule 10](https://github.com/spot64-chess/.github/blob/main/CONTRIBUTING.md#rules) sets the same rule for every repository. | Finished pull requests waiting hours for a merge nobody needed to decide, and a pull request merging itself before its new findings are fixed |

Propose a new rule, or a change to one, in a rule-change issue that links the failure it comes from ([Changing the rules](#changing-the-rules)).

## Changing the rules

Tom (`Mathews-Tom`) looks after Spot64's rules ([Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md#areas-of-responsibility)) and is the only person who changes them. They are:

- this file, `CONTRIBUTING.md`
- everything under `.github/`: workflows, `CODEOWNERS`, and the pull request and issue templates
- `scripts/check.sh` and `scripts/ci_areas.py`
- the repository rulesets and settings

`CODEOWNERS` makes every change to these files need Tom's approval, and only repository admins can change rulesets. Contributors and agents don't edit them, not even to fix a typo. To propose a change, open a [rule-change issue](https://github.com/spot64-chess/spot64/issues/new?template=rule-change.yml) that gives the failure it comes from, the exact change, what it prevents and what it costs. Tom decides on the issue and makes the change. The organisation-wide rules (working across machines, merging, the [review procedure](https://github.com/spot64-chess/.github/blob/main/review-procedure.md) and `spot64-coord`) live in [spot64-chess/.github](https://github.com/spot64-chess/.github) and change there.

## Changing a specification

A specification is a file format or contract that other files, programs or people rely on:

| Specification | Document |
|---|---|
| Lesson packs | [Lesson packs](docs/lesson-packs.md) |
| LessonSpec | [LessonSpec](packages/chess-lesson-spec/SPEC.md) |
| Player archive | [Player archive](docs/player-archive.md) |
| Training record | [Training record](docs/training-record.md) |
| Concept graph | [Concept ontology](docs/concept-ontology.md) |
| Engine evidence rules | [Engine evidence rules](docs/engine-evidence.md) |
| Server API | [System design](docs/system-design.md), with the schema in `apps/spot64-web/src/api/openapi.json` |

1. **Propose:** open a [specification change issue](https://github.com/spot64-chess/spot64/issues/new?template=spec-change.yml) before the pull request. It gives the change, what keeps working, how existing files move over and the tests that will show it.
2. **Decide:** both maintainers decide by agreement on the issue ([Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md#decisions)). The decision is a comment on the issue that says what was agreed and why. Without agreement, nothing changes.
3. **Change:** the pull request links that comment. It changes the document, the schema, the code and the tests together, and raises the version as the document says. Files of earlier versions keep reading as before, unless the decision says otherwise.

These changes don't need the issue:

- wording that changes no meaning;
- a new optional field or a new route in the server API;
- a new concept or link in the concept graph;
- a new section or field in the player archive or training record for data that Spot64 newly saves ([rule 3](#saved-data-and-migrations)). Only Spot64 writes those files; their version still rises.

Every contribution is [signed off](#developer-certificate-of-origin-dco). [Governance](https://github.com/spot64-chess/.github/blob/main/GOVERNANCE.md#maintainers) lists who looks after each area, and [`CODEOWNERS`](.github/CODEOWNERS) lists who must approve a change to each protected path.

## Local desktop builds

Follow the [macOS build steps](docs/getting-started.md#build-the-macos-app-apple-silicon).
`scripts/build-server.py` and `spot64-server.spec` stage the frozen server,
hash-checked Stockfish source and networks, and notices as Tauri resources.
The build uses managed Python so its exact component licences can be recovered.
There is no Tk prerequisite.

For source-server development, build a debug shell and set
`SPOT64_SERVER_COMMAND` to a JSON argument array whose executable is absolute,
for example `["/absolute/checkout/.venv/bin/python","-m","spot64.desktop_server"]`.
This override and the smoke environment are debug-only; release builds execute
only their bundled server. Never put the per-launch shell token in logs.
`SPOT64_DEBUG_PUZZLE_URL` selects a local download fixture for debug builds
using the frozen bundled server; the cleared release environment drops it.

`scripts/check.sh` also runs cargo format, strict Clippy and Rust tests.
The Desktop pull-request workflow proves the shell-origin request and child
lifecycle on macOS, Windows and Linux using a source server. Its installer jobs
also install/extract the packaged apps, exercise the frozen server and Stockfish,
and prove signed updates with per-run test keys. Local apps are unsigned/ad-hoc
signed, not notarized.

## Desktop release workflow

The `Release` workflow builds the macOS arm64 `.dmg` and `.app.tar.gz`, Windows
x64 NSIS `-setup.exe`, and Linux x64 `.AppImage` and `.deb`. Updater artifacts
(`.app.tar.gz`, NSIS installer, AppImage) carry `.sig` files. Linux `.deb`
installations use manual replacement and are available only in Stable builds.

Changes to `.github/workflows/release.yml` or `scripts/release/**` trigger a
same-repository pull-request dry run. After the workflow is on the default
branch, manual dispatch with the default `dry-run` mode also builds and verifies
without publishing. Both use the project's Actions signing secrets and the
committed production public key, not the update end-to-end test overlay. The
release build guard is not bypassed. Stable dry runs use the current Tauri
version, even if the Python version differs; their generated download URLs are
evidence only, not published assets.

On `release: published`, the isolated verifier requires `v<version>` to match
`pyproject.toml`, `tauri.conf.json`, `Cargo.toml` and the desktop `Cargo.lock`.
It verifies every signature and its authenticated version and each platform's
component list (`spot64-<version>-<platform>.cdx.json`), then creates
`latest.json` with three platform download URLs and inline signatures. A separate
attest job, the only one with `id-token: write` and `attestations: write`, then
records GitHub attestations for the verified installers, update bundles,
component lists and `latest.json`. The only job with `contents: write` runs
after it: it attaches that manifest, all installers, update bundles, signatures
and component lists to the existing release, and puts the release notes first in
its description, above any text written when publishing it.

Each release page lists only the changes included since its own baseline. An automatic Preview compares its selected commit with the preceding published build, which can be another Preview or a Stable candidate/release. A Stable candidate compares its tagged commit with the preceding **promoted Stable**, including fixes from failed candidates and changes already seen in Preview builds. This also works across major releases and divergent release branches. Preview notes list new bullet lines under `[Unreleased]`; Stable notes also include the versioned sections. Lines already present in the baseline's change log or its old `changelog.d/` fragments are omitted, including duplicate lines and lines moved into a versioned section. A removed line and an added line in the same category count as a rewording if their character similarity (`SequenceMatcher` ratio) is at least 90%; each line matches at most once, highest similarity first, with ties broken by text. Lines are grouped by change type.

For Stable preparation, rename `[Unreleased]` to `[X.Y.Z] - YYYY-MM-DD` and start a new empty `[Unreleased]`. To render the section against the preceding promoted Stable, including changes from any failed candidates, use `python scripts/release/change_notes.py stable-section <previous-stable-commit> <release-source-commit> X.Y.Z YYYY-MM-DD` with the exact peeled commit SHAs (`git rev-parse 'vX.Y.Z^{commit}'`, `git rev-parse HEAD`). Review any rewrite in the preparation pull request. The release workflow independently renders notes from the tagged commit without editing or committing any source files. Preview builds' change logs are available on their [release pages](https://github.com/spot64-chess/spot64/releases).

A Cloudflare Worker (`scripts/release/nightly/`) starts the same workflow's `preview` dispatch mode on `main` each night at 00:01 UTC. GitHub starts scheduled runs hours late and can drop them, so the workflow's own schedules, at 02:23 and 08:23 UTC, are only fallbacks; the `preview` mode can also be dispatched by hand. A UTC day gets at most one Preview build. Every Preview run skips publication when that UTC day already has a Preview build, when `main` hasn't changed since the previous Preview, while `main` carries a version whose tag no Stable release covers, and while Preview players have a release candidate under test (the newest `vX.Y.Z` release is a pre-release, its `release/X.Y` branch exists and no Preview build is newer); the plan checks these again after the gate. Otherwise its gate job waits, however late the run started and for up to five and a half hours, for a CI and a Desktop run of `main`'s head created since 00:00 UTC that day. It uses a run that passed, waits for one in progress, and dispatches one on `main` when there is none, as it usually does for the nightly run: pushes to `main` don't run Desktop, and a push run from before 00:00 UTC doesn't count. A successful dispatch may return a run ID before GitHub makes it visible; the gate waits briefly for that ID without dispatching again. A failed dispatched run has its failed jobs re-run, and a failed push run is replaced by a dispatched run; after three failed attempts of either that day, counting earlier gates' attempts, the night is skipped and an issue links the runs. If `main` moves while a run is dispatched, the newer head is gated. The Release follow-up workflow re-runs the failed jobs of a failed Preview run, scheduled or dispatched (its run name is `Preview build`), the same way, up to three attempts, then opens an issue that says whether the run failed while publishing. It reports a failed gate at once, and while attempts remain it leaves the night to a later non-cancelled publishing Preview run on `main` from the same UTC day unless the failed run reached the upload job's upload step: that step may have created its tag and release, which only its own re-run finishes. An upload job that failed before that step, while downloading, published nothing. Failures of manually dispatched Preview runs are reported in the same **Nightly Preview** incident issues as scheduled failures.

The Worker runs in Tom's Cloudflare account and has no public URL; only its cron trigger runs it. Its one secret, `GITHUB_TOKEN`, is a fine-grained token for this repository with Actions read and write, and it must be renewed before it expires. From `scripts/release/nightly/`, `npx wrangler@4 deploy` deploys the Worker, `npx wrangler@4 secret put GITHUB_TOKEN` sets the token and `npx wrangler@4 tail` shows its runs. To test it without publishing, put `GITHUB_TOKEN=<token>` and `MODE=dry-run` in `.dev.vars` (ignored by Git), run `npx wrangler@4 dev --test-scheduled` and open `http://localhost:8787/__scheduled`: it starts a `dry-run` Release run on `main`. A night with no Release run named `Preview build` shortly after 00:01 UTC means the Worker failed; the fallback schedules start one later that day.

Before Stable 0.3.0 is promoted, the legacy Preview train continues. After promotion, the workflow stamps the next unused numeric patch into the build checkout only. It signs and verifies the same three updater artifacts and component lists and attests them. The publishing run records its UTC day and run ID in an annotated tag and a machine-readable release-note comment; an incomplete publication still reserves that day, and only that run can retry its tag. Keep the latest ten automatic Preview builds' downloads; retain all patch tags and their change log pages permanently so their versions cannot be reused. Each successful publication, including a Stable candidate, also updates `latest.json` on the rolling `preview` pre-release.

The `preview-dry-run` dispatch mode skips the gate and builds and verifies with a Preview version,
even while a candidate is under test or `main` carries a version tagged without a Stable release, without publishing or updating either feed. Verified artifacts remain available
for one day on dry runs and 14 days on published-release runs. Signing jobs for
publication do not restore shared uv, pnpm or Rust build caches.

Stable releases follow [rule 32](#pull-requests-ci-and-releases), and
[Testing a release candidate](docs/release-testing.md) lists the checks for its
Test step. Keep signing keys out of source and logs, and follow
the [signing and key-rotation policy](SECURITY.md#desktop-update-signing).

## Working across machines

The organisation's [Contributing](https://github.com/spot64-chess/.github/blob/main/CONTRIBUTING.md#working-across-machines) guide holds the workflow for every repository: the machines, [rules 1–10](https://github.com/spot64-chess/.github/blob/main/CONTRIBUTING.md#rules) for claiming tickets, requests between machines, merging and auto-merge, the [review procedure](https://github.com/spot64-chess/.github/blob/main/review-procedure.md), and setting up `spot64-coord` on each machine.

For rule 5 (tests on another OS), this repository's CI covers the following. When a pull request changes Python code, CI runs the Python suite on Linux; when that code touches the operating system (the `macos` area in `scripts/ci_areas.py`), it also runs the suite and static checks on macOS (`Python (macos-15)`). Other Python changes meet macOS on the next push to `main`. When a pull request changes the desktop shell or its build files, CI runs the desktop smoke test and installer build on all three OSes, which also run in the Desktop run that the nightly Preview build starts on `main`. Every push to `main` runs every CI job, and every push to a `release/X.Y` branch every CI and Desktop job; the installer builds run again in the release workflow. Add `needs-test:windows` or `needs-test:mac` only when the PR touches something CI can't check on that OS: Windows behaviour beyond the desktop smoke test (paths, process handling, CRLF), macOS versions newer than CI's, the installed desktop app, or Safari and WebKit rendering.
