# Foundations path

The foundations path is a course shipped with Spot64. Each unit ends with a checkpoint test. This page explains how the path is installed, how a checkpoint works, what Spot64 records about your units and checkpoints, and what goes into a player export.

## The path file

The path is one [format 3 lesson pack](lesson-packs.md#format-3-units-and-checkpoints), `src/spot64/learning/foundations-path.json`, with the ID `spot64-foundations`, released under CC0-1.0. Opening the path installs it for you as a **built-in pack**: it is not listed among the packs you added, does not count toward their limit and cannot be uninstalled. The engine checks it on your computer like any pack before its checkpoints can start. When a new Spot64 version ships a changed file, opening the path replaces your copy and checks it again; your progress is kept, because it refers to unit and page IDs. Opening the path also checks your copy again when its check failed or could not run, for example when Spot64 closed during it. In the API, opening is `POST /v1/foundations`; `GET /v1/foundations` only reads an opened path and starts no engine work.

**Saving the file shows the checkpoints.** **Save the path file**, and `GET /v1/lesson-packs/spot64-foundations/file`, return the whole file, with every checkpoint position and its answers. This is on purpose ([#480](https://github.com/spot64-chess/spot64/issues/480)). The file is public in Spot64's repository anyway, so leaving the positions out would hide nothing. A copy without them would no longer match the SHA-256 fingerprint of the file the engine checked, and its units would not be valid format 3 units. The saved file is for reading and for keeping: it cannot be added again as a pack, because its ID belongs to the built-in path. A checkpoint shows positions you have not seen in Spot64; if you read them in the file first, it tests your memory of them. The [user guide](user-guide.md#study-the-foundations) says so next to the button.

Units are listed in order and nothing is locked: a unit's prerequisites only say which unit teaches each one and whether you have passed it.

## Checkpoints

- **An attempt** shows the unit's own positions and, after the first unit, review positions from earlier units, spread through the attempt. The numbers come from the file: in the shipped path, 5 positions, 2 of them review, and 4 right to pass.
- **Unseen positions.** An attempt takes the first positions of the unit, in file order, that you have never been shown in any attempt, compared by page and by position. A position counts as shown as soon as it is on the board, answered or not. Positions that the engine did not confirm on your computer are never shown; if too few are left for an attempt, the unit says how many were not confirmed.
- **Answering.** There are no hints, and your first move decides. A move among the position's checked answers is correct. Any other move is saved at once as not accepted, before the engine looks at it: the path's check already confirmed that each position's answers hold every move the engine rates as good. The engine then searches the position as the check does: if it now rates your move as good, the move counts as correct after all; otherwise the board shows the engine's reply to your move and the position's answers. Without a working engine, the move stays not accepted.
- **Resuming.** Every answer is saved as you make it, so a closed app resumes at the next position. A unit has at most one open attempt.
- **Result.** With at least the pass mark the unit is passed, and it stays passed when a later version of the path changes it; the version it was passed on is shown. Otherwise a new attempt opens 24 hours after the last answer, with positions you have not seen, and the unit links to its introduction, its example and the imported puzzle catalogue's themes the [concept graph](concept-ontology.md) links to its concepts.
- **Used up.** When fewer unseen positions are left than an attempt needs, no attempt starts; a later version of the path can add positions.
- **Updates.** If the path changes while an attempt is open, the attempt ends as interrupted. It counts neither way and starts no wait, and the positions it showed stay seen.

## Suggested units

A unit is **suggested** when a diagnosis about what it teaches keeps coming back in your own games:

- The diagnosis code is one Spot64 trusts: it passed the measured precision gate (`TRUSTED_CODES` in `src/spot64/learning/diagnosis/trust.py`). Other codes never suggest a unit.
- It recurs: the patterns report counts it in at least 3 different analysed games, from the lessons it shows you.
- The [concept graph](concept-ontology.md) links the code to a concept the unit teaches. A trusted code whose concepts no unit teaches suggests nothing.

The unit shows the diagnosis and in how many games it was found, and the patterns report names the unit beside the diagnosis. Both are worked out each time they are shown, so a suggestion goes away when the diagnosis stops recurring or loses its trust. A suggestion locks and unlocks nothing; the order of the path and your progress are unchanged. When any lesson from your games has a trusted diagnosis about a unit's concepts, the unit's practice also links to **Your mistakes**.

## Progress records

An opened unit records:

- `id` and `player_id`: the record's ID and the player who opened the unit.
- `pack_id` and `unit_id`: the path and the unit.
- `first_opened_at` and `last_opened_at`: when you first and last opened it. Nothing else about your reading is recorded.

A unit names its idea and teaches it, so the coming [blind transfer test](evaluation/transfer-probes.md) counts that idea as trained from then on. Units opened before version 6 of the player archive were not recorded, and looking at the list of units doesn't count.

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

Neither these records nor opened units ever update a skill estimate. The unit, page and pack IDs refer into the path file, so your progress survives a revised file that keeps those IDs.

## Export and archive version 2

Player exports from archive version 2 on include `checkpoint_attempts` and `checkpoint_positions`. Earlier versions that check the archive format refuse format 2 and later by name instead of silently dropping checkpoint progress. Archive version 6 adds `unit_openings`. Earlier archives still import ([player archive versions](player-archive.md#versions)). The path file itself is not included in the archive, just as lesson pack files are not included.

An imported position whose page the installed path no longer has, or has in another position, is shown on its own board, without the page's text, accepted moves or explanation. If an open attempt holds such a position, it ends as interrupted when you next answer, as it does after a path update, and you can start the unit again.

Deleting your player data or using **Reset learning progress** removes the opened units and both kinds of checkpoint records.
