# Training record

A training record is one JSON file holding a player's review schedules and the training behind them: every review, the attempt each review cites, the transfer tests schedules point at, the study sessions those attempts belong to, and reviews brought in from another app's review log. It is separate from the [player archive](player-archive.md), which holds everything a player owns. `GET /v1/players/{player_id}/training-record` writes it on the local server for that player, with the player's own access token; nothing is sent anywhere else.

The format is named and versioned. The file this version writes is described by [`schemas/training-record.schema.json`](../schemas/training-record.schema.json) (JSON Schema, draft 2020-12), generated from the record models by `uv run python -m spot64.learning.training_record`.

## Envelope

| Field | Value |
|---|---|
| `format` | `"spot64-training-record"`. |
| `format_version` | A whole number, raised with every change to what a training record may contain. |
| `player_id` | The player whose record it is. |

The file carries no access token or credential, no export time and no installation identity. Records carry their own identities and times.

## Sections

Every section is present, even when it is empty, and every record has every field of its record type: the same fields as the section of the same name in a player archive. `null` means "not recorded", never "zero" or "none". Every time carries a time zone and is written in UTC.

| Section | Holds |
|---|---|
| `review_schedules` | Every review schedule of the player, retired ones and those not yet reviewed included: scheduling state, due date, last review, topic and retirement |
| `schedule_review_observations` | Every review: the item, the attempt it came from (`source_kind` and `source_id`), its success, hints, solve time, rating and time |
| `lesson_attempts` | Each lesson attempt a review cites |
| `puzzle_runs` | Each puzzle run a review cites |
| `content_attempts` | The content attempt each carried puzzle run records when it finishes, which has the run's ID |
| `sparring_attempts` | Each sparring attempt a review cites |
| `repertoire_attempts` | Each repertoire attempt a review cites |
| `transfer_measurements` | Each transfer test a schedule or review points at, including tests scheduled but not yet taken |
| `study_sessions` | Each study session a carried lesson attempt or puzzle run belongs to |
| `foreign_reviews` | Reviews brought in from another app's review log: the source's values as written, and `null` for every Spot64 review field the source cannot supply. They change no schedule |

Not included: competency estimates, puzzle ratings, habit credits, attempts no review cites, and everything the records point at: games, positions, analyses, lesson opportunities, play sessions, repertoires and puzzles. A record names those by ID.

The schema checks the envelope, the sections and each record's fields and JSON types. It does not check that records belong to the player, that the records they name exist, which reviews are the same review, or how a schedule may move; a file can match the schema and still be refused.

## Versions

| Version | Written by | What it changed |
|---|---|---|
| 1 | Releases after 0.3.11 | The first version. |

## Compatibility policy

- **When the version rises:** with any change to what a training record may contain: a section, a field, or a value an earlier Spot64 does not accept. The schema of each version has a recorded digest, and a test fails when the generated schema changes while the version does not.
- **Older Spot64, newer file:** Spot64 refuses a training record of a newer version, or a file that is not a training record, before reading its records, and changes nothing. Update Spot64 before importing a file from a newer version.
- **How long versions stay importable:** every version, with no end date. Withdrawing one would be a breaking change, announced in the change log with a route through a release that still reads it.

## Related formats

The training record follows the convention of Spot64's other files: a `format` name and a whole-number version, read before anything else, with unknown ones refused by name ([player archive](player-archive.md#related-formats)).
