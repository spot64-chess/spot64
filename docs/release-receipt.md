# Release receipt

The receipt is an advisory, read-only view of one published version, not a release gate or permission to promote. [Rule 32](../CONTRIBUTING.md#pull-requests-ci-and-releases) and [Testing a release candidate](release-testing.md) remain authoritative.

From the repository checkout, with `gh` available:

```sh
python scripts/release/receipt.py v0.3.0 48078616910 --release-issue 249 --candidate-issue 251
```

Supply the exact publishing run, not a dry run or the rolling `preview` release. The command obtains the peeled tag, release and asset IDs/digests, current run attempt and job conclusions from GitHub's read-only API. Numeric Preview reservations identify the publishing run even when the trigger commit differs from the selected build commit. A successful job is reported as a workflow outcome, not independent verification of every subsequently published asset. The receipt distinguishes a Stable candidate from a promoted Stable and an automatic Preview; the latter does not require manual acceptance or a `.deb`.

The receipt also links the CI and Desktop runs for the exact source and relevant branch (`main` or `release/X.Y`), and lists the publishing run's retained/expired artifacts. These are reported metadata, not evidence that the artifacts were downloaded or inspected. The Preview gate job remains the authority for the same-day check. With `--candidate-issue`, it links the exact version's tracking issue and reports each machine's checkbox separately from its recorded acceptance; an absent checkbox or missing result never counts as clean.

Supply `--release-issue` for the exact version's release tracking issue (titled `Release X.Y.Z`), and repeat `--follow-up-issue` for any known release-specific issues or pull requests. A follow-up must name the exact `vX.Y.Z` tag in its title or link to its release page in the issue body. The receipt observes each supplied issue's current state through GitHub: only release-bound open issues appear in `follow_up_issues`; closed issues and merged or open pull requests are recorded separately. Mismatches, failed lookups and omitted issue references are explicitly `unavailable`. This is a report of the supplied references, not an exhaustive search for defects. Issue tracking statuses describe metadata availability, not test or release readiness, and do not change the aggregate verification status.

## Recording existing checks

Use `--evidence path/to/local-evidence.json` to consolidate already completed checks. Copy the exact `identity` object from the receipt. Each asset check key is `<asset-name>:<check-name>`; use the asset's exact ID and `sha256:` digest. Acceptance keys are `acceptance:mac`, `acceptance:linux-5090`, `acceptance:windows-4080`, `acceptance:mac-old` and `acceptance:integration`. For an example of the input structure, using illustrative IDs:

```json
{
  "identity": {"tag": "v0.3.0", "commit": "<peeled SHA>", "run_id": 48078616910, "run_attempt": 1, "release_id": 473833288},
  "checks": {
    "latest.json:sha256": {"status": "passed", "asset_id": 123, "digest": "sha256:<exact digest>", "url": "https://github.com/spot64-chess/spot64/issues/90#issuecomment-123"},
    "acceptance:linux-5090": {"status": "failed", "url": "https://github.com/spot64-chess/spot64/issues/251#issuecomment-456"}
  }
}
```

Record `sha256` only after comparing the actual published bytes; `updater_signature` after checking the bundle signature and manifest, `slsa` and `selected_source` after validating the corresponding attestation and source (see `scripts/release/source_provenance.py`), `cyclonedx` after comparing the attested predicate with the platform's published component list, and `component_list` after checking its content. A platform acceptance report must cover all required installers and steps for that machine and version. `mac-old` may be recorded as `not_applicable` when it cannot run the candidate; link the recorded disposition. The candidate issue link alone neither proves its checkboxes nor constitutes platform acceptance.

Statuses are `passed`, `failed`, `unavailable` (missing or unfinished evidence), and `not_applicable` (inapplicable to this channel or machine). `basis` distinguishes the release inventory, workflow-reported jobs and operator-recorded outcomes. Records with a mismatched source, run attempt, asset ID or digest fail rather than carrying a previous release's result forward. Recorded results are operator assertions with public evidence locators, not independent cryptographic verification by this command. The aggregate is conservative: any failed check yields `failed`, missing applicable evidence yields `unavailable`, otherwise `passed`. None of these outcomes makes a promotion decision.

## Public and maintainer information

Stdout is a versioned JSON projection intended for consumers such as website freshness checks. No release description, candidate issue body, comments, logs, credentials or free-text operator notes are copied. Evidence links are restricted to public Spot64 issues/comments and workflow runs/jobs. Keep private acceptance details and raw logs in the maintainer's existing private records, separate from the JSON intended for publication. Do not upload the input evidence file. A partial or failed receipt must not be represented as fully verified, even if the release is already Stable.
