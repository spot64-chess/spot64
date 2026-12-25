# Endgame tables

Spot64 gives the exact result of a position with few pieces from Syzygy endgame tables. An exact result is proved for every line of play, unlike an engine score, which is an estimate. Where no verified table covers a position, Spot64 says there is no exact result and never presents an estimate as one.

## Which tables

| Set | Materials | Files | Size | How Spot64 gets them |
|---|---|---|---|---|
| Three and four pieces | 35 | 70 | 4.1 MiB | Bundled with Spot64 |
| Five pieces | 110 | 220 | 934 MiB | Optional desktop download or manual install |

Each material has a results file (`.rtbw`, win, draw or loss) and a distance file (`.rtbz`, plies to the next capture or pawn move). Both are needed: the distance is what applies the fifty-move rule.

`src/spot64/content/tablebases/manifest.json` pins every file of both sets: its name, number of pieces, size, SHA-256, the checksum the generator embedded in its last 16 bytes, and its set. Licence, source and verification are recorded in [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md#syzygy-3--and-4-piece-tablebase-data).

## Install and remove the five-piece set

In the desktop app, choose **Settings → Downloads → Endgame tables → Download five-piece tables**. Spot64 checks free space for the remaining files plus 64 MiB. It gets results and distances over HTTPS from the [Lichess tablebase mirror](https://tablebase.lichess.ovh/tables/standard/). Each file goes to a temporary `.part` file and is checked against the manifest before it replaces the final file. Cancel keeps the verified files; starting again skips them. Spot64 cleans up unfinished parts on the next desktop start.

On browser and container servers, put the files in `tablebases/` inside `SPOT64_DATA_DIR`, then restart the server. With the Docker image's usual `/data` volume, set `SPOT64_DATA_DIR=/data` (for example, `docker run -e SPOT64_DATA_DIR=/data …`) and put the files in `/data/tablebases` in that volume. Nothing downloads automatically.

**Remove five-piece tables** in the desktop app deletes only the named five-piece files and their unfinished parts. The bundled tables stay in place, and resetting learning progress or deleting player data does not affect the download.

## Results

`src/spot64/providers/engine/tablebase.py` is the only code that probes tables. A material is covered when its own files and every table it can lead to, by captures and promotions, verified. An unchecked file is never opened, because probing a damaged file is undefined behaviour.

Bundled files are always hashed. In the data folder, `verified.json` records a checked file's size and nanosecond modification time, tied to the pinned SHA-256. If the stamp still matches, startup skips hashing that file. A missing stamp, changed file or changed pin requires a fresh check of the size, SHA-256 and embedded checksum. The stamp is a local performance cache, not a signature; delete it to force rechecking. The server starts warming the provider in a background thread during startup. Quitting stops that check within one 1 MiB read; the files it finished keep their stamps, so the next start goes on from there.

Verification checks the bytes on disk when the tables are opened. python-chess reads a file at its first probe, so it reads whatever is on disk then. Spot64 changes table files only by writing a new file, renaming it into place and reopening the tables. Another program that rewrites a table file in Spot64's data folder after it verified is not detected, and a probe of that file can fail or not return.

Review, drills and detectors share one instance per process, `installed_tables()`, so they always agree on what is installed. It reads the bundled directory first, then `tablebases/` inside `SPOT64_DATA_DIR` when that is set; a bundled table is never replaced by a copy there. `reload_installed_tables()` opens them again after tables are added or removed.

`probe(board)` gives, for the side to move, one of:

| Result | Meaning |
|---|---|
| `win` | A win, whatever the defence. |
| `win_but_claimable_draw` | Mate can be forced, but not before the defender can claim a draw under the fifty-move rule. |
| `draw` | A draw with best play, or by the seventy-five-move rule (below). |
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
| `near_fifty_move_limit` | At the fifty-move limit, the outcome depends on one ply the tables round away, and the moves from the position do not settle it (below). |
| `near_seventy_five_move_limit` | The same at the seventy-five-move limit (below). |
| `lookup_failed` | An online lookup the player asked for got no usable answer (below). |

### The fifty-move rule

The tables assume the halfmove clock is zero. Spot64 applies the board's clock as the FIDE rules do: the player to move may claim a draw once the clock reaches 100 plies, or at 99 with a move that is not a capture or pawn move. A win stands only when the next capture or pawn move comes before the defender can claim. The stored distance can be one ply shorter than the true one, so a win stands when the distance, one ply and the clock together are at most 100, and becomes a claimable draw when the distance and the clock alone pass 100. Between the two the outcome depends on the ply the tables round away, and Spot64 works it out from the moves instead: the position gets the best result any legal move gives, judging each move by the tables. When one of those moves is itself in that band and no other move already gives the best possible result, the position has no exact result. With a clock of zero the tables' own rounding never changes the outcome. A claimable draw is a draw only if a player claims it, as with every draw by the fifty-move rule.

A capture or pawn move that keeps the win, and checkmate, end the count before the defender moves again, so the clock never changes them: a checkmated position is a `loss` with 0 plies, and a position with such a move or a mate in one is a `win` with 1 ply, at any clock below 150.

The result after a move is the result of the position it leads to, so an exact result never contradicts its moves: no move does better than it, and it is a win whenever a move wins. With every move settled, the best move's result is the position's, except that with the clock at 99 or more the player to move can claim instead of moving, so a lost position can be a claimable draw while every move loses. A position near the limit can still have no exact result while a move from it has one, when that move's result needed a further ply; Spot64 looks only one ply ahead, so a probe stays within one set of table lookups per legal move.

### The seventy-five-move rule

After 75 moves by each side with no capture or pawn move, the game is drawn without a claim, unless the move that completed them gave mate (FIDE 9.6.2). Spot64 applies this too:

- With the clock at 150 or more the game is over and the result is `draw`, whatever the material and whether or not the tables hold it, and every move from it is a `draw`. The exception is a mate given by the 150th ply, at a clock of exactly 150; a mate at a later clock came after the game was already drawn.
- A win or loss needs its next capture or pawn move by ply 150. When the distance and the clock together pass 150, the result is `draw`. When they make exactly 150, the outcome depends on the ply the tables round away and is worked out from the moves, as at the fifty-move limit; when the moves do not settle it, the reason is `near_seventy_five_move_limit`. For example, rook against king with 23 plies to mate is a claimable draw at a clock of 126 and a `draw` at 128.
- A win or loss the fifty-move rule already turns into a claimable draw has a stored distance past 100 that may count a later phase's 100 plies. It becomes a `draw` only when even the distance less 100, with the clock, passes 150. Otherwise it stays a claimable draw: the tables cannot tell whether its later phases could finish before ply 150.

## Game review

Each move in `GET /v1/games/{game_id}/review` has an `exact` field with `before` and `after` results (both from the mover's side) and a `verdict`. Each result includes `outcome` and `plies_to_zeroing`. The field is `null` unless verified local tables can give both results. Review only probes positions with at most five pieces and no castling rights.

For the verdict, both claimable outcomes count as draws with best play: a player who would lose can save the draw by claiming it. The `before` and `after` outcomes still distinguish a claimable draw from an outright draw. An unchanged result is `kept`, a better one is `improved`, and a worse one is `win_to_draw`, `draw_to_loss` or `win_to_loss`. In particular, giving the defender a draw claim changes a win to a draw for the verdict, even if the defender did not claim it in the game.

When the exact result and the engine's band disagree, the move panel says so in one sentence:

- the move gave away a win or a draw, and the engine rated it sound or only an inaccuracy;
- the move kept the result, and the engine rated it a mistake or a blunder.

Other pairs get no sentence. A mistake or a blunder that gave away the result agrees with the tables, and an inaccuracy that kept it is only a small drop in the engine's estimate. An unscored move has no estimate to compare.

Review computes this field on read. It describes what the tables prove about the positions, not how the game was adjudicated. It does not change stored scores, move bands, accuracy, band counts or reports.

## Online lookup

Positions with six or seven pieces, and any the installed tables do not cover, can be looked up on the public table service at `https://tablebase.lichess.ovh/standard` (`src/spot64/providers/engine/tablebase_remote.py`). Only `POST /v1/games/{game_id}/review/{ply}/exact-online` does it, and only the review's **Send this move’s positions to look up the result online** button calls it. The route sends each of the move's two positions the local tables cannot answer, once, with its halfmove clock; nothing is stored, cached or retried. Reading a review never contacts the service. Each player may have one lookup running at a time and start ten in any 60 seconds, and each server process runs at most four at a time (the counts are not shared between processes); a lookup over a limit is refused with 429 (`exact_online_busy`) before anything is sent.

The service's categories map to the results above: `win` and `syzygy-win` to `win`, `cursed-win` to `win_but_claimable_draw`, `draw` to `draw`, `blessed-loss` to `loss_but_claimable_draw`, `loss` and `syzygy-loss` to `loss`. `maybe-win` and `maybe-loss` depend on a rounded ply and give no result (`near_fifty_move_limit`, 422). The service does not apply the seventy-five-move rule, so Spot64 applies it to the answer from the service's distance and the position's clock, as above. It uses the unrounded distance when the service gives one, and `plies_to_zeroing` is the distance it used. When the distance is rounded and the next capture or pawn move could come on ply 150 or one later, the answer's moves decide a win that comes at once: a mate, or a capture or pawn move the service calls won, is a `win` with 1 ply. Otherwise there is no result (`near_seventy_five_move_limit`, 422). A finished game is never sent: a clock of 150 or more is a `draw`, except for a mate given by the 150th ply, and a checkmated position is a `loss` with 0 plies. `unknown` gives `not_covered` (422), and a failed request, an unexpected category or a non-JSON answer gives `lookup_failed` (502). A position with more than seven pieces or castling rights is never sent. The answer has `source: "online"`; results from the local tables have `source: "tables"`.

## Drills from your games

A game lesson still needs a supported diagnosis. When the source position and every legal move have exact results, the best result available to the mover replaces the engine tolerance for the lesson. The order is win, win with a claimable draw, draw, loss with a claimable draw, then loss. Moves with the same result are equally good, regardless of the distance to the next capture or pawn move. If any result is unknown, Spot64 keeps the existing engine rules for the whole position.

Lesson creation skips a move that keeps the best result and accepts every move that keeps it in a lesson made for a mistake. A worse result counts as a mistake even if the engine would accept the move. An existing lesson is withdrawn if any of its saved answers gets a worse result. A move that keeps the result is accepted even if it was not among the saved answers, and the feedback says the endgame tables checked it. Spot64 adds a newly proved answer to the lesson so an archive can still verify the practice credit without the tables. A lesson with an answer the tables proved is not checked against the engine while those tables are missing; it is not offered until they are installed again, and is then checked against them as before. The engine still supplies evidence and lines for explanations; saved review scores, puzzles and course checkpoints do not change.
