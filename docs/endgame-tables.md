# Endgame tables

Spot64 gives the exact result of a position with few pieces from Syzygy endgame tables. An exact result is proved for every line of play, unlike an engine score, which is an estimate. Where no verified table covers a position, Spot64 says there is no exact result and never presents an estimate as one.

## Which tables

| Set | Materials | Files | Size | How Spot64 gets them |
|---|---|---|---|---|
| Three and four pieces | 35 | 70 | 4.1 MiB | Bundled with Spot64 |
| Five pieces | 110 | 220 | 934 MiB | Not yet available |

Each material has a results file (`.rtbw`, win, draw or loss) and a distance file (`.rtbz`, plies to the next capture or pawn move). Both are needed: the distance is what applies the fifty-move rule.

`src/spot64/content/tablebases/manifest.json` pins every file of both sets: its name, number of pieces, size, SHA-256, the checksum the generator embedded in its last 16 bytes, and its set. Licence, source and verification are recorded in [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md#syzygy-3--and-4-piece-tablebase-data).

## Results

`src/spot64/providers/engine/tablebase.py` is the only code that reads tables. `open_tables(directories)` opens each file whose size, SHA-256 and embedded checksum all match the manifest; any other file is never opened, because probing a damaged file is undefined behaviour. A material is covered when its own files and every table it can lead to, by captures and promotions, verified.

Verification checks the bytes on disk when the tables are opened. python-chess reads a file at its first probe, so it reads whatever is on disk then. Spot64 changes table files only by writing a new file, renaming it into place and reopening the tables. Another program that rewrites a table file in Spot64's data folder after it verified is not detected, and a probe of that file can fail or not return.

Review, drills and detectors share one instance per process, `installed_tables()`, so they always agree on what is installed. It reads the bundled directory first, then `tablebases/` inside `SPOT64_DATA_DIR` when that is set; a bundled table is never replaced by a copy there. `reload_installed_tables()` opens them again after tables are added or removed.

`probe(board)` gives, for the side to move, one of:

| Result | Meaning |
|---|---|
| `win` | A win, whatever the defence. |
| `win_but_claimable_draw` | Mate can be forced, but not before the defender can claim a draw under the fifty-move rule. |
| `draw` | A draw with best play. |
| `loss_but_claimable_draw` | Lost, but the fifty-move rule lets the defender claim a draw first. |
| `loss` | A loss, whatever the defence. |

Every result except `draw` carries the plies to the next capture or pawn move along the tables' line. `probe_moves(board)` gives the result after each legal move, for the player making it.

Otherwise the probe says why there is no exact result:

| Reason | When |
|---|---|
| `not_standard` | The board is a variant or an illegal position. |
| `castling_rights` | Either side may still castle; the tables hold no such positions. |
| `not_covered` | No verified table holds this material, including every position with more pieces than the installed tables. |
| `unverified` | A file for this material is present but does not match the manifest. |
| `missing_table` | This material verified, but a table it can lead to did not. |
| `unreadable` | A verified file could no longer be read at its first probe. |
| `near_fifty_move_limit` | The outcome depends on one ply the tables round away (below). |

### The fifty-move rule

The tables assume the halfmove clock is zero. Spot64 applies the board's clock: a win stands only when the next capture or pawn move comes before the clock reaches 100 plies, when a draw can be claimed. The stored distance can be one ply shorter than the true one, so a win stands when the distance, one ply and the clock together are at most 100, becomes a claimable draw when the distance and the clock alone pass 100, and otherwise has no exact result. With a clock of zero the tables' own rounding never changes the outcome. A claimable draw is a draw only if a player claims it, as with every draw by the fifty-move rule.

Checkmate ends the game before a draw can be claimed, so the clock never changes it: a checkmated position is a `loss` with 0 plies, and a position with mate in one is a `win` with 1 ply, whatever the clock.
