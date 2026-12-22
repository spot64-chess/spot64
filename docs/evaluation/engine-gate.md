# The diagnosis gate on the engines Spot64 ships

Spot64 names a mistake type only when that type has passed a precision gate on recorded games. Those gates were measured with Stockfish 19 ([real-game diagnosis](real-game-diagnosis.md)), which no Spot64 release contains. Release 0.3.11 contains Stockfish 18 and Caissa 2.0. This page says how the gate is measured on those two engines, what each result means, and [what came out](#results).

The protocol, from "The question" to "Recording and replay", was fixed and merged before the recording (`bc9873e6`) and has not changed since. The machine-readable half is [`protocol.json`](../../benchmarks/diagnosis/engine_gate/protocol.json). Where the two disagree, the file is what the recorder and the scorer use.

## The question

When an install analyses a game with one of its own engines, how often is the mistake type it names correct? The answer is given for each engine and each of the six mistake types Spot64 trusts today.

## Games

The source is the January 2013 archive of rated standard games that Lichess publishes under CC0, the same one the earlier gates used. A game qualifies when its PGN has no errors, both ratings are between 600 and 1600, and it has at least 20 plies. The earlier samples took qualifying games 1 to 440. This one takes the next 200, **441 to 640**, in the archive's own order.

The recorder refuses to start if the archive's SHA-256 differs, if the first games are not those of the earlier samples, or if any selected game is named anywhere in this repository. No game is replaced, and none is added afterwards.

## Engines and searches

Both engines are the exact files of the macOS app of release 0.3.11, checked by SHA-256. Caissa runs with the profile that ships beside it. The results hold for these builds; the Windows and Linux builds of the same versions are not measured here.

| Search | Positions | Budget |
|---|---|---|
| Fast pass | Every position of every game | 10,000 nodes, one line |
| Deep search | Before and after every move that either engine's fast pass picks | 1,000,000 nodes, four lines |

Every search uses one thread and a 16 MB hash, and starts from a cleared engine. The budgets, the rule that picks a move (a swing of 150 centipawns) and the detectors are those of the app. Searches are limited by nodes, never by time, so the speed of the computer and the number of searches running side by side do not change a result.

Each engine is measured as an install uses it. Its own fast pass picks the moves, and its own deep searches supply the evidence a diagnosis needs.

## The judge

A diagnosis is correct when an independent rule finds the same mistake type in the deep searches of a **reference engine**. The rule is the one behind the current gates (`missed_check_corrected_reference_labels` with the trust holdout's omission check). It reads only the first line of the deep searches before and after the move.

**Stockfish 18 is the reference for both engines.** The gate is decided against it alone. The same scores are also reported with Caissa 2.0 as the reference, together with the number of diagnoses both engines make. Those figures show how much a result depends on the choice of reference, and decide nothing.

This favours Stockfish 18: when it is the engine being measured, its evidence and its judge come from the same searches. The figures with Caissa as the reference are the check on that. A pass means agreement with a deep engine search. It does not mean that a human coach would name the same mistake, and it says nothing about whether a lesson helps.

## The gate

A mistake type passes on an engine with **precision of at least 0.80 on at least 10 diagnoses**, the bar in use today. The report also gives the counts, the misses, and the 95% Wilson interval of the precision. The interval treats diagnoses as independent, although several can come from one game.

| Result for a mistake type on an engine | What it means |
|---|---|
| Passes | Spot64 may show the diagnosis as trusted when that engine made the analysis |
| Precision below 0.80 | The diagnosis is provisional on that engine |
| Fewer than 10 diagnoses | Not measured well enough, so provisional on that engine |

A provisional diagnosis stays visible and keeps its lessons; it is labelled as not yet reliable. A result on one engine never carries over to the other, and the Stockfish 19 results are not evidence for either. Nothing is tuned on these games, no threshold moves after the recording, and a missed gate does not lead to another sample under this protocol. Every row is reported, whichever way it falls.

A stricter bar, a 95% lower bound of 0.80 on a fresh sample, is planned separately. The interval is reported here so that readers can see which rows would meet it on this sample.

## Recording and replay

The recorder runs once, on a commit of `main` that contains this protocol, with no local change to `src/spot64`, `scripts` or the protocol file:

```sh
uv run python scripts/record_engine_gate.py ARCHIVE.pgn.zst Spot64.app/Contents/Resources WORK_DIRECTORY
```

It keeps finished games in the work directory, so an interrupted run goes on from there and never repeats a finished game to get another answer. The work directory belongs to one protocol commit. When every search is done it writes the games, one compressed recording per engine, and a manifest with the commit and the SHA-256 of every file. It refuses to write over an existing recording.

The report comes from the recordings alone and starts no engine:

```sh
uv run python -m spot64.learning.evaluation.engine_gate
```

## Results

Recorded on 2026-12-22 on an Apple silicon Mac, at commit `bc9873e6`, which contains this protocol. The 200 games have 12,702 moves. The two fast passes together picked 2,303 of them, and both engines searched all of those deeply. No game was replaced or searched again.

**All six mistake types pass on both engines.** Under the rule above, Spot64 may show each of them as trusted when Stockfish 18 or Caissa 2.0 made the analysis.

### Stockfish 18, judged by Stockfish 18

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `board_awareness.hanging_piece` | 216 | 35 | 57 | 251 | 0.861 | 0.812 to 0.898 | pass |
| `tactics.fork.knight` | 12 | 2 | 11 | 14 | 0.857 | 0.601 to 0.960 | pass |
| `threat_processing.allowed_mate` | 71 | 1 | 1 | 72 | 0.986 | 0.925 to 0.998 | pass |
| `threat_processing.missed_capture` | 155 | 35 | 71 | 190 | 0.816 | 0.755 to 0.864 | pass |
| `threat_processing.missed_check` | 112 | 6 | 59 | 118 | 0.949 | 0.893 to 0.976 | pass |
| `threat_processing.missed_direct_threat` | 357 | 52 | 150 | 409 | 0.873 | 0.837 to 0.902 | pass |

### Caissa 2.0, judged by Stockfish 18

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `board_awareness.hanging_piece` | 202 | 23 | 50 | 225 | 0.898 | 0.851 to 0.931 | pass |
| `tactics.fork.knight` | 18 | 4 | 5 | 22 | 0.818 | 0.615 to 0.927 | pass |
| `threat_processing.allowed_mate` | 68 | 3 | 4 | 71 | 0.958 | 0.883 to 0.986 | pass |
| `threat_processing.missed_capture` | 150 | 35 | 71 | 185 | 0.811 | 0.748 to 0.861 | pass |
| `threat_processing.missed_check` | 108 | 22 | 46 | 130 | 0.831 | 0.757 to 0.886 | pass |
| `threat_processing.missed_direct_threat` | 366 | 53 | 153 | 419 | 0.874 | 0.838 to 0.902 | pass |

### Two types Spot64 doesn't show

Spot64 also has detectors for pins and overloaded defenders. They failed the gate with [Stockfish 19](real-game-diagnosis.md#tactics-holdout), so players never see them. The protocol didn't ask for them, and nothing is decided here, but the recordings can score them by the same rule. They fail as clearly on the shipped engines.

Stockfish 18, judged by Stockfish 18:

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `tactics.pin` | 8 | 123 | 6 | 131 | 0.061 | 0.031 to 0.116 | below precision threshold |
| `tactics.overloaded_defender` | 3 | 201 | 5 | 204 | 0.015 | 0.005 to 0.042 | below precision threshold |

Caissa 2.0, judged by Stockfish 18:

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `tactics.pin` | 8 | 152 | 6 | 160 | 0.050 | 0.026 to 0.096 | below precision threshold |
| `tactics.overloaded_defender` | 5 | 269 | 6 | 274 | 0.018 | 0.008 to 0.042 | below precision threshold |

### What the choice of reference changes

These tables decide nothing. They repeat the two above with Caissa 2.0 as the judge.

Stockfish 18, judged by Caissa 2.0:

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `board_awareness.hanging_piece` | 218 | 33 | 60 | 251 | 0.869 | 0.821 to 0.905 | pass |
| `tactics.fork.knight` | 12 | 2 | 14 | 14 | 0.857 | 0.601 to 0.960 | pass |
| `threat_processing.allowed_mate` | 69 | 3 | 3 | 72 | 0.958 | 0.885 to 0.986 | pass |
| `threat_processing.missed_capture` | 152 | 38 | 72 | 190 | 0.800 | 0.737 to 0.851 | pass |
| `threat_processing.missed_check` | 111 | 7 | 62 | 118 | 0.941 | 0.883 to 0.971 | pass |
| `threat_processing.missed_direct_threat` | 350 | 59 | 145 | 409 | 0.856 | 0.818 to 0.886 | pass |

Caissa 2.0, judged by Caissa 2.0:

| Mistake type | TP | FP | FN | Support | Precision | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---|---|
| `board_awareness.hanging_piece` | 205 | 20 | 47 | 225 | 0.911 | 0.867 to 0.942 | pass |
| `tactics.fork.knight` | 18 | 4 | 7 | 22 | 0.818 | 0.615 to 0.927 | pass |
| `threat_processing.allowed_mate` | 71 | 0 | 1 | 71 | 1.000 | 0.949 to 1.000 | pass |
| `threat_processing.missed_capture` | 157 | 28 | 71 | 185 | 0.849 | 0.790 to 0.893 | pass |
| `threat_processing.missed_check` | 112 | 18 | 51 | 130 | 0.862 | 0.792 to 0.911 | pass |
| `threat_processing.missed_direct_threat` | 362 | 57 | 150 | 419 | 0.864 | 0.828 to 0.893 | pass |

No verdict changes with the judge. Precision moves by at most 0.03 for Stockfish 18 and 0.04 for Caissa 2.0. An engine usually scores a little higher when it judges itself, but not for every type. Missed capture on Stockfish 18 is exactly at the bar when Caissa is the judge (152 of 190).

The two engines often name different mistakes. Stockfish 18 made 1,054 diagnoses and Caissa 2.0 made 1,052, and 752 are the same type on the same move.

### How firm the passes are

- **Knight fork** rests on 14 and 22 diagnoses. Its intervals reach down to about 0.60, so this sample shows little more than that it cleared the bar.
- **Missed capture** has the lowest precision on both engines, 0.816 and 0.811, and intervals that start near 0.75.
- The planned stricter bar, a lower bound of 0.80, would hold here for hanging piece, allowed mate and missed direct threat on both engines, and for missed check on Stockfish 18 only.
