# Foundations path

The foundations path is a course shipped with Spot64. Each unit ends with a checkpoint test. This page explains what Spot64 records about your checkpoints and what goes into a player export.

## Progress records

A checkpoint attempt records:

- `id` and `player_id`: the attempt's ID and the player who took it.
- `pack_id`, `pack_version` and `pack_sha256`: the path file's ID, version and SHA-256 fingerprint when the attempt began.
- `unit_id`: the unit the checkpoint belongs to.
- `state`: `open` (in progress), `passed`, `failed` or `interrupted` (ended without a pass or fail result).
- `positions`, `review` and `pass_mark`: the total position count, review position count and pass mark from the unit when the attempt began.
- `started_at`, `finished_at` and `retry_from`: when the attempt began, when it ended (blank while open), and when another attempt may begin after a failure (blank otherwise).

A checkpoint position records:

- `id`, `attempt_id` and `player_id`: the position record's ID, its attempt and the player who saw it.
- `position`: its order within the attempt, starting at zero.
- `page_id` and `review`: the source page and whether this was a review position.
- `position_key` and `concepts`: the normalised chess position and the page's concept IDs as recorded for that position.
- `served_at` and `answered_at`: when the position was shown and when it was answered, if those events occurred. A shown position counts as seen even if you did not answer it.
- `move` and `verdict`: the submitted move and its result, both blank until answered. `accepted` means it matched a checked answer, `sound` means the engine rated it good, and `not_accepted` means neither applied.

Checkpoint records never update a skill estimate. The unit, page and pack IDs refer into the path file, so your progress survives a revised file that keeps those IDs.

## Export and archive version 2

Player exports from this version have `archive_version` 2 and include `checkpoint_attempts` and `checkpoint_positions`. Earlier versions that check the archive format refuse format 2 by name instead of silently dropping checkpoint progress. Version 1 archives still import. The path file itself is not included in the archive, just as lesson pack files are not included.

Deleting your player data or using **Reset learning progress** removes both kinds of checkpoint records.
