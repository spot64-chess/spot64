# Positions for the blind transfer test

Spot64 can show that you solve your own lessons again. It can't yet show whether you find the same idea in a position you have never seen, or avoid the same mistake there. The first test that tried was withdrawn: some of its positions were lost whatever you played, and others had several good answers. This page fixes how the positions for its replacement are chosen and checked.

**Status: Train offers both tests, and Your progress shows the result. Nobody has reported a result yet.**

## What the file holds

[`transfer_probes.json`](../../src/spot64/content/transfer_probes.json) holds 240 positions:

- **30 for each of the six mistakes that become lessons**, in three sets of ten with equal difficulty. Two sets are for the two tests, and the third is a spare.
- **60 safe positions**, 20 in each set, where nothing special is needed.

Every position lists the moves it accepts. Grading an answer looks it up in that list, so the same answer always gets the same result and no engine runs.

## Where they come from

They come from the [imported puzzle catalogue](../../THIRD_PARTY_NOTICES.md#lichess-puzzle-database), 6.2 million puzzles. Only well-tested puzzles rated 1000 to 1599 count, and the 50,000 that a normal import adds are left out. The rating is the puzzle's own.

Nobody picks a position by hand. [`build.py`](../../benchmarks/transfer_probes/build.py) takes candidates in a fixed arbitrary order (a hash of the puzzle's id), scores them, and keeps those that pass every rule.

## The rules

Both engines Spot64 ships, Stockfish 18 and Caissa 2.0, score every legal move, with 2 million nodes for each position. A position must pass with both. "Points" are points of winning chances for the side to move.

**Every position**

- The side to move isn't lost: at least 40%.
- It isn't in check, has at least ten legal moves, and there are at least eight pieces on the board.
- All 240 come from different games, and any two differ on at least ten squares.

**A position for a mistake**

- Exactly one move is good. Every other move costs at least 20 points, so no answer is a matter of opinion. Spot64 calls a move sound up to 8 points.
- **To find** (knight fork, winning capture, winning check): the good move carries out the idea, and missing it would give exactly that lesson. A knight fork that is also a check counts as a knight fork, as in your lessons.
- **To avoid** (hanging piece, missed direct threat, allowed checkmate): at least 60% of the wrong moves make exactly that mistake, by the rules that name it in your games. The good move is not a capture, a check or a promotion, because then the player might only be looking for a tactic.

**A safe position**

- At least half of the moves are fine, at least three are sound, and at least a fifth clearly fail. A move fails when it costs 20 points or more, and both engines must agree on every move.
- The side to move isn't already winning: at most 75%.
- In half of them a fork, a capture or a check looks good and fails. A real player fell for it. In the others a piece looks attacked and doesn't need saving.

**The sets**

- The average rating of any two groups of ten differs by at most 15 points.
- In each set, safe positions have about as many pieces and legal moves as the others, so they don't stand out.

## What the search found

| Idea | Candidates in the catalogue | Searched in depth | Passed |
|---|---:|---:|---:|
| Knight fork | 106,462 | 166 | 156 |
| Missed capture | 341,771 | 162 | 152 |
| Missed check | 645,407 | 158 | 156 |
| Hanging piece | | 170 | 144 |
| Missed direct threat | | 212 | 175 |
| Allowed checkmate | | 36 | 36 |
| Safe: tempting fork | 29,974 | 160 | 52 |
| Safe: tempting capture | 134,308 | 128 | 19 |
| Safe: tempting check | 52,769 | 160 | 67 |
| Safe: only looks attacked | 268,276 | 236 | 43 |

The three mistakes to avoid share 5,449 candidates: quiet defensive moves. All of them got a short search with Stockfish 18, which shows the mistake that threatens. Of the other candidates only a sample was searched, so the last column is not the whole supply. The scores of rejected candidates aren't kept: checking these counts takes a new run.

**Allowed checkmate is the scarce one.** Only 36 positions pass and 30 are used, so a larger set needs a wider range of ratings.

## Does a longer search agree?

An engine that divides 2 million nodes among 30 moves doesn't look very far. So Stockfish 18 searched the 240 chosen positions again with 20 million nodes each ([`recheck.py`](../../benchmarks/transfer_probes/recheck.py)):

- **All 180 answers hold.** For every mistake position, the accepted move is still the only good one.
- **Practically nobody fails a safe position unfairly.** Of the 715 moves that count as failures, one now costs slightly less than 20 points (17.8).
- **Some doubtful moves pass.** Of the 1,132 accepted moves in safe positions, 53 (5%) now cost 20 points or more.

This compares one engine with itself. It isn't proof: the exact endgame tables cover at most seven pieces, and these mistakes hardly occur there.

## How the first test runs

Train offers it right before a lesson, so a player without lessons isn't asked yet. `/v1/blind-test` opens the test, shows a position, takes an answer and stops. The rules are in [`blind_test.py`](../../src/spot64/learning/blind_test.py).

**Who gets it.** A player who hasn't trained every idea yet, once. Declining it or stopping early uses it up; only **Reset learning progress** offers it again. Only untrained ideas are in it, because a trained one has no "before". An idea counts as trained once you have:

- answered a lesson on it, right or wrong;
- started a puzzle in a theme you chose that practises it, by the [concept graph](../concept-ontology.md) (only allowed checkmate has no such theme);
- opened a [Foundations unit](../foundations-path.md#progress-records) that teaches it, or been shown a checkpoint position that tests it.

Training that Spot64 no longer knows about doesn't count: lessons of a game you deleted, or units opened before Spot64 saved that.

**Which positions.** The whole test uses one of the three sets: the one with the most positions left for you. Positions you have met in a puzzle, a checkpoint or one of your games are left out and not replaced. No puzzle mode offers a test position.

**Parts.** Up to five, each with two positions for each untrained idea and four safe ones, in an arbitrary order. An idea you train between two parts leaves the rest of the test. The test resumes where you left it, and ends by itself when no untrained idea has a position left, also between two parts.

**Answers.** One try for each position, graded from the list of accepted moves. The response holds only the next board and how far the test is: no idea, no position ID, and not whether the answer passed.

## How the second test runs

It asks again about the ideas the first test measured, with one of the two sets you haven't seen. Parts, answers and grading are the same.

**Which ideas.** An idea you trained since the first test is in it once you haven't trained it for 21 days. Ideas you never trained are in it too: they show what changes without training. An idea trained more recently is left out, and so is one the first test didn't measure.

**The rest.** Lessons keep coming back, so 21 days without one rarely happen by themselves. Three weeks after the first test, Spot64 can propose a rest:

- **At most half of your ideas rest,** counting those you have trained or have lessons on, and rounding down. The ones untouched the longest are chosen. With only one idea there is no rest, because all your lessons would stop.
- **Until when:** 21 days after the last training on any of them, so the time they already rested counts.
- **What pauses:** lessons on these ideas in **Train** and **Your mistakes**. Daily puzzles, game reviews and everything else go on, and reviews that fall due wait.
- **If you train a resting idea anyway,** nothing stops you. That idea needs 21 days again. The pause doesn't get longer, so the lessons can come back before the test opens.
- **If you come back late,** the lessons stay paused for up to 14 more days, or until the test ends.

You can decline a rest or stop it early. That doesn't use up the test: it is still offered once an idea happens to rest for 21 days.

**When it is offered.** After an agreed rest, once a trained idea has rested for 21 days. Without one, once as many ideas have rested as Spot64 would have asked for. It is given once; declining it or stopping early uses it up.

## How the result is read

**Your progress** shows it once the second test is over, stopped or declined. Before that, no screen shows an answer. [`blind_test_results.py`](../../src/spot64/learning/blind_test_results.py) does the counting.

- **What counts:** only ideas that both tests measured. An answer of the first test counts if you hadn't trained the idea yet, and an answer of the second if you hadn't trained it for 21 days or never had.
- **Three groups:** ideas you trained between the tests, ideas you didn't train, and safe positions, which the screen calls quiet positions. Safe positions have no rating, so they are never added to the others.
- **The range** beside each count is the 95% Wilson interval.
- **A change** is named only when the 95% range of the difference leaves out zero (Newcombe's method 10, for two independent rates). Otherwise the screen says that there isn't enough data. It treats the positions of one player as independent, which they are only roughly.
- **A single idea** has at most ten positions in a test. The screen shows its counts under **How this works** and names no change.

A change is not proof that training caused it. Ideas you didn't train are the comparison: if they moved as well, something else was at work.

## What Spot64 saves

Two tables hold the test's results.

**`blind_tests`**, one record for each test:

- `kind`: `first`, before the first lesson on an idea, or `second`, at least 21 days after the last one.
- `created_at`, `opened_at` and `closed_at`: when the test was offered, opened and ended. A test that was closed without being opened was declined. If it still names a rest, only that rest was declined or stopped. A test that was opened but not closed is still running, and a player has at most one test that isn't closed.
- `test_set`: which of the three sets it uses, chosen when it opens.
- `rest_ideas` and `rest_until`: the ideas whose lessons pause before a second test, and until when. A rest that was declined is saved too, already closed, so that it isn't proposed again. Declining the test after its rest clears both.

**`blind_test_positions`**, one record for each position of a test:

- `part` and `number`: the part it belongs to, from 1 to 5, and its place in the whole test, from 0.
- `position_id`, `fen` and `idea`: the position, its board and the mistake it measures, or no idea for a safe position.
- `served_at` and `answered_at`: when it was shown and answered. A position that was shown counts as seen, answered or not, and a player gets each position only once.
- `move` and `passed`: the answer and its result, empty until answered.
- `last_trained_at`: when the player had last trained that idea at the time of the answer, or empty for never. It is saved with the answer, because deleting a game later removes its lessons.

A finished test keeps its boards and results even if the positions in the file change later. The results never move a rating, a streak, a review schedule or a skill estimate. They are part of the [player archive](../player-archive.md) from version 6 on, but not of the [training record](../training-record.md). Deleting your player data or using **Reset learning progress** removes them; after a reset, a new test can show positions you have met before.

## Limits

- **The rules are mechanical.** They can't tell whether a position is instructive. So a strong player looks through at least 64 of them before a player gets the test: eight rounds of eight, each with one position for every mistake and two safe ones, in an order that a hash fixes beforehand. Every further round is welcome. A position that they reject is replaced. If they reject three or more of the first 64, the rules above are corrected before anything ships. If they reject none, up to 9 of the 240 can still be unclear or dull (95% confidence).
- **Safe positions have no rating of their own.** They are matched by how they look, so their result will be shown apart.
- **Direct threats come mostly from endgames.** Those positions have 13 pieces on average, the others 18 to 22.
- **One range of difficulty.** Very weak and very strong players will get nearly all wrong or nearly all right.
- **The answers are public.** The file is in this repository, and a player may know a position from elsewhere.
- **Caissa's scores are read on Stockfish's scale**, as Spot64 does everywhere ([engines](../engines.md)).

## Do it again

`spot64-cli puzzles import --download` saves the catalogue file. Commit any change to the code first. Then:

```bash
uv run python -m benchmarks.transfer_probes.build CATALOGUE.csv.zst --stockfish PATH --caissa PATH
uv run python -m benchmarks.transfer_probes.recheck --stockfish PATH
```

The first takes about half an hour on ten cores and the second about ten minutes. [`manifest.json`](../../benchmarks/transfer_probes/recorded/manifest.json) names the catalogue file, the engines, the settings, the commit and the code of the recorded run, and the counts above. The recorded scores are beside it, and `recheck.jsonl` starts with the same facts about the longer search. Neither command runs with uncommitted code.

`tests/unit/test_transfer_probes.py` checks the rules on this page against the recorded scores, and that each of them refuses a broken example. One rule it can't check: that all positions come from different games. The builder makes sure of that, but the file doesn't name the games.
