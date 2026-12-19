# Training record

A training record is one JSON file holding a player's review schedules and the training behind them: every review, the attempt each review cites, the transfer tests schedules point at, the study sessions those attempts belong to, and reviews brought in from another app's review log. It is separate from the [player archive](player-archive.md), which holds everything a player owns. `GET /v1/players/{player_id}/training-record` writes it on the local server for that player, with the player's own access token, and `POST` to the same path imports it ([Import](#import)); nothing is sent anywhere else.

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

## Import

`POST /v1/players/{player_id}/training-record` imports a training record into that player, who must already exist, with the player's own access token. It merges the file into the player's records; nothing is ever deleted. The response counts, for every section, what was added, what was already present, what was finished and which schedules were brought forward.

- **Whose records:** only the player named in the file. A record of another player is refused.
- **Identity:** a record is the same record when it has the same ID. A review is the same review when it came from the same attempt (`source_kind` and `source_id`), and its ID must agree; one attempt never gives two reviews. A schedule is the same schedule when it has the same item.
- **Records the target lacks** are added. **Identical records** are skipped and counted as already present; times compare as instants, and `verification_status` is not compared.
- **Finishing:** a study session, puzzle run, sparring attempt or transfer test that this Spot64 holds unfinished, and the file holds finished, with the same identity and the same references, is finished from the file. A finished record never changes, and a file that holds it unfinished leaves it as it is.
- **Schedules** are judged item by item, on their reviews:
  - an item this Spot64 has no schedule for gets the file's schedule as written;
  - when the file brings no review this Spot64 lacks, this Spot64's schedule stays, unless both hold exactly the same reviews with different scheduling state, which is refused;
  - when the file holds every review this Spot64 has for the item, plus later ones, the later reviews are replayed onto this Spot64's schedule in order of time, then source. The file's schedule is accepted only when the replay gives exactly its state, step, stability, difficulty, due date and last review; it is then written as the file holds it;
  - when each side holds reviews of the item the other lacks, the import is refused;
  - a schedule's retirement and topic are not compared, because they can change without a review (a taxonomy update retires schedules or renames their topics). A schedule brought forward takes the file's retirement and topic; otherwise this Spot64's stay.
- **References:** every item, lesson opportunity, puzzle, transfer position, repertoire, move review, position, engine analysis and play session a record names must already exist here and, apart from catalogue puzzles and transfer positions, be the player's. One that is missing refuses the import. Import never adds catalogue rows.
- **Every other difference** refuses the import, naming the first conflict and the number of conflicts.
- **What it changes:** imported reviews move schedules only. Competency, puzzle ratings and habit credits are not recomputed, and no reward runs. Foreign reviews change nothing else.

A refused import changes nothing: every check, and every replay, runs before the first write, and the import is one database transaction. A file that is not JSON, not a training record, of a newer version, or with an unknown, missing or wrongly typed field is refused with 400; a file that conflicts with this Spot64's records, or names records it does not have, is refused with 409. The player's token is checked before the file is read. A file over 64 MiB is refused with 413: before anything is read when its declared length is over the limit, and otherwise as soon as it passes the limit.

### What import changes on purpose

- Reviews, sparring attempts and repertoire attempts added from a file are `historical`, as in a player archive: a file is a record of past training, not a new verified answer. A record this Spot64 recorded itself keeps its status.

## A review log from a widely used flashcard app

`POST /v1/players/{player_id}/training-record/foreign-review-log` takes `{"review_log": [...]}`, the rows of a review log from a widely used flashcard app, and answers with a training record whose only filled section is `foreign_reviews`. It writes nothing; import that file as any other training record. It needs the player's own access token and runs on the local server only.

Each row has nine whole-number fields. A row with another field, a missing one, a value that is not a whole number, or a value outside the source's own range is refused, naming the row and the field; so is the same review twice.

### From the log to Spot64

| Source field | Its meaning in the source | In Spot64 |
|---|---|---|
| `id` | The review time, in milliseconds since 1970 UTC; also the review's identity in the source | `reviewed_at` as that instant, and `source_review_id` as written. The source may shift an ID by a few milliseconds to keep IDs unique, so the time can be off by that much |
| `cid` | The card's identity in the source | `source_card_id`, opaque. It names no chess position, so `item_id` is `null`, not recorded |
| `usn` | A counter for the source's own sync | Dropped: it means nothing outside the source |
| `ease` | The button pressed: 1 Again, 2 Hard, 3 Good, 4 Easy; 0 when the row records no answer | `source_grade`, as pressed, or `null` for 0. It is a self-assessment, not a checked answer, so it is never a Spot64 `rating`, `success` or `hints_used`, which stay `null` |
| `ivl` | The new interval: days when positive, seconds when negative | `source_interval`, as written |
| `lastIvl` | The previous interval, in the same convention | `source_previous_interval`, as written |
| `factor` | An ease in thousandths under one of the source's schedulers, an encoded difficulty under another, or 0; a row does not say which | `source_factor`, as written and never interpreted: it is never read as FSRS difficulty or as an ease |
| `time` | The answer time in milliseconds, capped by a source setting, 0 when there was no answer | `source_answer_ms`, as written. It is not Spot64's solve time, so `elapsed_ms` stays `null` |
| `type` | 0 learning, 1 review, 2 relearning, 3 early review in a filtered deck, 4 manual change, 5 rescheduling | `source_review_type`: `learning`, `review`, `relearning`, `filtered`, `manual` or `rescheduled`. Any other number is refused, never read as learning |

A foreign review's ID is derived from the player, `cid` and `id`, so the same log always gives the same records and importing it again adds nothing. Foreign reviews are kept apart from the reviews Spot64 observed: they move no schedule, no competency and no statistic, and they are never `historical`, which means a review Spot64 recorded with its own inputs.

### From Spot64 to the log

Spot64 writes no review log in the source's layout. Mapping its reviews there would lose:

- **Identity:** Spot64 items have text IDs and the source's card IDs are numbers; a review's source attempt has no field.
- **Timing:** a solve time Spot64 did not record has no representation in the source's whole-number answer time; writing 0 would invent one. Review times that collide would have to be shifted to keep IDs unique.
- **Rating:** Spot64 derives its rating from success, hints and solve time; the source holds only the button. Hints have no field.
- **Scheduling:** Spot64 stores a due date per schedule, not an interval or a difficulty per review; those could only come from replaying the scheduler. Filtered, manual and rescheduling rows have no Spot64 counterpart, and retirement has no source counterpart.
- **Trust:** verification status, input provenance and the review kind have no field.

## Versions

| Version | Written by | What it changed |
|---|---|---|
| 1 | Releases after 0.3.11 | The first version. |

## Compatibility policy

- **When the version rises:** with any change to what a training record may contain: a section, a field, or a value an earlier Spot64 does not accept. The schema of each version has a recorded digest, and a test fails when the generated schema changes while the version does not.
- **Older Spot64, newer file:** Spot64 refuses a training record of a newer version, or a file that is not a training record, before reading its records, and changes nothing. Update Spot64 before importing a file from a newer version.
- **How long versions stay importable:** every version, with no end date. Withdrawing one would be a breaking change, announced in the change log with a route through a release that still reads it.
- **All or nothing:** an import either applies the whole file or changes nothing. Importing the same file again, or a file that overlaps one already imported, adds nothing it already added.

## Related formats

The training record follows the convention of Spot64's other files: a `format` name and a whole-number version, read before anything else, with unknown ones refused by name ([player archive](player-archive.md#related-formats)).
