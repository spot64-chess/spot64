# Blind test of the experimental coach

The coach's faults that the board alone shows are [counted](coach-faults.md). That doesn't show whether its reason is the one a strong player would give. This page fixes how a strong player will answer that, before anyone has seen a position.

**Status: rules only. Nobody has judged anything.**

## The question

When the coach explains a mistake, does it give the real reason, is what it says true, and would it help?

## The judge

One strong player who has not worked on the coach and is not a maintainer of Spot64. The judge may use a chess engine, but not Spot64, and agrees not to read this repository before finishing. The name is published only if the judge agrees.

## The positions

120 real mistakes, one from each game:

| Half | Mistakes | The coach's reason |
|---|---:|---|
| Positional | 60 | Something that the moves changed on the board, or a threat |
| Mate or material | 60 | The move allows or misses a mate, or costs a piece or a pawn. The lesson can say why, such as a guard that left |

They come from the open game database's file for March 2013. No position from that file was used to build or measure the coach. The rule is the one of the [measuring sets](coach-faults.md#the-two-sets): both players rated 600 to 1600, one mistake drawn from each game by its address. Games are taken in file order until both halves are full; a mistake for a half that is already full is left out, and so is a move that the coach calls good. When the coach says that it finds no clear reason, there is nothing to judge: the mistake is left out, and the key counts how many were. Nobody picks a position by hand.

The coach, its sentences and its engine settings are fixed at one commit before the positions are drawn. The key names that commit, the archive and the engine with their digests. The lessons use the serious tone.

## What the judge does

The sheet is one web page that works offline. For each mistake:

1. The page shows the board after the mistake, the move and the position. The judge writes in a few words why the move is a mistake.
2. Only then the page shows the lesson, with every line playable on the board. The judge's own reason can't be changed any more.
3. The judge answers three questions, with room for a note:

| Question | Answers |
|---|---|
| Is everything it says true? | Yes, no, can't tell |
| Does it give the reason, or one of the main reasons? | Yes, no |
| Would it help a player rated 600 to 1600? | Yes, no |

The order of the positions is fixed by a hash and says nothing about the halves. The page doesn't say which half a mistake belongs to.

## The result

The coach **passes** if both are true:

- At least **42 of the 60** positional lessons get "yes" to all three questions.
- At most **2 of all 120** lessons get "no" or "can't tell" to the first question.

The result is published here, pass or fail, with the number of mistakes left out because the coach gave no reason, the share for each question, its 95% interval, and both halves apart. The limits don't change after the positions are drawn.

After a fail, the faults are fixed and there is one more test, with new games and another judge. After a second fail the coach stays an experiment, and the way it finds its reason is reconsidered.

## What it can't show

- One judge. Another strong player would answer some of them differently, and there is no second one to compare with.
- 42 of 60 is 70%, and its 95% interval runs from 57% to 80%.
- The page shows a lesson only after the judge has written a reason, but it holds all lessons from the start. A judge who looks into the page's source can read them first. The test trusts the judge not to.
- The players are rated 600 to 1600. It says nothing about stronger players.

## Running it

```sh
uv run python -m benchmarks.coach_blind_test.sheet prepare FOLDER --archive FILE.pgn.zst --engine PATH/stockfish
```

writes `sheet.html` for the judge and `key.json`, which stays with whoever runs the test until the answers are in. It refuses uncommitted changes in `src` or `benchmarks`, and a folder that already has a sample. At the end the judge presses **Save answers** and sends the file back.

```sh
uv run python -m benchmarks.coach_blind_test.sheet score FOLDER ANSWERS.json
```

prints the result from the key and the answers alone, so a later change to the coach can't change it. It refuses a changed key, and answers that are incomplete or belong to another sheet.
