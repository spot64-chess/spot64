# Player archive

**Specification:** [version 6](#versions). It changes only as [Changing a specification](../CONTRIBUTING.md#changing-a-specification) says.

A player archive is one JSON file holding every record a player owns. Use **Save a copy of your record** or **Restore a copy of your record** under **Settings → You** ([user guide](user-guide.md#save-and-restore-your-record)). In the API, `POST /v1/exports` writes it and `POST /v1/imports` restores it into a Spot64 where that player does not exist yet. Both run on the local server; nothing is sent anywhere else.

The format is named and versioned. The archive this version writes is described by [`schemas/player-archive.schema.json`](../schemas/player-archive.schema.json) (JSON Schema, draft 2020-12), generated from the record models by `uv run python -m spot64.api.player_archive`.

## Envelope

| Field | Value |
|---|---|
| `format` | `"spot64-player-archive"`. Archives written before format names (versions 0 to 2) have no `format`. |
| `archive_version` | A whole number, raised with every change to what an archive may contain. Archives written before versions (0.1.0 to 0.3.5) have no `archive_version` and read as 0. |
| `credential_hash` | The hash of the player's access token. Import needs that token, so only the player can restore the archive. |
| `lesson_pack_notice` | A reminder that lesson pack files are not included. |
| `timed_session_ids` | The play sessions that have a clock record, so a missing clock is noticed. |

A file whose `format` is anything else is not a player archive, and import refuses it.

## Sections

Every section is present in an archive this version writes, even when it is empty, and every record has every field of its record type. `null` means "not recorded": a value the player's Spot64 did not record, never "zero" or "none".

| Section | Holds |
|---|---|
| `player` | The player: ID, creation time and preferences |
| `profile` | Display name and rating, or `null` |
| `onboarding` | A declaration and outcome from the older first-run form, or `null` |
| `play_sessions` | Games played against Spot64 and their settings |
| `play_clocks` | The clock of each timed play session |
| `session_hint_reveals` | Hints revealed during play |
| `positive_move_credits` | Credit for good moves in play, with its proof |
| `sparring_attempts` | Sparring attempts from reviewed positions |
| `checkpoint_attempts` | Foundations checkpoint attempts |
| `checkpoint_positions` | The positions and answers of each checkpoint attempt |
| `unit_openings` | When the player first and last opened each [foundations unit](foundations-path.md#progress-records) |
| `blind_tests` | [Blind transfer tests](evaluation/transfer-probes.md#what-spot64-saves), and the rest agreed before one |
| `blind_test_positions` | The positions and answers of each blind transfer test |
| `repertoires` | Opening repertoires |
| `repertoire_attempts` | Repertoire training answers |
| `games` | The player's games |
| `positions` | Positions of those games |
| `engine_analyses` | Stored engine analysis of those positions |
| `review_moves` | Move-by-move review of those games |
| `analysis_jobs` | Analysis requests for those games |
| `lesson_opportunities` | Lessons made from the player's mistakes, with their explanation outcome |
| `evidence` | Evidence behind diagnoses and lessons |
| `profile_observations` | Observations of the player's skills |
| `lesson_attempts` | Lesson answers |
| `transfer_positions` | Built-in practice positions the player's measurements refer to (catalogue, never changed by import) |
| `transfer_measurements` | Results on those practice positions |
| `coach_student_links` | Coach sharing the player granted or received |
| `skill_states` | Estimated skill per concept |
| `review_schedules` | When each item is due for review |
| `schedule_review_observations` | Every review that moved a schedule |
| `study_sessions` | Study sessions |
| `content_attempts` | Answers to puzzles and other built-in content |
| `uncounted_content_attempts` | Repeat answers that did not count |
| `puzzle_runs` | Puzzle runs and their progress |
| `puzzle_mode_bindings` | Which puzzle mode each run belongs to |
| `puzzle_content_items` | Imported puzzles the player's records refer to (catalogue, never changed by import) |
| `puzzle_rating` | The player's puzzle rating, or `null` |
| `puzzle_daily_sets` | Daily puzzle sets |
| `puzzle_daily_slots` | The puzzles of each daily set |
| `puzzle_rating_events` | Every change to the puzzle rating |
| `habit_policy` | When the player's habit ledger starts, or `null` |
| `habit_goals` | Practice goals |
| `habit_days` | Practice days |
| `habit_credits` | Practice that counted toward a goal |
| `pattern_targets` | Patterns the player is working on |
| `pattern_awards` | Patterns the player has shown |
| `pattern_award_evidence` | The games behind each pattern award |

Not included: lesson and course pack files (save each from **Library → Community lesson packs**), the foundations path file, explanation settings (they belong to the installation), and the built-in catalogue, which archives refer to by ID. An archive whose records refer to a built-in item that a later Spot64 no longer has is refused.

The schema checks the envelope, the sections and each record's fields and JSON types. Import checks much more: that every record belongs to the player, that records refer to each other correctly, that moves replay and that schedules match the reviews that moved them. A file can match the schema and still be refused.

## Versions

| Version | Written by | What it changed |
|---|---|---|
| 0 | 0.1.0 to 0.3.5 | No `archive_version`. 0.1.0 has no `uncounted_content_attempts`. Lesson opportunities gained their `explanation_*` fields in three steps: none before 0.3.2, only `explanation_digest` in 0.3.2 and 0.3.3, all but `explanation_sentence_proofs` in 0.3.4. 0.1.0 and 0.2.0 write times without a time zone, meaning UTC. |
| 1 | 0.3.6 to 0.3.8 | Adds `archive_version`. A lesson may record a request too large for its model (`request_too_large`), which earlier versions cannot read. |
| 2 | 0.3.9 | Adds `checkpoint_attempts` and `checkpoint_positions`. |
| 3 | 0.3.10 and 0.3.11 | Adds `format`. |
| 4 | Previews 0.3.12 and 0.3.13 | Adds `foreign_reviews`. |
| 5 | 0.3.14 to 0.3.16 | Removes `foreign_reviews`. |
| 6 | Releases after 0.3.16 | Adds `unit_openings`, `blind_tests` and `blind_test_positions`. |

Import upgrades an older archive one version at a time before checking it. It fills in only what that version could not have written, and drops only a section a later version removed:

- **0 → 1:** `uncounted_content_attempts` becomes empty when absent (0.1.0 recorded no repeat answers). Each `explanation_*` field a lesson opportunity lacks is added as `null`: it was not recorded, which for the outcome is different from `not_attempted`.
- **1 → 2:** `checkpoint_attempts` and `checkpoint_positions` become empty; no checkpoint progress existed.
- **2 → 3:** the format name.
- **3 → 4:** `foreign_reviews` becomes empty; no foreign review could be brought in.
- **4 → 5:** `foreign_reviews` is dropped; it must be present.
- **5 → 6:** `unit_openings`, `blind_tests` and `blind_test_positions` become empty; opened units were not recorded, and no blind test could be taken.

After these steps the archive must be complete. Import refuses, naming the section and field:

- a missing section, or a record missing a field, that the steps above do not add: no released version left one out, and filling it in would invent a value;
- an unknown section or field;
- a value of the wrong JSON type, such as a number written as text or a number where `true` or `false` belongs.

Files from development builds before 0.1.0, such as review schedules with an interval and ease instead of scheduling state, are refused.

`tests/fixtures/player_archives` holds archives written by the code of 0.1.0, 0.2.0, 0.3.0, 0.3.2, 0.3.4, 0.3.5, 0.3.8, 0.3.9, 0.3.11 and 0.3.16, and a test restores each one.

## What import changes on purpose

- Sections and fields an older version could not write are filled in as above.
- Times without a time zone are read as UTC, and are written with `Z` when exported again.
- Sparring attempts, repertoire attempts and schedule observations are restored as `historical`: an archive is a record of past training, not a new verified answer.
- An archive without a habit policy starts the habit ledger at the time of import, so earlier practice does not turn into new rewards.
- An archive without onboarding restores it as not offered.

## Compatibility policy

- **When the version rises:** with any change to what an archive may contain: a section, a field, or a value an earlier Spot64 does not accept. The schema of each version has a recorded digest, and a test fails when the generated schema changes while the version does not.
- **Older Spot64, newer archive:** Spot64 refuses an archive of a newer version, or a file that is not a player archive, before reading its records, and changes nothing. 0.3.6 to 0.3.9 refuse a newer archive by its version. 0.3.5 and earlier read no version: they import the parts they recognise and drop the rest, or report records they cannot read as malformed. Update Spot64 before importing an archive from a newer version.
- **How long versions stay importable:** every archive written by a released build (Stable or Preview) from 0.1.0 on, with no end date. Withdrawing a version would be a breaking change, announced in the change log with a route through a release that still reads it. Files from development builds before 0.1.0 are not covered.
- **All or nothing:** an import either restores the whole archive or changes nothing. Every refusal happens before anything is written, and the whole import is one database transaction. It needs the player's own access token and refuses a player who already exists.
- **Size:** import reads archives up to 256 MiB, about 2,000 analysed games: games analysed by Spot64's own pipeline add about 134 KB each to an archive on average (85 KB at the median, 372 KB for the largest measured). A larger file is refused with 413 before it is parsed: before anything is read when its declared length is over the limit, and otherwise as soon as it passes the limit. An export larger than the limit is still written in full, with a `Spot64-Archive-Notice` response header naming its size and the limit ("This archive is 300 MiB; import accepts at most 256 MiB, so it cannot be restored into Spot64 as it is."). No Spot64 screen saves archives yet; a client that saves one should show that notice. A file that is not JSON, not a player archive, of a newer version, or with an unknown, missing or wrongly typed field is refused with 400, another player's token with 403, and a player who already exists with 409.

## Related formats

Other Spot64 files follow the same convention: a `format` name and a whole-number version, read before anything else, with unknown ones refused by name. Lesson pack files use `format: "spot64-lesson-pack"` with `format_version` ([lesson packs](lesson-packs.md)), and so do training records, `format: "spot64-training-record"` ([training record](training-record.md)). The player archive keeps the name `archive_version` because released versions of Spot64 read that field.
