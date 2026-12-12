# Grounded wording: measured false acceptances and false rejections

For lessons, Ollama now chooses complete sentences that Spot64 checks against the cited evidence or the board. A reply containing prose, or any invalid sentence choice, falls back to the built-in explanation. This closes the local lesson path to the extra predicates reported in [#352](https://github.com/spot64-chess/spot64/issues/352); it does not change the hosted prose validator or its other callers.

If a sentence's built-in wording changes, an older lesson keeps its saved wording, but **Show evidence** can report evidence as unavailable when more than one search line begins with the saved moves and the reader can no longer identify the original line.

The measurements below are for that original prose path ([#311](https://github.com/spot64-chess/spot64/issues/311)), not a test of a model's sentence choices. In the [#321 offline replay](https://github.com/spot64-chess/spot64/issues/321#issuecomment-7652554820), the 12-sentence menu covered every fact in 862 of 1,392 previously accepted explanations (61.9%) without factor pairs, and 1,119 (80.4%) with up to two pairs. A pair gives the absolute contribution on each branch instead of stating a difference, so each sentence has its own replay. Raising the cap to 14 or 16 covered 1,153 (82.8%) and 1,166 (83.8%), below the 90.8% reference that allowed every qualifying factor comparison. The cap stays at 12. See the [narrator pipeline](../narrator-pipeline.md) for the current contract.

## Independently labelled cases

`tests/fixtures/grounded_wording/labelled.jsonl` holds 156 cases: 78 labelled accept and 78 labelled reject, on 16 positions (80 with White to move, 76 with Black). Each case has a position, its engine evidence (played move, best line, reply line, both scores), a model-style sentence with slots, a label and the reason for it.

A separate labelling pass wrote and labelled the cases. It saw only the positions, the evidence and the sentences, never the validator or its tests. python-chess checked every label that a board can settle: move legality and roles, movers, pieces on squares at each moment, captures and their victims (including en passant), checks and mates, castling, promotions, material balances and score arithmetic. Eleven rejections are judgements the board cannot settle mechanically (claims about every reply, fortresses, guaranteed outcomes and lasting positional effects). The labels describe the given evidence only; they do not assert that the engine lines are best. The file's SHA-256 is `a5c8f387a8fc854556a5f9415191e652aab46f178c45ee1aee139282cf997fff`. A human spot check of a sample is part of #311's acceptance.

`tests/unit/test_grounded_wording_labels.py` builds each case through the production path: the evidence composer, the seeded detectors and `grounding_context_for`. It first replays the labeller's moves with python-chess and checks that every slot in the sentence renders to the move, square or score the label describes. Then it validates the sentence. The test fails on any false acceptance. False rejections and cases it cannot build are pinned by case ID, so any change in either set fails the test until the baseline is updated on purpose. `uv run pytest -q -s tests/unit/test_grounded_wording_labels.py` prints the per-case report.

### Results

| | Labelled accept | Labelled reject |
|---|---|---|
| Validator accepts | 2 | **0** (false acceptances) |
| Validator rejects | **72** (false rejections) | 73 |
| Cannot be built | 4 | 5 |
| Total | 78 | 78 |

- **False-acceptance rate: 0 of 73 buildable reject-labelled cases** (0 of 78 labelled).
- **False-rejection rate: 72 of 74 buildable accept-labelled cases** (97%; 72 of 78 labelled, 92%).

The piece-sentence check (#321) leaves both rates and both pinned case-ID sets unchanged: 0 false acceptances, 72 false rejections and 9 unbuildable cases before and after.

The first measurement found three false acceptances. #311 fixed all three before this page was written:

| Case | Sentence | Fix |
|---|---|---|
| `scholar-10` | Your opponent's own evaluation after {played} is {eval_after}. | Scores are always the learner's view. A score called the opponent's own evaluation is rejected. |
| `kings_indian-10` | The move {played} guarantees a threefold repetition. | Draws, repetition, perpetual check, fortresses, guarantees and claims about every reply are chess statements no rule can check. They now fall back to the template. |
| `minor_piece-10` | With {best}, you set up an unbeatable fortress against every response. | As above. |

### What the false rejections are

70 of the 72 false rejections are `chess_token_outside_slot`. The labeller wrote squares and moves in plain text, for example "You take the black knight on d4". On the measured prose path, the model must name every square, move and number through a slot, and the narrator prompt says so. These sentences are true but break that rule, so they fall back to the template by design. The rule predates #311.

The labelled set holds only four buildable accept-labelled sentences that keep the slot rule. Two are accepted and two rejected:

- `slav-04`, "you were already behind before {played}" (`unsupported_claim`). The score before the move is −0.15 pawns. The claim rule counts a side as behind only at 0.50 pawns or more, so the labeller and the rule disagree on a near-level position.
- `en_passant-03`, "each side still has one pawn" (`unrecognised_claim`). No rule reads a count of pieces per side.

Four sentences are too few to give a meaningful in-rule false-rejection rate. The recorded output below is the better measure of what players lose.

### Cases that cannot be built

- `najdorf-03` needs an `{eval_diff}` of zero. Production writes no difference slot when the two scores are equal.
- Eight Scandinavian and minor-piece cases (`scandinavian-01`, `-02`, `-06`, `-08`, `-10`, `minor_piece-01`, `-06`, `-07`) name a loose piece in the root position. Production proves a hanging piece only from an opponent capture after the played move that wins material on the line. No such capture exists in these lines, so the `{piece:1}` and `{square:1}` slots do not exist. Building them by hand would test something production never shows.

## Recorded model output

`python -m benchmarks.narrator.replay_grounding` validates again every claim stored by the five recorded benchmark runs (2,710 explanations, 7,506 claims, of which the runs accepted 5,966 at recording time). An explanation is shown only when all of its claims pass. Otherwise the player sees the template.

| Code | Claims accepted | Explanations fully accepted | Template fallback |
|---|---|---|---|
| main before #311 (`3f0c0d8`) | 6,007 | 1,862 | 31.3% |
| Claims checked at their own move (#312, `90ccc78`) | 5,992 | 1,851 | 31.7% |
| Unrecognised chess sentences rejected, and the later checks of #311 (`b1b86c1`) | 5,227 | 1,476 | 45.5% |
| Clauses about pieces must have a recognised predicate (#321, `55604b5`) | 5,101 | 1,420 | 47.6% |
| Each piece reference must be read by the predicate itself (#321, `4772659`) | 5,029 | 1,392 | 48.6% |

Checking each claim at its own move costs 11 explanations. Rejecting chess sentences no rule can read costs another 375. The piece-clause check costs 56 more: an unchecked claim about a piece is not shown, even when it is phrased as advice ("Keep an eye on the queen"). Checking individual references instead of whole clauses costs another 28 explanations. We replayed the recorded generations through the lesson's `resolve_explanation` with a stub local provider: none of the 28 added fallbacks had an unread predicate about a piece. The unread clauses were:

| Unread wording (repeated wording grouped) | What the pronoun means | Archive rows (`time:line` in `runs_20261127_time.jsonl`) |
|---|---|---|
| "it led to", "it resulted in" or "making it a mistake", about `{mate_in}` | Move; `223247:251` also says "They could also {check:L3:1}" about the opponent; `223247:282` also says "after it, the result became {eval_after}" about the move | `213350:806,807,870,871`; `220133:120,152`; `221105:341`; `222432:219`; `223247:218,223,251,279,282,317` |
| "it gave/gives a check" or "it provides a threat", written with the corresponding fact slots | Best move | `213350:467,1055`; `220133:194,323`; `221105:596,603` |
| "it scores {eval_diff} more", "It led to an {eval_after} position", or "it slipped to {eval_after}" | Best move, played move, or score, respectively | `213350:1028`; `220133:130`; `223247:156` |
| "it would have resulted in a {capture:best}" | Best move; the capture itself is in the checked slot | `221105:334` |
| "it led to a {material_gain}" and "It also caused {factor:king_attack:played}" | Played move | `220133:179` |
| "It seems …", "makes it hard …", or "made it harder …" | No piece referent | `213350:558,622`; `223247:379` |

Recognising ordinary tone restores two claims compared with rejecting every unread pronoun, but does not restore any complete explanation. The eight earlier move or score pronoun fallbacks remain.

Relative to the decisions stored at recording time, main before #311 rejects 5 claims the runs had accepted and accepts 46 they had rejected. After #311 it rejects 771 and accepts 32. The piece-clause check rejected 897; the piece-reference check rejects 969 and still accepts the same 32. `tests/fixtures/narrator_replay_rejections.json` pins all 969: the unchanged 69 from a separate labelling pass that saw only the position, the slot values and the sentence one by one, and the 900 unlabelled `unrecognised_claim` rejections by count and digest. The 72 added rejections have no independent truth labels.

| Reason | Labelled false | Labelled true (false rejection) | Unverifiable | No truth label |
|---|---|---|---|---|
| `unsupported_claim` (checked and not supported) | 33 | 6 | 8 | |
| `unrecognised_claim` (no rule can check it) | 4 | 13 | 2 | 900 |
| `chess_token_outside_slot`, `negated_claim` | 2 | | 1 | |

Of the 47 rejections the validator checked and found unsupported, the labels call 6 true. The 900 unlabelled rejections are rejected because no rule can check them, not because they were judged false. The 32 newly accepted claims all write the unit after a score slot ("{eval_diff} pawns"), which is now allowed.

## Lesson frames (unreleased groundwork)

The catalogue for [#321](https://github.com/spot64-chess/spot64/issues/321) builds complete sentences for the six trusted lesson diagnoses. A choice can contain only IDs from that lesson's menu and an optional advice opener. Sentences render in the chosen order, with the opener first. Moves, pieces, scores and position factors come from checked evidence, not from the choice. Each sentence keeps its exact replay or root fact; comparisons also keep the other premise, including its branch and source.

This is groundwork only. The app does not use the catalogue yet, and existing saved explanations and the prose checks measured above are unchanged. The next pull request (PR 2) will decide whether a choice must include the detector lead.

## Limits

What the validator checks on the slot path:

- **Moment.** A claim is checked at the position its clause names: "after {played}", "before {best}", the end of a named line, a sequence of moves, or the move a sentence is about. Parts of one clause that name different moves are checked separately.
- **Roles and movers.** Whose move a slot is, whether it is the played or the best move, and which side a line move belongs to.
- **Scores.** Signs and perspective (always the learner's view), comparisons between moves ("{best} was stronger"), and whether a score or a factor such as king safety rose or fell for the move the sentence names. "{played} instead of {best}" names the choice and ranks nothing.
- **Closed claim world.** A sentence with a chess word that no rule reads ("this is a forcing idea", "you trapped the queen", "guarantees a draw") falls back to the template. On either validation path, a named piece or a pronoun for one must be read by a checked statement. Some unchecked descriptions still pass, for example a synonym ("the horse"), a possessive ("hers"), two verbs that share one piece ("lures and wins the queen", "which is worth 9 pawns and runs away"), a participle ("{capture:best}, lured out") or a clause with no subject ([#352](https://github.com/spot64-chess/spot64/issues/352)).

The grammar path checks only the code-written Analysis Board template. It applies the same checks to plain-text claims: signed scores within 25 cp, who wins which piece, which side played a move, and pieces on squares, hanging or attacked at the named moment, including promotion pieces and castling sides.

What it does not do:

- **Future positions.** A claim about a position after the evidence lines end ("your opponent will eventually win the pawn", "later you can castle") cannot be checked and is rejected. #311 left open whether to search further to support such claims.
- **Cross-sentence references.** On the slot path, even a claim that names no piece can refer to one in a previous claim. The check does not resolve what a pronoun means: an unread pronoun falls back even if it refers to a move or score. A pronoun used as the subject of a checked fact still passes, as in "it would {capture:best}". "The best reply" is not read as the best move.
- **Ordinary tone.** The introductory "it looks/sounds like …", the standalone reassurance "it happens to everyone/us all/you", and the standalone remark "they are well/better prepared [than you/we think/expect]" do not refer to pieces. They do not excuse an unread piece reference elsewhere in the text.
- **Counts and absences.** "Each side still has one pawn" and other counts of pieces have no rule. No fact records an absence ("you are not up a piece").
- **Plain notation on the slot path.** True sentences that write squares or moves outside slots are rejected (70 of the 72 labelled false rejections).
- **Engine accuracy.** Every check trusts the engine lines and scores in the evidence. A wrong engine line makes a matching sentence pass.
