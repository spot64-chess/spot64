# Blind review of diagnoses by coaches

Spot64's accuracy checks compare a quick engine search with a deep one, and both apply nearly the same rules ([the gate on the shipped engines](engine-gate.md)). A pass shows that a diagnosis survives a deeper look. It does not show that a coach would name the same mistake. This page fixes how two coaches will answer that question, before either has seen a position.

**Status: protocol only. No coach has answered anything.**

## The question

When Spot64 names a mistake, how often does an independent coach, who does not know what Spot64 said, name the same one?

## The coaches

Two people who teach chess. Neither may be a maintainer of Spot64 or a contributor to it. They work apart and do not discuss the positions until both have finished. They may use a chess engine, but not Spot64. The labels can be worked out from this repository, so they agree not to look at it before they finish. Their names are published only if they agree; otherwise the report calls them coach A and coach B.

## The positions

They come from the 200 games of the [engine gate](engine-gate.md#games), as analysed by Stockfish 18, the engine new installs use. A position enters the pool when the quick pass found that the move lost at least 1.5 pawns. Its label is the one mistake Spot64 would name for the move, or none.

| Spot64's label | In the pool | In the sample |
|---|---:|---:|
| Hanging piece | 251 | 62 |
| Missed direct threat | 158 | 62 |
| Missed capture | 117 | 62 |
| Allowed checkmate | 72 | 62 |
| Missed check | 65 | 62 |
| Knight fork | 13 | 13 |
| None (controls) | 818 | 62 |

The sample has 385 positions. Within each label the choice follows a fixed arbitrary order (a hash of the game and the move), so nobody picks positions by hand. With 62 positions and 70% agreement, one coach's 95% interval runs from about 58% to 80%.

There are too few knight forks to decide anything about that type. They are included so that coaches meet every kind of mistake, and the report gives their count without a verdict.

## What a coach sees

Seven booklets of 55 positions each, as web pages that work offline. Every booklet has the same mix of labels, and the two coaches get the positions in different orders. A page shows the board before the move, the opponent's last move, the move that was played and the position's FEN. It shows no label, no player, no game and no engine line, and says that Spot64 names nothing for some of the moves.

For each position the coach chooses one **main** mistake:

- one of the six Spot64 names, each explained in a sentence
- something else, with a note
- no clear mistake

They may also tick others that fit, and write a note.

## The measure

For each of the six types:

- **Agreement** is the share of positions with that label where the coach's main choice is the same type. It is given for each coach with a 95% Wilson interval. The mean of the two decides.
- **The threshold is 70%.** A type meets it when the mean is at least 70% over at least 30 positions that both coaches answered. With fewer positions there is no verdict.

The report also gives, without a threshold:

- how often the label is the coach's main choice or one of the others they ticked, which separates a wrong label from a different priority
- what the coaches chose instead
- what they chose for the controls
- how often the two coaches agree with each other, and Cohen's kappa with a 95% interval that redraws whole games. If the coaches often disagree with each other, low agreement with Spot64 says less about Spot64.

Only booklets finished by both coaches count. Because every booklet has the same mix, a review that stops early still gives a fair, smaller sample. A stop because of what the answers show is not allowed, and nobody scores anything before both coaches have finished.

## What follows

Every row is published, whichever way it falls, and `benchmarks/diagnosis/REVIEW.md` is completed with it. A type below 70% gets its own issue to rework its rule or its name, with the coaches' notes and what they chose instead. This review changes no label by itself. The threshold, the sample and the list of causes do not change after the first answer.

## Running it

```sh
uv run python -m benchmarks.diagnosis.blind_review prepare FOLDER
```

writes `coach-A` and `coach-B`, one folder for each coach, and `key.json`. The key holds the labels, the commit they come from and the digest of the recording, and stays with whoever runs the review. The command refuses to run with uncommitted changes in `src` or `benchmarks`. The coach opens a booklet in a browser, which keeps the answers, and presses **Save answers** at the end. The page then saves one file per booklet. When both coaches have finished:

```sh
uv run python -m benchmarks.diagnosis.blind_review score FOLDER ANSWER_FILES...
```

prints the report from the key and the answers alone, so a later change to Spot64 can't change the sample or a label. It refuses a changed key, and a file that is incomplete, comes twice or answers booklets made from another sample.
