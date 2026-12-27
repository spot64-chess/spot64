# Faults in the experimental coach's reasons

For a mistake that loses no material and allows no mate, the experimental coach names what changed on the board: something the opponent gets, or something the better move keeps ([how it works](../system-design.md#lessons-review-and-transfer)). Whether that is the real reason needs a strong player. Some faults don't: the board shows them. This page counts those.

Fewer faults here doesn't prove that the reasons are right. It removes reasons that can't be right.

## What is counted

| Fault | What it means |
|---|---|
| gets: was there before | The lesson says that the opponent "gets" something they already had before the move |
| keeps: wasn't there before | The lesson says that the better move "keeps" something that wasn't there before the move |
| gone two half-moves later | What the lesson names is gone after the next two half-moves of the same line |
| first place was a tie | Another motif was ranked as high, and the order of an internal list decided |
| changes at 1 million | The lesson has another kind or another reason when the engine searches 1 million positions instead of 300,000 |

"The same thing" means the same motif for the same side on at least one of the same squares.

## The two sets

Both hold mistakes from rated games in the open database's files for January and February 2013, which are in the public domain. Both players are rated 600 to 1600. There is one mistake from each game, drawn by the rule in [`record.py`](../../benchmarks/coach_faults/record.py), and each is stored with the engine lines the coach reads. The engine is Stockfish 18 with one thread and 16 MB of memory, as in the app. Each file starts with its provenance: the archive, the rule, the code and the digests of the engine and its networks.

| Set | Mistakes | From | Use |
|---|---:|---|---|
| Tuning | 228 | 140 of the February games 1 to 150 that meet the rule, and 88 January games that the port of the coach was checked on | Trying things out, as often as needed |
| Check | 198 | 198 of the February games 201 to 415 that meet the rule | Once for each finished change. Never to choose between two versions |

The other games in those ranges have no mistake that fits the rule (7), or were left out by a slip in the first recorder, which dropped every 17th game (20). Which game that is depends only on its place in the file. The recorder is corrected, and has recorded both sets once more from committed code: every game gave the same mistake, and all 426 mistakes the same lines.

The sets were fixed before any change to how the coach picks its reason. No position from them may appear in the coach's blind test or among lessons that are checked by hand.

## Counts

Run `uv run python -m benchmarks.coach_faults.count tuning`. It starts no engine.

### Tuning

| Fault | At the start |
|---|---:|
| gets: was there before | 41 of 98 |
| keeps: wasn't there before | 42 of 80 |
| gone two half-moves later | 10 of 178 |
| first place was a tie | 95 of 178 |
| changes at 1 million | 64 of 228 |

### Check

| Fault | At the start |
|---|---:|
| gets: was there before | 36 of 93 |
| keeps: wasn't there before | 42 of 90 |
| gone two half-moves later | 11 of 183 |
| first place was a tie | 97 of 183 |
| changes at 1 million | 52 of 198 |

At the start, each set has 110 lessons with a positional reason. On the 88 earlier mistakes, 65 lessons are the same at 1 million.
