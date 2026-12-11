# Grounded wording: measured false acceptances and false rejections

A model-written explanation is shown only when the validator can check every chess statement in it against the cited evidence or the board ([narrator pipeline](../narrator-pipeline.md)). Anything it can't check falls back to the code-written template. This page measures how often the validator accepts a false statement and how often it rejects a true one, on cases its authors did not label, and what the stricter checks cost on recorded model output (issue #311).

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

The first measurement found three false acceptances. #311 fixed all three before this page was written:

| Case | Sentence | Fix |
|---|---|---|
| `scholar-10` | Your opponent's own evaluation after {played} is {eval_after}. | Scores are always the learner's view. A score called the opponent's own evaluation is rejected. |
| `kings_indian-10` | The move {played} guarantees a threefold repetition. | Draws, repetition, perpetual check, fortresses, guarantees and claims about every reply are chess statements no rule can check. They now fall back to the template. |
| `minor_piece-10` | With {best}, you set up an unbeatable fortress against every response. | As above. |

### What the false rejections are

70 of the 72 false rejections are `chess_token_outside_slot`. The labeller wrote squares and moves in plain text, for example "You take the black knight on d4". On the slot path, which is the only path model-written text takes, the model must name every square, move and number through a slot, and the narrator prompt says so. These sentences are true but break that rule, so they fall back to the template by design. The rule predates #311.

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
| Unread relations involving named pieces rejected (#321, `2ac9a7c`) | 5,183 | 1,452 | 46.4% |

Checking each claim at its own move costs 11 explanations. Rejecting chess sentences no rule can read costs another 375, which is the cost #311 chose: an unchecked claim is not shown. Rejecting additional unread relations involving a named piece (#321) costs 24 more explanations and 44 claims. Examples include "The {tactic} targets {piece:1} and {piece:2} on {square:1}." and "Your move left a {piece:1} and resulted in a {material_gain}." Many additional cases use "involving"; no general rule checks that relationship. This is a measured cost of the decision to reject unchecked prose, not a truth label. The replay then rejects 815 claims the runs had accepted, and the fixture pins the 746 unlabelled unrecognised ones. The labelled cases above give the same results.

Relative to the decisions stored at recording time, main rejects 5 claims the runs had accepted and accepts 46 they had rejected. After #311 it rejects 771 and accepts 32. `tests/fixtures/narrator_replay_rejections.json` pins all 771: the 69 with a label from a separate pass that saw only the position, the slot values and the sentence one by one, and the 702 unlabelled unrecognised ones by count and digest.

| Reason | Labelled false | Labelled true (false rejection) | Unverifiable | No truth label |
|---|---|---|---|---|
| `unsupported_claim` (checked and not supported) | 33 | 6 | 8 | |
| `unrecognised_claim` (no rule can check it) | 4 | 13 | 2 | 702 |
| `chess_token_outside_slot`, `negated_claim` | 2 | | 1 | |

Of the 47 rejections the validator checked and found unsupported, the labels call 6 true. The 702 unrecognised sentences got no truth label. They are rejected because no rule can check them, not because they were judged false. The 32 newly accepted claims all write the unit after a score slot ("{eval_diff} pawns"), which is now allowed.

## Limits

What the validator checks on the slot path:

- **Moment.** A claim is checked at the position its clause names: "after {played}", "before {best}", the end of a named line, a sequence of moves, or the move a sentence is about. Parts of one clause that name different moves are checked separately.
- **Roles and movers.** Whose move a slot is, whether it is the played or the best move, and which side a line move belongs to.
- **Scores.** Signs and perspective (always the learner's view), comparisons between moves ("{best} was stronger"), and whether a score or a factor such as king safety rose or fell for the move the sentence names. "{played} instead of {best}" names the choice and ranks nothing.
- **Closed claim world.** A sentence with a chess word that no rule reads ("this is a forcing idea", "you trapped the queen", "guarantees a draw") falls back to the template. After recognised constructions are removed, the remaining words between adjacent chess mentions and the predicates following a named piece in subject position are checked, including with an intervening move. This rejects unchecked relations such as "{best} lures {piece:1} away", "Nf3 closes in on the queen", "the queen is tempted forward by Nf3" and "the queen, after Bxg5, runs away." Advice naming a piece, such as "Use the queen", or tone such as "Stay calm and don't get distracted", still passes. A slot described as a tactic target must have a target role in that evidence. The check is a bounded grammar, not a general natural-language parser: it can miss paraphrases outside its recognised patterns, and conservatively rejects some unfamiliar advice about named pieces.

The grammar path checks only the code-written Analysis Board template. It applies the same checks to plain-text claims: signed scores within 25 cp, who wins which piece, which side played a move, and pieces on squares, hanging or attacked at the named moment, including promotion pieces and castling sides.

What it does not do:

- **Future positions.** A claim about a position after the evidence lines end ("your opponent will eventually win the pawn", "later you can castle") cannot be checked and is rejected. #311 left open whether to search further to support such claims.
- **Cross-sentence references.** Each clause is read alone. "It offered better mobility" after a sentence about {best} is not linked to the best move. "The best reply" is not read as the best move.
- **Counts and absences.** "Each side still has one pawn" and other counts of pieces have no rule. No fact records an absence ("you are not up a piece").
- **Plain notation on the slot path.** True sentences that write squares or moves outside slots are rejected (70 of the 72 labelled false rejections).
- **Engine accuracy.** Every check trusts the engine lines and scores in the evidence. A wrong engine line makes a matching sentence pass.
