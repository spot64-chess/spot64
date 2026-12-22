# The diagnosis gate on the engines Spot64 ships

Spot64 names a mistake type only when that type has passed a precision gate on recorded games. Those gates were measured with Stockfish 19 ([real-game diagnosis](real-game-diagnosis.md)), which no Spot64 release contains. Release 0.3.11 contains Stockfish 18 and Caissa 2.0. This page fixes, before any recording, how the gate is measured on those two engines and what each result will mean.

**Status: protocol only. Nothing has been recorded.** The machine-readable half is [`protocol.json`](../../benchmarks/diagnosis/engine_gate/protocol.json). Where the two disagree, the file is what the recorder and the scorer use.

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

Not recorded yet.
