# LessonSpec 1.0

Specification version 1.0.0. It changes only as [Changing a specification](../../CONTRIBUTING.md#changing-a-specification) says. This document is normative. The key words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are used as described in RFC 2119.

A LessonSpec lesson is a JSON document that describes one chess exercise or explanation: a position, what the learner is asked to do, which moves are correct, hints, an explanation and drawings on the board. This document says what a valid lesson is and what a renderer (a board, an app, a text-only client) must do with one. A renderer can be built from this document, the [JSON schema](../../schemas/lesson-spec.schema.json) and the [example files](src/chess_lesson_spec/fixtures/) alone.

## 1. Terms

- **Lesson**: a JSON object following section 2.
- **Renderer**: software that shows a lesson and takes the learner's moves.
- **Reader**: anything that parses lessons, including renderers.
- **Producer**: software that writes lessons. Spot64 is one.
- **Command**: an entry in a `visualizations` list that asks the renderer to show something on the board (section 5).
- **Profile**: a named level of conformance (section 8).
- **Ply**: one move by one side.
- **Square**: a lowercase square name, `a1` to `h8`.
- **UCI move**: a move written as origin square, target square and an optional lowercase promotion piece, for example `e2e4` or `a7a8n`. Castling is written as the king's move, `e1g1`.
- **SAN**: standard algebraic notation, for example `Nf3` or `O-O`.

Out of scope: courses of several lessons, lesson editing, the exact look of a board, and the community lesson pack format. `DomainEventEnvelope` in the Python package is an internal event envelope and not part of this specification.

## 2. The lesson document

Every object in a lesson refuses unknown fields. Optional fields may be omitted. An optional string, number or object may also be `null`; lists default to empty and are never `null`, and a claim's `certainty` is omitted rather than `null`.

### 2.1 Top level

| Field | Required | Type | Meaning |
|---|---|---|---|
| `schema_version` | yes | string | The lesson's version, `MAJOR.MINOR.PATCH` (section 7). |
| `lesson_id` | yes | string | The producer's identifier for the lesson. |
| `source` | yes | object | The position (2.2). |
| `diagnosis` | for `player_game` | object | Why the lesson exists (2.3). Renderers need not show it. |
| `objective` | yes | object | What the learner is asked to do (2.4). |
| `interaction` | yes | object | How the learner answers (2.5). |
| `hints` | no | list | Hints in increasing level (2.6). |
| `explanation` | no | object | The explanation shown after the exercise (2.7). |
| `verification` | yes | object | What was checked, and by whom (2.8). |
| `mastery` | no | object | Producer bookkeeping: `skill_key` (string) and `delta` (number). Renderers ignore it. |

### 2.2 `source`

- `kind`: `player_game` (from the learner's own game), `custom` (written by an author) or `external` (imported from another collection).
- `fen`: the position, in FEN. It MUST be a legal chess position.

### 2.3 `diagnosis`

`primary` (string), `confidence` (number), optional `secondary` (list of strings) and `evidence_refs` (list of strings). A `player_game` lesson MUST have a diagnosis.

### 2.4 `objective`

`type` (string) and `instruction` (string). `instruction` is shown to the learner. `type` is a free label; known values include `play_move`, `find_best_move`, `exact_replay`, `puzzle` and `view`. Renderers MAY use it to choose wording and MUST NOT use it to decide answers.

### 2.5 `interaction`

| Field | Type | Meaning |
|---|---|---|
| `input` | `move` or `none` | Whether the learner answers with moves. Earlier lessons may hold another string (section 7.1). |
| `maximum_attempts` | integer ≥ 0 | The number of wrong moves after which the lesson ends as failed. `0` for `none`, at least `1` for `move`. |
| `accepted_moves` | list | Correct first moves: `san` (canonical SAN), optional `lan` (the same move in UCI) and optional `reason` (prose). |
| `solution` | list of UCI moves | A line from `source.fen`: learner moves at plies 0, 2, 4, ... and automatic replies at plies 1, 3, 5, .... It has an odd number of plies, so it ends on a learner move. |

A `none` lesson has no `accepted_moves` and no `solution`. A `move` lesson MUST have at least one of them; in a 1.0 lesson it MUST have exactly one.

### 2.6 `hints`

Each hint has `level` (integer ≥ 1), `kind` (a free label such as `nudge`, `idea` or `moves`), `text` (prose), optional `squares` (list of squares, informative) and optional `visualizations` (commands). Levels MUST be unique and in ascending order.

### 2.7 `explanation`

| Field | Type | Meaning |
|---|---|---|
| `text` | string | The explanation shown to the learner. It may have been written by a language model from the claims below. |
| `deterministic_text` | string | The explanation built by fixed rules from the checked facts: the same lesson always gets the same text. Equal to `text` when no model wrote it. Required in a 1.0 `move` lesson that has an explanation. |
| `claims` | list | Structured statements behind the text (section 6). |
| `visualizations` | list | Commands shown with the explanation. |

Each claim has `text` (non-empty), `evidence_ref` (non-empty; the producer's reference to its evidence), optional `line` (UCI moves, legal from `source.fen`), optional `certainty` (`observed`, the default, `likely` or `certain`) and `disclosure_level` (integer ≥ 1).

### 2.8 `verification`

| Field | Meaning |
|---|---|
| `status` | `verified`, `unverified` or `source_verified` (section 6). |
| `engine` | The engine that checked the lesson. Required unless `status` is `source_verified`, where it MUST be absent. |
| `engine_binary_digest`, `nodes`, `multipv` | Optional engine details; absent for `source_verified`. |
| `verified_at` | Optional date and time of the check. |

A `source_verified` lesson MUST come from an `external` source, MUST have a `solution`, and MUST NOT have `accepted_moves` or `mastery`.

## 3. Validity

A lesson is valid when its version is supported (section 7), it follows the structure of section 2, and it follows the rules below. The JSON schema expresses the structure of section 2 except the rules listed here, which a reader checks itself:

1. `source.fen` is a legal position: both kings present, the side not to move not in check, consistent castling and en passant fields.
2. Every `accepted_moves[].san` is a legal move from `source.fen`, written exactly as canonical SAN (`Nf3`, not `Ngf3` or `N1f3` when no disambiguation is needed; check and mate suffixes included). A present `lan` is the same move in UCI.
3. `solution` is legal ply by ply from `source.fen` and has an odd number of plies.
4. `highlight_piece`, `draw_attack_map` and `draw_defence_map` name a square that holds a piece.
5. `draw_arrow` joins two different squares. `highlight_region` and `temporarily_hide_pieces` name at least one square. `animate_line` has at least one move.
6. `animate_line.moves` and every claim's `line` are legal in sequence from `source.fen`. Claim lines are UCI moves. `animate_line` moves are UCI moves in 1.0 lessons (section 7.1 for earlier lessons).
7. `compare_positions.fen_a` and `fen_b` are legal positions.
8. The section 2 rules about combinations: a `none` lesson has `maximum_attempts` 0 and no answer, a `move` lesson at least one attempt and an answer (`no_answer` otherwise), a 1.0 `move` lesson exactly one kind of answer, a solution an odd number of plies, hint levels unique and ascending, and a 1.0 `move` lesson with an explanation a `deterministic_text`.

A reader MUST refuse an invalid lesson as a whole, with a reason code from section 9, and MUST NOT show part of it.

## 4. Answer handling

1. On opening a `move` lesson the renderer shows `source.fen` with the side to move at the bottom, `objective.instruction`, and the trust label from `verification.status` (section 6). A `none` lesson opens already complete.
2. The learner submits one move at a time. A renderer MAY accept SAN or other input but MUST resolve it to a move before judging it.
3. An illegal move is refused. It does not count as an attempt and does not change the position.
4. If `solution` is not empty, it decides answers. At each learner ply, a move is correct only if it is exactly that UCI move, promotion piece included. The renderer then plays the next ply itself (the automatic reply). The lesson is complete when its last ply is played.
5. Otherwise `accepted_moves` decides. A move is correct when it is the same move as one of the accepted SAN moves. Compare moves, not strings (canonical SAN makes both agree). One correct move completes the lesson; any reply after that is outside the lesson.
6. A wrong legal move counts one attempt and does not change the position. When the count of wrong moves reaches `maximum_attempts`, the lesson ends as failed.
7. After the lesson is complete or failed, further moves are refused. The renderer MAY then reveal the answer.
8. The explanation is shown once the lesson is complete or failed, never before.
9. Only the fact fields of section 6 decide whether a move is correct. Prose never does.

## 5. Presentation commands

Every command has `command` (its name) and `description` (non-empty prose). A renderer MUST expose every command's description as text, visible or as an accessible label, whether or not it draws the command. A renderer that does not draw a command shows its description instead.

A command applies while its hint, or the explanation, is shown. Showing a hint replaces the commands of any hint shown before it. Commands are drawn on the lesson's `source.fen`, not on the position reached during the exercise, unless the command names its own position.

| Command | Fields | What the renderer shows | Drawn from profile |
|---|---|---|---|
| `highlight_square` | `square` | That square marked. | board |
| `highlight_region` | `squares` | Each of those squares marked. | board |
| `highlight_piece` | `square` | The piece on that square marked. | board |
| `draw_arrow` | `origin`, `target` | An arrow from origin to target. | board |
| `animate_line` | `moves` | A way to step through the line from the position, seeing each position, and to return to the start. | board |
| `dim_irrelevant_pieces` | none | Every piece dimmed except those on squares named (by `square`, `squares`, `origin` or `target`) in the other commands of the same list. | full |
| `draw_attack_map` | `square` | Every square the piece on `square` attacks, whether empty or occupied. | full |
| `draw_defence_map` | `square` | Every piece of the same colour that defends the piece on `square`. | full |
| `show_ghost_piece` | `square`, `piece` | A see-through piece on that square. `piece` is a FEN letter; upper case is White. | full |
| `flip_board` | none | The board seen from the other side. | full |
| `hide_coordinates` | none | The board without rank and file labels. | full |
| `temporarily_hide_pieces` | `squares` | Those squares shown empty. | full |
| `compare_positions` | `fen_a`, `fen_b` | Both positions, side by side. | full |

Unknown commands: a command name not in this table, in a lesson whose version the reader supports, makes the lesson invalid (`unknown_command`). A reader MUST NOT skip it silently. A later 1.x version may add commands to the full profile only (section 7).

## 6. Chess facts and prose

Fields are of two kinds.

- **Chess facts** are checked by a validator or an engine, and only they decide answers: `source.fen`, `accepted_moves[].san` and `lan`, `solution`, `verification`, and each claim's `line`, `evidence_ref` and `certainty`.
- **Prose** is shown and never used to judge a move or presented as checked: `objective.instruction`, `hints[].text`, `accepted_moves[].reason`, `explanation.text`, `explanation.deterministic_text` and command descriptions.

`verification.status` is a trust label the renderer MUST show:

- `verified`: the accepted moves were checked by the named engine.
- `source_verified`: only the legality of the imported line was checked; it is not an engine judgement.
- `unverified`: nothing was checked. The renderer MUST say so and MUST NOT present the answers as verified.

`explanation.deterministic_text` keeps the explanation built by fixed rules when `text` was written by a language model, so the rule-built explanation is never lost. Renderers show `text` and MAY offer `deterministic_text` when the two differ.

## 7. Versions and compatibility

`schema_version` is `MAJOR.MINOR.PATCH`. PATCH marks corrections to this text only and is ignored for compatibility. 1.0.0 is the first stable version.

A 1.0 reader:

- MUST accept lessons of version 0.1, 0.2 and 1.0;
- MUST refuse lessons of an unknown major version or a newer minor version with `unsupported_version`, without showing any part of them.

Compatible in a later 1.x version: new optional fields, new full-profile commands, new reason codes, new informative values for `objective.type` and `hints[].kind`. Each needs a minor version, so a 1.0 reader refuses lessons that might use them.

Needs 2.0: removing or renaming a field, changing the meaning of a field or command, making an optional field required, changing answer handling, adding a board-profile command.

Producers SHOULD label each lesson with the lowest version that has every feature it uses, so that older renderers can still show it.

### 7.1 Earlier lessons

Every 1.x reader accepts 0.1 and 0.2 lessons and handles them by the 1.0 rules, with these differences:

| Rule | 0.1 and 0.2 | 1.0 |
|---|---|---|
| `interaction.input` | any string; every value but `none` means `move` | `move` or `none` |
| `animate_line.moves` | UCI or SAN; read UCI first, then SAN | UCI |
| `accepted_moves` and `solution` in a `move` lesson | at least one; `solution` decides when both are present | exactly one |
| `explanation.deterministic_text` | absent | required in a `move` lesson with an explanation |

0.1 lessons have no `solution`; 0.2 added `solution` and the `source_verified` status. Stored lessons need no migration: they stay at their version and keep being read under this section.

## 8. Conformance

### 8.1 Profiles

| Profile | Who must meet it | What it requires |
|---|---|---|
| `core` | every renderer | Sections 3, 4, 6 and 7: version checks, refusals with the right reason code, answer handling, hints, the explanation, the trust label, and every command's description as text. Drawing is not required. |
| `board` | every renderer that draws a board | `core`, plus drawing the five board commands of section 5. |
| `full` | optional | `board`, plus drawing all thirteen commands. |

A renderer that draws a command outside its profile MUST draw it correctly. A claim of conformance names its profile, for example "LessonSpec 1.0, board profile".

### 8.2 Conformance cases

The cases are JSON, so a renderer in any language can run them with its own harness:

- Every valid example lesson (`fixtures/*.json`) MUST open.
- Every invalid example lesson MUST be refused with the reason code listed in `fixtures/invalid/manifest.json`, which also says why.
- Every scripted case in `fixtures/cases/*.json` whose `profiles` include the claimed profile (all three when `profiles` is absent) MUST pass.

A scripted case has an `id`, a `lesson` (the file name of a valid example, or an inline lesson) and `steps`. The first step opens the lesson. Each step has an `action` and an `expect` object; every key in `expect` MUST match the renderer's observation after the action:

| Key | Matches when |
|---|---|
| `status`, `reason`, `orientation`, `coordinates`, `trust`, `verdict`, `reply`, `state`, `attempts_left` | the observed value is equal. |
| `position` | the piece placement and side to move (the first two FEN fields) are equal. |
| `texts_include` | each listed string is one of the observed texts. |
| `texts_exclude` | none of the listed strings is one of the observed texts. |
| `marks` | the observed marks are the same, in any order. |
| `any_of` | at least one of the listed expectation objects matches. |

### 8.3 Actions and observations

Actions: `{"do": "open"}`; `{"do": "show_hint", "level": n}`; `{"do": "show_explanation"}`; `{"do": "move", "uci": "e2e4"}`; `{"do": "step_line", "command": i, "ply": k}`, which shows the position after the first `k` moves of the `i`-th shown command, an `animate_line`; `{"do": "reset_line"}`.

An observation reports what the renderer is showing at that moment:

| Field | Value |
|---|---|
| `status` | `open`, or `rejected` with `reason` set to a code from section 9. |
| `position` | The FEN of the board shown. |
| `orientation` | `white` or `black`: the side at the bottom. |
| `coordinates` | Whether rank and file labels are shown. |
| `trust` | The trust label: the value of `verification.status`. |
| `texts` | The texts shown or exposed: the instruction after opening; a hint's text and its command descriptions after `show_hint`; the explanation and its command descriptions after `show_explanation`. |
| `marks` | The drawings shown, as marks (below). |
| `verdict` | After an action: `correct` (a learner ply of a solution, before its reply), `complete`, `incorrect`, `failed` (the wrong move that used the last attempt), `illegal` or `refused`. |
| `reply` | The automatic reply played after a correct move, in UCI, or `null`. |
| `state` | `active`, `complete` or `failed`. |
| `attempts_left` | `maximum_attempts` minus the wrong moves so far. |

Marks: `{"mark": "square", "square"}` for `highlight_square` and each square of `highlight_region`; `{"mark": "piece", "square"}`; `{"mark": "arrow", "from", "to"}`; `{"mark": "dim", "square"}` for each dimmed piece; `{"mark": "attack", "square"}` for each attacked square; `{"mark": "defender", "square"}` for each defending piece; `{"mark": "ghost", "square", "piece"}`; `{"mark": "hidden", "square"}`; `{"mark": "compare", "fens": [fen_a, fen_b]}`. `flip_board` shows as `orientation`, `hide_coordinates` as `coordinates`, and `animate_line` through `step_line`.

An observation MUST come from the renderer's own display state, not from the command it was given. The runner cannot see the screen, so this is the renderer author's obligation; the cases check facts the renderer has to work out (attacked squares, defenders, dimmed pieces, positions along a line, the position after an automatic reply, attempts left).

### 8.4 The Python runner

`spot64-conformance run --renderer DIR --profile core|board|full` runs every case for that profile against `DIR/renderer.py`, which defines:

```python
def open_lesson(lesson: dict) -> dict: ...  # opens a lesson, returns an observation
def act(action: dict) -> dict: ...          # performs one action, returns an observation
```

It prints each failing case with the first difference and exits with 1 if any case fails. `spot64-conformance check LESSON.json ...` runs the reference validator and prints each problem with its reason code. A reference renderer that passes every profile is in [`examples/reference-renderer`](examples/reference-renderer/renderer.py); it imports nothing from this package.

## 9. Reason codes

| Code | The lesson is refused because |
|---|---|
| `unsupported_version` | its version is from an unknown major or a newer minor version. |
| `malformed` | its structure is wrong: a missing or unknown field, a wrong type or value, or a broken rule of section 2 or 3 not listed below. |
| `unknown_command` | it uses a command not in section 5. |
| `invalid_square` | a command names something that is not a square, or a square without the piece the command needs. |
| `illegal_position` | `source.fen` or a `compare_positions` FEN is not a legal position. |
| `illegal_move` | an accepted move, solution, line or claim line is not legal, or an accepted move is not canonical SAN or disagrees with its `lan`. |
| `no_answer` | it is a `move` lesson with neither accepted moves nor a solution. |
| `inconsistent_verification` | its `verification` contradicts itself or the lesson (section 2.8). |

## 10. Example files

All under [`src/chess_lesson_spec/fixtures/`](src/chess_lesson_spec/fixtures/).

| File | Version | Shows |
|---|---|---|
| `valid_minimal.json` | 1.0.0 | A game lesson with two accepted moves. |
| `valid_explained.json` | 1.0.0 | Hints at two levels, a model-written explanation with its deterministic text, a claim with a line. |
| `valid_unverified.json` | 1.0.0 | The `unverified` trust label. |
| `valid_view_only.json` | 1.0.0 | A lesson without moves. |
| `valid_visualizations.json` | 1.0.0 | All thirteen commands on one position. |
| `valid_full.json` | 0.2.0 | An earlier lesson with SAN in `animate_line`. |
| `valid_external.json`, `valid_external_promotion.json` | 0.2.0 | Imported lines with automatic replies and a promotion. |
| `valid_legacy_0_1_0.json` | 0.1.0 | The first lesson version. |
| `invalid/*.json` | | One reason to refuse each; see `invalid/manifest.json`. |
| `cases/*.json` | | Scripted conformance cases. |
