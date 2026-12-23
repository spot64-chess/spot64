# Grounded wording: measured false acceptances and false rejections

For lessons, every model, local Ollama, operator Ollama or a hosted model, chooses complete sentences that Spot64 checks against the cited evidence or the board. A reply containing prose, or any invalid sentence choice, falls back to the built-in explanation. The unchecked forms reported in [#352](https://github.com/spot64-chess/spot64/issues/352) can no longer reach any lesson: the reply carries IDs, not any of the model's wording. The Analysis Board template's grammar path still uses the prose validator, but code writes that text, and a hosted model on the Analysis Board picks from offered wordings.

If a sentence's built-in wording changes, an older lesson keeps its saved wording, but **Show evidence** can report evidence as unavailable when more than one search line begins with the saved moves and the reader can no longer identify the original line.

The first two sections retain the original [#311](https://github.com/spot64-chess/spot64/issues/311) prose measurements. The [lesson frame evaluation](#lesson-frame-evaluation) reports the separate ID-choice results. See the [narrator pipeline](../narrator-pipeline.md) for the current contract.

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

### What these cases don't measure

These cases are a regression test for the checker. They say nothing about whether an explanation is good. In a maintainer's review of 16 of the 156 cases, covering 12 of the 16 positions they use, the false sentences were too implausible to be a useful test, and the true ones mostly just named a move. Several scores in the made-up evidence are also far from what an engine gives: each of the 16 positions states two scores, and 10 of those 32 are more than a pawn away from Stockfish 19 at 3 million nodes, or miss a forced mate.

Whether explanations are true and help a player is judged on recorded explanations instead ([#311](https://github.com/spot64-chess/spot64/issues/311)).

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

## Lesson frame evaluation

The catalogue for [#321](https://github.com/spot64-chess/spot64/issues/321) builds complete sentences for the six trusted lesson diagnoses. A choice can contain only IDs from that lesson's menu and an optional advice opener. If an ID appears more than once, Spot64 keeps only its first occurrence. A reply must still include the detector's main sentence when one is offered, and both sentences of a selected factor pair. Neither the choice nor its order can change a sentence's proof.

### Offline replay and preservation

`uv run --frozen python -m benchmarks.narrator.replay_frames` rebuilds the menus for 82 recorded position/evidence pairs (50 Stockfish and 32 Caissa), without calling a model or engine. `tests/fixtures/narrator_frame_replay.json` pins the ordered offer IDs, roles, catalogue codes, text digests and rendered proof prefixes for each position. It also pins the required lead and factor-pair membership. The replay repeats an offered ID on all 82 menus: it must render once, with the same proof. It also runs 282 rejection probes for unknown IDs, half pairs, missing leads and legacy prose. The previous archive digests and the prose rejection pin remain unchanged.

| Evaluation | Population | Coverage |
|---|---|---|
| [#321 proposal replay](https://github.com/spot64-chess/spot64/issues/321#issuecomment-7652554820), before factor pairs | 1,392 accepted prose explanations | Estimated paraphrase-and-fact coverage: 862 (61.9%) |
| [#321 proposal replay](https://github.com/spot64-chess/spot64/issues/321#issuecomment-7652554820), with up to two pairs | Same | Estimated paraphrase-and-fact coverage: 1,119 (80.4%) with 12 offers; 1,153 (82.8%) with 14; 1,166 (83.8%) with 16; 90.8% when every qualifying pair could be offered |
| #321 frame replay pin, based on the local lesson path at `b7e2715` | Same five archives, 1,392 complete explanations accepted by the prose validator | All explicit slot facts matched available sentences in 1,214 explanations (87.2%) |

The new figure is a deterministic **slot-fact** measure, not an updated estimate of prose equivalence. It checks matching facts at the verified move, score perspective or factor moment. It counts paired factor values as carrying the old difference when the displayed values reproduce it within rounding. It makes no judgement about wording outside slots and does not count explanations with a slot-free claim as fully matched. It also does not say that a model will choose every matched sentence. The previous estimate used a separate paraphrase matcher; the figures are not a before-and-after comparison.

### Independent labels on the frame path

The original 156 case IDs, text, evidence and labels are unchanged. `tests/fixtures/grounded_wording/frame_mapping.json` records the frame intents that express the positive labels, and why the remaining labels cannot be expressed. The test runs the production offer builder, checks the matched sentences and their replay prefixes, and checks that the negative cases cannot add prose or request an ID for a move effect that did not happen.

| Original label | Frame-path mapping | Cases |
|---|---|---:|
| Accept | A frame intent with a verified prefix expresses the fact | 12 |
| Accept | Uncovered: no trusted lesson diagnosis on the recorded evidence | 60 |
| Accept | Uncovered: the wording would need a fact outside this menu, such as the position of an unmoved piece, a count or a particular reply check | 6 |
| Reject | Not offerable: no trusted lesson, or the assertion is not expressible by choosing from the menu | 73 |
| Reject | Invalid ID: the asserted capture, check or mate has no offered ID at the named move | 5 |

The corpus was labelled for prose, not sampled from the six trusted lesson types. These counts are mappings, not a false-rejection rate for local models or a new estimate of chess accuracy.

### Recorded local model choices

The [original 12-offer runs](../../benchmarks/narrator/results/frames/runs_20261212_182019.jsonl) and [summary](../../benchmarks/narrator/results/frames/summary_20261212_182019.json) record `b7e2715`. A [separate 12-offer rerun](../../benchmarks/narrator/results/frames/runs_20261212_183719.jsonl) and [summary](../../benchmarks/narrator/results/frames/summary_20261212_183719.json) record the first-occurrence rule on the uncommitted #321 branch; the run header records the exact renderer and benchmark digests. Both runs used the same model digests, prompts and settings on an Apple M1 Pro with Ollama 0.40.22. Each model answered once on the same 50 [`positions-v2.json`](../../benchmarks/narrator/positions-v2.json) positions, after one excluded warm-up, using Coach voice, with thinking off and no short coach deadline. Latency is measured for the warm provider call (median and 95th percentile). Frame counts exclude the optional opener.

| Model and cap | Valid choices | Template fallbacks | Accepted replies with repeats collapsed | Lead included / delivered | Mean raw IDs / delivered frames | Median / p95 |
|---|---:|---|---:|---:|---:|---:|
| `qwen2.5:7b-instruct`, 12, original | 49/50 (98%) | 1/50: `unsupported_claim`, duplicate IDs | 0 | 47/47 / 46/47 | 5.30 / 5.20 | 3.26 s / 3.87 s |
| `gemma4:12b-mlx`, 12, original | 39/50 (78%) | 11/50: `unsupported_claim`, duplicate IDs | 0 | 47/47 / 36/47 | 8.38 / 8.18 | 7.38 s / 8.96 s |
| `qwen2.5:7b-instruct`, 12, repeated IDs collapsed | 50/50 (100%) | 0/50 | 2 | 47/47 / 47/47 | 5.30 / 5.26 | 2.35 s / 2.95 s |
| `gemma4:12b-mlx`, 12, repeated IDs collapsed | 49/50 (98%) | 1/50: `unsupported_claim`, half factor pair | 11 | 47/47 / 46/47 | 8.48 / 8.16 | 5.31 s / 6.34 s |
| `qwen2.5:7b-instruct`, 14, original rule ([pilot summary](../../benchmarks/narrator/results/frames/summary_20261212_183009.md)) | 50/50 (100%) | 0/50 | 0 | 47/47 / 47/47 | 5.36 / 5.36 | 2.78 s / 3.42 s |

Three positions offered no detector lead, so lead coverage is unavailable on those three; they are still in the validity, fallback and latency totals. Inclusion counts IDs even in invalid replies. Delivery requires an accepted choice: it measures whether the chosen wording gives the menu's key detector fact, not whether the fallback also explains it. In the original run, Gemma repeated the lead ID in all 11 invalid replies; Qwen repeated two non-lead IDs in its one invalid reply. In the rerun, Gemma repeated IDs in 12 replies: 11 became valid choices and one still omitted half of a factor pair. Both Qwen replies with repeated IDs passed. Provider latency is measured before validation, so the lower rerun times are not a speedup from collapsing IDs.

The [14-offer pilot archive](../../benchmarks/narrator/results/frames/runs_20261212_183009.jsonl) records the same Qwen digest and positions, with the higher cap applied to requests and the original repetition rule. It picked an added sentence in 27 of 50 replies. The header marks this as a working-tree experiment. One sequential pass does not establish that the higher cap improves reliability or latency. The production cap stays at 12.

Run `uv run --frozen python -m benchmarks.narrator.summarize_frame_models benchmarks/narrator/results/frames/runs_*.jsonl` to rebuild the archived JSON and Markdown reports. The summariser uses the recorded outcomes and [pinned menu inputs](../../benchmarks/narrator/results/frames/frame_model_inputs.json), not today's validator. It leaves matching reports untouched and refuses to overwrite a different report.

To collect a new baseline with the same settings, start an idle local Ollama with both tags installed and run `uv run --frozen python -m benchmarks.narrator.run_frame_models /tmp/new-frame-runs.jsonl` from the repository root. The runner unloads models between runs. Use a new results path rather than rewriting a recorded measurement.

## Blind comparison of new lesson wording

[#631](https://github.com/spot64-chess/spot64/issues/631) adds human-written lesson texts. Before lessons use them, an independent strong player compares them with today's built-in wording. **No result yet:** the texts are not approved. The rules below were fixed before any answer. This comparison is separate from the #311 measurements above.

**The judge** plays strong chess, did not write or approve the texts, does not use Spot64 and does not look at this repository before finishing. The positions come from the same games as the [blind review of diagnoses](blind-review.md), so nobody can take part in both, and no text or position from this comparison is published while that review is open.

**The positions** come from the 200 games of the [engine gate](engine-gate.md#games), as recorded with Stockfish 18 at a million nodes, and from [12 more games](#more-games-with-knight-forks). None of these games is in the narrator benchmark or the real-game corpora used to develop the lessons. The sample has 36 texts from 36 games:

- For each of the six mistakes, each of the three new versions once and today's wording three times.
- Both groups come from positions where a lesson would use a new version, so that the wording differs and not the kind of position.
- A version is judged where a lesson would show it. If a full version always goes first, a short one is judged where it fits, and the report says so.
- A hash of each position fixes the order. Nobody picks positions, and what a text says does not affect the choice.

**The page** shows the board, the move, the text, and the engine's score and line after the move and for its own choice, from the player's side. Every position gets the same evidence. The page works offline and does not say which wording a text is, or that there are two groups of equal size.

**The questions** are the same for every text, answered yes, no or unsure, with a reason for a no or an unsure:

- Is everything it says about this position true?
- Would it help this player next time? A helpful text says what went wrong and gives the player something to use again.

**The release gate** needs both: no new text marked false or unsure on truth, and more new texts marked helpful than texts in today's wording. It is a release check on a small sample, not an estimate for all lessons. The report gives every count for both groups, and how many of all the positions a new version fits. A flagged text is corrected and approved again, then the comparison is repeated on games it has not used.

There are enough games for two rounds. Knight forks are the scarcest mistake, with 24 positions in 21 games. A third round would need more of them.

```sh
uv run python -m benchmarks.narrator.lesson_comparison prepare CATALOGUE.json FOLDER
```

writes `send/comparison.html` for the judge and `key.json`, which names the wording of each text and stays with whoever runs the comparison. `CATALOGUE.json` is a list of 18 `TeachingVersion` objects. The catalogue and the folder hold lesson texts, so they stay out of the repository: the command refuses a folder that git would track. It also refuses to run with uncommitted changes in `src` or `benchmarks`. Each round needs a new folder: the command refuses an existing one, so an earlier key can't be overwritten. `--exclude` takes the `key.json` of an earlier round and leaves out its games. The judge's browser keeps the answers and saves one file at the end.

```sh
uv run python -m benchmarks.narrator.lesson_comparison score FOLDER ANSWERS.json
```

prints the report from the key and the answers alone. It refuses a changed key, answers to another page and missing answers or reasons.

### More games with knight forks

The engine gate's games have only 11 knight-fork positions, enough for one round. `benchmarks/narrator/lesson_games` adds 12 games from the same archive. The rule was fixed before the search: after the gate's last game, number 640, take the first 12 qualifying games in the archive's order in which Spot64 finds a knight-fork lesson. They are numbers 657 to 843. Every lesson in these games is used, not only the knight forks.

They were chosen for their forks, so they say nothing about how often a mistake happens, and no precision is measured on them. Both groups of texts draw on them alike. The engine gate's own files and results do not change.

The recording uses the gate's Stockfish 18 binary and settings, and `prepare` refuses it if either differs. It holds the rule, the game numbers, the commit of `src` and the SHA-256 of each script that decides which games are taken. An interrupted run goes on only if all of these are unchanged. To repeat it, remove the folder, then run the script with the archive and the app's resources folder that the [engine gate](engine-gate.md#recording-and-replay) names, and a folder for partial results:

```sh
PYTHONPATH=. uv run python scripts/record_lesson_games.py ARCHIVE RESOURCES WORK
```

## Limits

What the validator checks on the slot path:

- **Moment.** A claim is checked at the position its clause names: "after {played}", "before {best}", the end of a named line, a sequence of moves, or the move a sentence is about. Parts of one clause that name different moves are checked separately.
- **Roles and movers.** Whose move a slot is, whether it is the played or the best move, and which side a line move belongs to.
- **Scores.** Signs and perspective (always the learner's view), comparisons between moves ("{best} was stronger"), and whether a score or a factor such as king safety rose or fell for the move the sentence names. "{played} instead of {best}" names the choice and ranks nothing.
- **Closed claim world.** A sentence with a chess word that no rule reads ("this is a forcing idea", "you trapped the queen", "guarantees a draw") falls back to the template. On either validation path, a named piece or a pronoun for one must be read by a checked statement. Some unchecked descriptions still pass, for example a synonym ("the horse"), a possessive ("hers"), two verbs that share one piece ("lures and wins the queen", "which is worth 9 pawns and runs away"), a participle ("{capture:best}, lured out") or a clause with no subject ([#352](https://github.com/spot64-chess/spot64/issues/352)).

The grammar path checks only the code-written Analysis Board template. It applies the same checks to plain-text claims: signed scores within 25 cp, who wins which piece, which side played a move, and pieces on squares, hanging or attacked at the named moment, including promotion pieces and castling sides.

What it does not do:

- **Future positions.** A claim about a position after the evidence lines end ("your opponent will eventually win the pawn", "later you can castle") cannot be checked and is rejected. #311 left open whether to search further to support such claims.
- **Cross-sentence references.** On the slot path, even a claim that names no piece can refer to one in a previous claim. The check does not resolve what a pronoun means: an unread pronoun falls back even if it refers to a move or score. A pronoun used as the subject of a checked fact still passes, as in "it would {capture:best}". A few fixed forms are not read as pieces ([#381](https://github.com/spot64-chess/spot64/issues/381)): "who" after people ("players who rush") or in a question about which side gains ("ask who benefits", "gains", "profits"), "this one" or "that one" after "better than" or "worse than" ("{best} is better than that one"), and a capital letter naming a plan ("Plan B"). A relative clause attached to one of them is still read, so "{best} is better than that one, which runs away" falls back ([#440](https://github.com/spot64-chess/spot64/issues/440)). "The best reply" is not read as the best move.
- **Ordinary tone.** The introductory "it looks/sounds like …", the standalone reassurance "it happens to everyone/us all/you", the standalone remark "they are well/better prepared [than you/we think/expect]" and "this/that one stings/hurts" do not refer to pieces. A standalone frame may be one sentence of a longer claim ("The swing is 8.50 pawns. That one stings."). They do not excuse an unread piece reference elsewhere in the text.
- **Counts and absences.** "Each side still has one pawn" and other counts of pieces have no rule. No fact records an absence ("you are not up a piece").
- **Plain notation on the slot path.** True sentences that write squares or moves outside slots are rejected (70 of the 72 labelled false rejections).
- **Engine accuracy.** Every check trusts the engine lines and scores in the evidence. A wrong engine line makes a matching sentence pass.
