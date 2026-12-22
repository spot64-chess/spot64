# Community lesson packs

**Specification:** format version 3. It changes only as [Changing a specification](../CONTRIBUTING.md#changing-a-specification) says.

In **Library → Community lesson packs**, choose a local JSON file. Spot64 uploads the original bytes to your local server, checks the schema and verifies each lesson with the shipped engine. There is no remote catalogue, registry, download URL, author signature or executable content. Pack text is displayed as plain text, never HTML. Only the importing player can access or uninstall a pack.

Pending and verifying packs refresh automatically. Lessons are listed and checked in the order of the file. Title, author, licence, content version, short SHA-256 and installation date identify the imported file; hover over the short hash for its full value. Provenance is an author's declaration, not an endorsement. Rejected lessons show their first failing ply (1 = the first move of the line) and reason and cannot be opened. **Retry** is available for failed or unavailable verification, for example after restoring a usable engine. Unavailable packs hide their lessons. Verification must finish before a lesson can open.

Open a verified lesson, read its objective and play on the board or use its keyboard move form (UCI or exact English SAN). Moves and replies are checked by the server against the verified pack continuation. **Show hint** asks the server for hints without changing position. The explanation appears after completion. These are community lessons, not positions from your own games. Playing them records no attempts, review schedules, skill changes, recurrence or diagnosis evidence.

Spot64 keeps a copy of each pack file you add. **Save pack file**, under **Source and installation**, saves it back exactly as it was added, with the same SHA-256, so it can be added again anywhere with nothing lost. Packs added before Spot64 kept files still play, but Spot64 never had their file: they say so instead of offering **Save pack file**. Uninstall such a pack and add its file again to be able to save it.

**Uninstall** requires confirmation and removes the pack, its lessons and its kept file. Deleting the player's data also removes their packs. Player archive exports **exclude community packs**: save each pack file (or keep the original JSON) and add it again after restoring an archive; all lessons are verified again. To replace any installed pack version with the same id, uninstall first.

Each player can have at most **20 installed packs**. Uninstall a pack before installing
another at that limit. A 21st installation is rejected without changing installed packs.

## JSON format

A pack file is one JSON object whose `format_version` says how to read the rest: `1` is a list of one-line lessons, `2` is a course of chapters, prose pages and lessons whose accepted answers branch, and `3` is a format 2 course whose chapters may be units with a checkpoint test. Spot64 reads `format_version` first and refuses a file with any other value, saying which version it uses. Every version Spot64 has read stays readable. The [JSON Schema](../schemas/lesson-pack.schema.json) describes all three; the rules on this page that span several fields, such as unique IDs, legal positions, known concept IDs and units, are checked by Spot64 itself.

### Format 1: lessons

See [the small example file](lesson-packs-example.json). It intentionally contains one sound mate-in-one and one legal but unsound stalemate continuation, so the latter should be rejected.

The top-level object has these exact fields:

| Field | Value |
| --- | --- |
| `format` | Literal `"spot64-lesson-pack"` |
| `format_version` | Integer `1`, the schema version |
| `id` | Unique slug identifying the pack |
| `title`, `author`, `licence` | Plain-text provenance; use an explicit licence identifier |
| `version` | String identifying the author's content version, separate from `format_version` |
| `description`, `source` | Optional plain-text strings, not fetched URLs |
| `lessons` | Array of lesson objects |

Each lesson requires `id` (a unique slug), `title`, standard-chess `fen`, `solution` (an array of UCI move strings, including promotion suffix when needed), `objective`, `hints` (string array), `explanation`, and `themes` (string array). Slugs use lowercase letters/digits separated by hyphens. Unknown fields, type coercion and duplicate ids are rejected.

Limits: 512 KiB for the original file, 50 lessons, at most 5 plies per solution (an odd number, ending on the solver's move), 3 hints per lesson, and 2,000 characters per string. Control characters are forbidden; newline is allowed only in long-form text. Use ordinary strings rather than markup. Invalid FEN rejects the entire file; illegal solution lines reject the affected lesson, and so does an explanation the board contradicts (see [Checking explanations](#checking-explanations)). At every solver ply the pack move must be among the shipped verifier's sound moves, not merely legal. A file rejected during schema validation changes nothing.

Starting FENs must not already be automatically terminal (including checkmate,
stalemate, insufficient material or the automatic 75-move draw). The FEN halfmove
clock plus the number of solution plies must be **strictly below 100**. This is a
conservative limit: pawn moves and captures in the solution do not relax it.
Violating either starting-position rule rejects the entire file during schema
validation, leaving installed packs unchanged.

### Format 2: courses

See [the example course](course-pack-example.json): a prose page, a lesson with two accepted mates, a lesson whose second accepted answer stalemates on purpose and must be rejected, and a mate in two with two accepted lines in a chapter under its own licence.

```json
{
  "format": "spot64-lesson-pack", "format_version": 2,
  "id": "knight-forks", "title": "Knight forks", "author": "A. Author", "version": "1.0",
  "licence": "CC-BY-4.0", "attribution": "A. Author, 2026",
  "chapters": [{
    "id": "basics", "title": "What a fork is", "concepts": ["fork"],
    "pages": [
      {"kind": "prose", "id": "intro", "title": "Two targets at once",
       "blocks": [{"text": "A fork attacks two pieces with one."},
                  {"fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 1", "caption": "A diagram."}]},
      {"kind": "lesson", "id": "first-fork", "title": "Fork the king and rook",
       "fen": "…", "objective": "White to move: win material.", "concepts": ["fork"],
       "prerequisites": ["check"], "explanation": "…", "hints": ["…"],
       "answers": [
         {"id": "nf7", "move": "g5f7", "reply": "e8e7", "then": [{"id": "nxh8", "move": "f7h8"}]},
         {"id": "ne6", "move": "g5e6", "comment": "Also wins material."}
       ]}
    ]
  }]
}
```

The top-level object has `format`, `format_version` (the integer `2`), `id` (a slug), `title`, `author`, `licence`, `version` (the author's content version) and `chapters`, and may have `attribution`, `description` and `source`. Chapters and pages are listed in the order they are read. Each chapter has an `id`, a `title` and `pages`; each page has a `kind`, an `id` and a `title`:

- A **prose** page has `blocks`: text blocks (`text`, plain text, never HTML or markup) and diagram blocks (`fen` and an optional `caption`), shown on a read-only board. A diagram must be a legal position. Prose is the author's text and never decides an answer.
- A **lesson** page has a starting `fen`, an `objective`, an `explanation`, up to three `hints` and `answers`: the accepted moves at the first decision point.

**IDs.** Chapter IDs are unique in the pack, page IDs are unique across all chapters, and answer IDs are unique within their lesson. A page keeps its ID when it moves within or between chapters, so anything that refers to it by pack ID and page ID still finds it. Never reuse an ID for different content in a later version of a pack.

**Answers.** A decision point accepts 1 to 4 answers, each a different move. An answer has an `id`, the learner's `move` in UCI (with a promotion letter when needed) and an optional `comment` shown after it is played. A move, and an opponent's `reply`, must start and end on different squares: a file with a move such as `e1e1` is refused when it is added, naming the answer. The JSON schema checks only the shape of a move; Spot64 adds this rule when it reads the file. A pack added before this rule keeps its place in the list; checking it again rejects only the lesson with such a move, as an illegal move, and checks the rest. Write castling as the king's move (`e1g1`, `e8c8`) in an answer, as a player's move is written: an answer written king onto rook (`e1h1`) is rejected with "Write this move as e1g1". An opponent's `reply` may use either form. An answer with the opponent's `reply` must give the next decision point in `then`, and `then` must follow a `reply`, so every line ends on a learner move. A position reached by two routes is written twice. Every move to find must be confirmed by the engine before the lesson can open; the opponent's replies are checked for legality only.

**Concepts.** A chapter or page may list `concepts`, what it teaches, and `prerequisites`, what it builds on, as IDs from Spot64's [concept graph](concept-ontology.md). Each ID appears once and not in both lists. An ID the graph does not know refuses the whole file, naming the ID and the graph version: it is a typo or needs a newer Spot64. Deprecated and retired IDs are accepted and shown with their status and what replaces them; nothing switches to a replacement on its own. Prerequisites advise and never lock a page.

**Licences.** The pack's `licence` applies to everything in it, and a chapter or page may set its own `licence`, `attribution` and `source` when they differ; a page without them takes its chapter's, then the pack's. In format 2 a licence is an [SPDX licence expression](https://spdx.github.io/spdx-spec/v2.3/SPDX-license-expressions/), such as `CC-BY-4.0`, `CC0-1.0 OR MIT` or `LicenseRef-…` for other terms. Spot64 checks its syntax and shows it as the author wrote it; it does not judge licences. A position taken from a real game names the game in `source` as text: format 2 embeds no game scores or images.

**Limits.** 512 KiB for the file, 20 chapters, 200 pages, 50 blocks per prose page, 4 answers per decision point, 9 plies on any line of a lesson (5 moves to find), 150 decision points to check in the pack, 3 hints per lesson and 2,000 characters per string. The starting position's halfmove clock plus the longest line must be below 100, and the start must not already be finished, as in format 1.

**Checking.** When a course is added, Spot64 walks every lesson's tree. Each accepted answer is verified only when every move to find from the lesson's start through that answer is among the engine's good moves and every reply is legal; otherwise it is rejected with the first failing move (1 is the lesson's first move) and the reason, and so are the answers that follow it. A lesson can be opened only when every one of its answers is verified: one rejected answer makes the whole lesson **Not usable**, naming that answer. So does an explanation the board contradicts, before any answer is checked (see [Checking explanations](#checking-explanations)). A position reached in several lessons is searched once. An interrupted check or **Retry** clears every answer's result and checks again; nothing is trusted from a check that did not finish.

**In the app.** A course lists its chapters and pages in file order. **Read** opens a text page with its still diagrams and **Previous** and **Next** page buttons; **Open** opens a verified lesson. A rejected lesson shows **Not usable** and the reason, with the answer and the move that failed when an answer did. Each page shows **Teaches** and **Builds on** with the concepts' names from Spot64's concept graph (a retired or deprecated concept by its own name, with what replaces it), a button to a page of the same pack that teaches a prerequisite, and the licence, credit and source that apply, marked as the author's declaration.

**Playing.** Any accepted answer at a decision point is correct; the app then plays that answer's reply and shows its comment. A legal move that is not an accepted answer is refused, as in format 1. When a line ends, the explanation appears together with the other accepted answers at each decision point passed. Prose pages open once the pack's check has finished; they are the author's text and decide nothing.

**Refused files.** Unknown fields (including `signature`: packs are not signed), `null` in place of an omitted field, type coercion, repeated IDs, an invalid position, a licence that is not an SPDX expression, an unknown concept ID or a limit exceeded refuse the whole file and change nothing. An illegal move in an answer does not refuse the file; it rejects that lesson when the pack is checked.

### Format 3: units and checkpoints

Format 3 is format 2 with two additions: a chapter may have a `checkpoint`, which makes it a **unit**, and each page of a unit has a `role`. Everything else, including every format 2 rule and limit, is the same, and format 1 and 2 files read exactly as before. A format 3 file has at least one unit; use format 2 for a course without units.

```json
{
  "format": "spot64-lesson-pack", "format_version": 3,
  "id": "first-steps", "title": "First steps", "author": "A. Author", "version": "1.0",
  "licence": "CC0-1.0",
  "chapters": [{
    "id": "hanging-pieces", "title": "Hanging pieces", "concepts": ["hanging_piece"],
    "prerequisites": ["exchange"],
    "checkpoint": {"positions": 5, "review": 0, "pass": 4, "attempts": 3},
    "pages": [
      {"kind": "prose", "role": "introduction", "id": "hanging-pieces-intro", "title": "…",
       "blocks": [{"text": "…"}, {"fen": "…", "caption": "…"}]},
      {"kind": "lesson", "role": "example", "id": "hanging-pieces-example", "title": "…",
       "fen": "…", "objective": "…", "hints": ["…"], "explanation": "…",
       "answers": [{"id": "…", "move": "…", "reply": "…", "then": [{"id": "…", "move": "…"}]}]},
      {"kind": "lesson", "role": "checkpoint", "id": "hanging-pieces-c01", "title": "…",
       "fen": "…", "concepts": ["hanging_piece"], "objective": "White to move.",
       "explanation": "…", "answers": [{"id": "take", "move": "d1d7"}]}
    ]
  }]
}
```

**Units.** A unit is a chapter with a `checkpoint`. Its ID is the chapter ID and, like every ID, is kept in later versions of the pack; a unit whose subject changes gets a new ID. A unit names the `concepts` it teaches. Every page of a unit has a `role`:

- `introduction`: a prose page that introduces the unit. A unit has at least one.
- `example`: a lesson that walks through the idea, with hints and comments as in format 2. A unit has at least one.
- `checkpoint`: a lesson used only as a checkpoint position.

A page in a chapter without a `checkpoint` has no `role`. A unit with no introduction, no example or a page without a role refuses the file, naming the unit.

**Checkpoint numbers.** `checkpoint` holds four integers: `positions`, the positions in one attempt (3 to 10); `review`, how many of them review earlier units (fewer than `positions`, and 0 in the first unit); `pass`, the right answers needed to pass (more than half of `positions`, at most all of them); and `attempts`, how many attempts the unit's positions must supply (1 to 10), each with positions the player has not been shown. The numbers belong to the file, so a file accepted once stays valid when Spot64 changes later.

**Checkpoint positions.** A checkpoint position is one move to find: its answers have no `reply`, and it has no `hints`. It names the `concepts` it tests, each taught by its unit or by an earlier unit; a concept of a later unit refuses the file. A position testing at least one of its unit's concepts is the unit's own; one testing only earlier units' concepts is a review position. A unit needs at least `attempts × (positions − review)` of its own and `attempts × review` review positions. Its `explanation` is the author's text, shown after the position is answered; the moves and pieces it names are checked against the board (see [Checking explanations](#checking-explanations)).

**Unseen by construction.** No two checkpoint positions are the same position, and no checkpoint position may appear anywhere else in the pack: not as another lesson's start, not along any line of a lesson, and not as a diagram. Positions are compared on the board, side to move, castling and en passant rights; move counters are ignored. A file that breaks this is refused, naming both pages.

There is no difficulty field: Spot64 does not estimate difficulty, so the author orders each unit's positions so that consecutive attempts are comparable.

**Checking checkpoint positions.** A checkpoint position is checked like any format 2 lesson, plus one rule: its answers must include **every** move the engine rates as good, so a test never marks a good move wrong. A position whose answers leave out a good move is rejected with "The engine also rates … as good; a checkpoint must accept every good move". When every line the engine searches is still within the tolerance, the full set of good moves cannot be known, and the position is rejected with "Too many good moves for a test"; a line the engine did not score is rejected with its own reason. Every forced mate counts as equally good, however long, and so does any move that keeps a large advantage. In a back-rank mate in one where the other moves still win (`6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1`), the king step `Kf1` counts as good beside `Ra8#`, so the answers must accept it. In a rook ending that is already won, every sensible move keeps the win, and the position has more good moves than the search can list. A position with several mates and nothing else good passes once its answers list every mate. Choose positions with one clearly best move, such as a mate where every other move loses ground, or list every good one. Introductions and examples are checked as in format 2.

This rule is kept on purpose ([#476](https://github.com/spot64-chess/spot64/issues/476)). Counting only the shortest mate as good would mark a slower forced mate wrong in a test, and counting only mates would mark a move that still wins wrong. The shipped foundations path chooses its mating positions within this rule.

**Built-in packs.** Spot64's own [foundations path](foundations-path.md) is a format 3 pack that Spot64 installs itself. It is not listed under Community lesson packs and does not count toward the 20-pack limit, and a file with its ID, `spot64-foundations`, cannot be added as a community pack.

**In the app.** A unit's introduction and examples are listed and open like any course page. Checkpoint positions are checked with the rest of the pack but never listed, never opened as lessons and never offered as a page that teaches a prerequisite, so a player has not seen one before a checkpoint shows it. Under each unit, the pack shows how many of its checkpoint positions the engine confirmed and, for each one it rejected, its number in the unit and the reason, but never its board. While any of a unit's positions is still being checked, the line says they are not checked yet instead of giving a count.

### Checking explanations

Before the engine looks at a lesson of any format, or at a checkpoint position, its `explanation` is checked against the board, sentence by sentence:

- Every move written in notation, such as `Rxc7`, `Bf3+` or `Re1#`, must be legal in a position the sentence can mean. A `+` or `#` must be the move's own: a mate is written with `#`, not `+`. A move written without a mark says nothing about check.
- Every piece on a square, such as "the knight on e2", "White's rook on d3" or "the a3-pawn", must stand there, in the colour named if there is one, in a position the sentence can mean.

A sentence can mean any position the lesson shows: its start, and each position along its line, or along any of its accepted lines with their replies. For a checkpoint position those are the position itself and the one after any accepted answer. It can also mean any of them with the turn passed (for a threat, as in "Black threatens Qc1#"), and the positions its own moves reach in order. Numbered moves ("1... Qxg1+ 2. Kb2 Qf2+") stay in one sentence. A move may follow the one named before it directly, or after one reply the sentence gives in words ("Qf2+ drives the king back to a1 and Re1# ends the game"). Each sentence starts again from the positions the lesson shows. The check does not know which of them a sentence means, so a statement that is true elsewhere on the line passes.

A lesson or position whose explanation fails is rejected with a reason that names the move or the piece, for example "The explanation names Re1#, but that move is not legal, or does not give that check or mate, in any position it describes". It is rejected without an engine search, so its answers are checked once the text is fixed. A piece on a square is read as a statement even in a hypothetical: "a knight on f6 would cover e8" is rejected when no knight stands on f6, so write "a knight on f6" only for a piece that is there, and "a knight reaching f6" for one that is not. A move in notation is checked in the same way even when the sentence rules it out: "O-O is not possible yet" is rejected when castling is illegal, so write such a move in words ("castling short is not possible yet").

Everything else in an explanation stays the author's wording and is not checked: ideas and plans, words such as "defends", "pins" or "wins the exchange", and moves written in words or as a bare pawn move without a mark ("after d5"). Text on prose pages, diagram captions and an answer's `comment` are not checked either. The check applies whenever a pack is checked; a pack already confirmed keeps its state.
