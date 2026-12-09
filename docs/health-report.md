# Architecture and UI health report

Maintainers can run the same read-only report periodically from a source checkout. It reports observations for triage, not a health score, a release decision or a new gate. Run it from an existing development environment (after the normal `uv sync`):

```sh
uv run --offline --no-sync python scripts/health_report.py
```

The report prints JSON to stdout; redirect it to a file outside the checkout if keeping evidence. By default it does not need network access. To compare findings against current open issues, explicitly opt in to the read-only GitHub lookup:

```sh
uv run --offline --no-sync python scripts/health_report.py --issues
```

`--issues` requires `gh` with read access to `spot64-chess/spot64`. No issue is created, commented on or closed. The output separates:

- `accepted`: exact existing exceptions in the package layer contract, with their reason and import locations. These are debt, not a pass on that dependency. The report's small [allowlist policy](../scripts/health_report_allowlist.toml) points to the authoritative exceptions instead of copying their entries.
- `tracked`: exact matches in open issues, with issue links. The stable finding ID can be cited in an issue body; an exact offending import edge also matches, as does an issue explicitly describing duplication and listing all affected source paths.
- `new`: observations without an exact open-issue match. This does not prove there is no related existing ticket: review the evidence and the issue list before considering any cleanup.
- `unverified`: observations for which issue status could not be checked (offline, unauthenticated or unavailable). Do not treat these as new tickets.

Each finding has a stable ID, evidence (source path and line, contract, lockfile or artifact), an impact audience and a suggested priority. P2 means a player-visible layout/access concern or a substantial maintainer boundary/dependency check problem. P3 is a lower-urgency maintainability or target-size observation. Priority is advisory; an actual player impact or severity requires human review.

## Inputs and limits

| Input | Evidence used |
| --- | --- |
| Architecture | Grimp's static import graph (the same graph library as import-linter), checked against the [documented layers](system-design.md#package-layers) and the actual contract. Upward direct imports and unclassified top-level modules are reported; reciprocal cross-package imports within a layer are coupling observations, not prohibited imports. The existing `uv run lint-imports` check covers the full contract, including indirect routes; the report invokes it with `--no-cache` to avoid writing a cache. Static imports may occur only during type checking and are not evidence of runtime cycles. |
| Duplication | Exact structural Python function-body matches across files under `src/spot64`, excluding migrations, with at least five lines after the declaration and 25 AST nodes. Names and source positions of the declaration do not affect matching; renaming variables or changing an expression does. Nested copies already entirely covered by the same larger duplicate are not counted again. No near-duplicate, frontend duplication or semantic equivalence analysis. |
| Dependencies | Existing required-third-party-notices check and `uv lock --offline --check`; counts of locked Python and Cargo package records; direct workspace manifest specifiers against the root pnpm v9 lockfile. The latter is the workspace lock selected by `pnpm-workspace.yaml`, not the old standalone web lock. These observations do not certify transitive licence completeness, Rust lock freshness, current versions or absence of security advisories. Live advisories are not queried by default. |
| UI | Existing CI picture measurements (see below). Only the available measurements are assessed; screenshot pixel changes are not bugs by themselves. |
| CI reliability | Unavailable until [#260](https://github.com/spot64-chess/spot64/issues/260) supplies its data. |

Optionally add `--advisories` for a read-only online count of open GitHub repository alerts. This requires separate permission to read Dependabot alerts. The result is labelled online and not aligned to the checkout; missing permission is reported as unavailable rather than zero. It is not a local dependency audit.

## Supplying UI evidence

Use `report.json` from the existing `apps/spot64-web/scripts/visual-report.mjs` command, or its source picture artifact's `measurements.json`. The report does not run Playwright, launch an application or download artifacts. For example:

```sh
uv run --offline --no-sync python scripts/health_report.py \
  --visual-report /path/to/visual-output/report.json
uv run --offline --no-sync python scripts/health_report.py \
  --measurements /path/to/light-phone/measurements.json \
  --measurements /path/to/dark-phone/measurements.json
```

The first option consumes the visual report's measured head rows only where that producer recorded an available exact-commit artifact; the commit and artifact are retained in evidence. Such a report may describe a different checkout than the current source tree. Raw measurement files have no independent commit proof, so the command says their provenance is unverified. Missing evidence is unavailable, not zero. Neither input proves that every screen was captured.

The command surfaces horizontal overflow, controls measured below the picture probe's 24 px target size and CSS low-contrast candidates. The latter are not confirmed WCAG failures; the probe cannot determine all backgrounds and its sample is not the full accessibility suite. Inspect the artifact against the [UI standard](ui-standard.md). The report cannot infer empty blocks, paragraph widths, sentence case, keyboard access or a board column fitting from these measurements. The existing design suites and review remain the authorities for those checks.

## Reviewing findings

Look at the files or artifacts named in each finding, distinguish player-visible issues from maintenance opportunities, and compare open issues before manually choosing follow-up work. Keep accepted limitations visible with their reasons; remove recorded debt only through the normal contribution process. Never change a gate or add an acceptance exception merely because this advisory report produces a finding.
