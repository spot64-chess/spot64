# Faults in the experimental coach's reasons

The experimental coach says why a move was a mistake ([how it works](../system-design.md#lessons-review-and-transfer)). Whether that is the real reason needs a strong player. Some faults don't: the board shows them. This page counts those, and says where the reasons come from.

Fewer faults here doesn't prove that the reasons are right. It removes reasons that can't be right.

## Where the reasons come from

A lesson gives the first of these reasons that passes its tests and that it can explain in full ([changes](#changes)). Moves in a game that was already decided are no real mistakes here.

| | Tuning | Check |
|---|---:|---:|
| real mistakes in open games | 199 of 228 | 162 of 198 |
| a mate | 0 of 199 | 0 of 162 |
| a threat of mate | 0 of 199 | 0 of 162 |
| a piece left under attack | 12 of 199 | 10 of 162 |
| a piece in danger before the move | 18 of 199 | 7 of 162 |
| a check that helps the opponent | 1 of 199 | 0 of 162 |
| what the moved piece did before | 11 of 199 | 9 of 162 |
| the right idea in the wrong order | 3 of 199 | 0 of 162 |
| a protected piece taken | 3 of 199 | 2 of 162 |
| a piece moved to an unsafe square | 6 of 199 | 6 of 162 |
| the wrong piece took | 1 of 199 | 3 of 162 |
| the wrong piece was taken | 1 of 199 | 0 of 162 |
| the only guard left alone | 2 of 199 | 0 of 162 |
| other material won or lost | 26 of 199 | 15 of 162 |
| what the opponent's reply attacks | 8 of 199 | 8 of 162 |
| a trade that helps the opponent | 0 of 199 | 1 of 162 |
| a piece that got away | 0 of 199 | 2 of 162 |
| what the better move attacks | 0 of 199 | 0 of 162 |
| something else on the board | 0 of 199 | 0 of 162 |
| no clear reason | 107 of 199 | 99 of 162 |
| no clear reason when no material is lost | 81 of 101 | 67 of 87 |
| changes at 1 million | 35 of 228 | 41 of 198 |

Run `uv run python -m benchmarks.coach_faults.count tuning check` for these counts. It starts no engine. "Changes at 1 million" counts lessons with another kind or another reason when the engine searches 1 million positions instead of 300,000.

## Faults of the earlier versions

These counts end with the change that made nearly all of these faults impossible: since then a motif is a reason only if it is new on the board, stays there and isn't there after the other move.

| Fault | What it means |
|---|---|
| gets: was there before | The lesson says that the opponent now "has" something (at first: "gets"), and they already had it before the move |
| keeps: wasn't there before | The lesson says that the move "gives up" something (at first: the better move "keeps" it), and it wasn't there before the move |
| gone two half-moves later | What the lesson names is gone after the next two half-moves of the same line |
| there after the other move too | What the lesson names is on the board after the other move and its reply as well, so it's no difference between the two moves |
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

## Earlier counts

The columns are the versions of the coach, oldest first. The program no longer counts these faults.

### Tuning

| Fault | At the start | Material over the whole line | What the boards show | The better move's own squares | One reason, in a stated order | Threats that go on winning | Threats on a protected piece | Only real mistakes | Concrete reasons first |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gets: was there before | 41 of 98 | 32 of 81 | 0 of 51 | 0 of 51 | 0 of 35 | 0 of 32 | 0 of 31 | 0 of 31 | 0 of 6 |
| keeps: wasn't there before | 42 of 80 | 35 of 68 | 0 of 18 | 0 of 13 | 0 of 1 | 0 of 1 | 0 of 1 | 0 of 1 | 0 of 2 |
| gone two half-moves later | 10 of 178 | 10 of 149 | 0 of 128 | 0 of 128 | 0 of 76 | 0 of 71 | 0 of 66 | 0 of 66 | 0 of 9 |
| there after the other move too | 41 of 178 | 33 of 149 | 0 of 128 | 0 of 128 | 0 of 76 | 0 of 71 | 0 of 66 | 0 of 66 | 0 of 9 |
| first place was a tie | 95 of 178 | 78 of 149 | 60 of 128 | 58 of 128 | 0 of 76 | 0 of 71 | 0 of 66 | 0 of 66 | 0 of 9 |
| changes at 1 million | 64 of 228 | 59 of 228 | 54 of 228 | 53 of 228 | 43 of 228 | 41 of 228 | 43 of 228 | 43 of 228 | 47 of 228 |

### Check

| Fault | At the start | Material over the whole line | What the boards show | The better move's own squares | One reason, in a stated order | Threats that go on winning | Threats on a protected piece | Only real mistakes | Concrete reasons first |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gets: was there before | 36 of 93 | 29 of 68 | 0 of 40 | 0 of 40 | 0 of 28 | 0 of 26 | 0 of 21 | 0 of 19 | 0 of 2 |
| keeps: wasn't there before | 42 of 90 | 33 of 65 | 0 of 22 | 0 of 17 | 0 of 3 | 0 of 3 | 0 of 3 | 0 of 3 | 0 of 1 |
| gone two half-moves later | 11 of 183 | 7 of 133 | 0 of 113 | 0 of 113 | 0 of 65 | 0 of 63 | 0 of 57 | 0 of 54 | 0 of 5 |
| there after the other move too | 39 of 183 | 29 of 133 | 0 of 113 | 0 of 113 | 0 of 65 | 0 of 63 | 0 of 57 | 0 of 54 | 0 of 5 |
| first place was a tie | 97 of 183 | 67 of 133 | 51 of 113 | 46 of 113 | 0 of 65 | 0 of 63 | 0 of 57 | 0 of 54 | 0 of 5 |
| changes at 1 million | 52 of 198 | 52 of 198 | 51 of 198 | 53 of 198 | 45 of 198 | 44 of 198 | 43 of 198 | 43 of 198 | 43 of 198 |

| | Tuning | Check |
|---|---:|---:|
| Lessons with a positional reason at the start | 110 of 228 | 110 of 198 |
| The same, material over the whole line | 89 of 228 | 81 of 198 |

On the 88 earlier mistakes, 65 lessons were the same at 1 million at the start, 70 with material over the whole line, 70 after the change of words, 70 with the better move judged by its own squares, 75 with one reason in a stated order, and 77 with threats that go on winning.

## Changes

**Material over the whole line.** The coach looked at the first six half-moves for won or lost material and now looks at ten, and it names every move up to the point where the material is won or lost. It calls material the reason only when the other line hasn't the same after as many moves. The check set was counted twice for this change: the first version compared the ends of the two lines, and its lessons changed more often with a longer search.

**What the boards show.** The lesson says "gets" or "keeps" only when that is true, and otherwise "still has" or "gets you". So the first two rows now count only the lessons that still say "gets" or "keeps". A motif counts as lasting only if it is on one of the same squares two half-moves later; before, the same motif anywhere on the board was enough. And it is a reason only if the board after the other move and its reply doesn't have it, on any square. Before, a lesson could say that the better move "takes that away" while the board still showed it.

The check set was counted twice for this change. A review found that last fault in the first version, and it became a row of its own.

**The better move's own squares.** What the better move gets or keeps was chosen by its distance to the played move. It is now chosen by its distance to the better move and the answer to it. This makes the reason fit the move, not steadier: about as many lessons change with a longer search.

**One reason, in a stated order.** A lesson gave up to three reasons: a threat, something the opponent gets and something the better move keeps. It now gives one. A threat comes first, if the very next move would mate or win material. Otherwise the coach takes the first motif in this order:

1. something the move changed, before something that was there already;
2. something that is there at once, before something that needs the reply;
3. the motif with the most squares that the move and the reply touch;
4. the motif that is rarest on [699 positions from real games](../../src/spot64/explanations/motifs/commonness.py).

The order was chosen for what it means: most of the other orders tried on the tuning set gave nearly the same counts.

**Threats that go on winning.** The coach left out a threat that wins a piece at once if the same line wins more later. It now names what the next move wins, as long as the line gives nothing back. On these sets it found eight more threats and lost none.

**Threats on a protected piece.** The coach left out a threat when the capture is taken back at once, so it never named a pawn that attacks a protected knight. It now counts until the trades stop: a knight for a pawn is a threat, an even trade is not. This came from three lessons that were checked by hand; in all three the better move attacked a protected piece. A move that makes such a threat of its own no longer gets a lesson that says it missed one.

The check set was counted twice for this change. A review found that the first version stopped after the answer to the capture, so a trade in between looked like a loss.

**Only real mistakes.** A move got a lesson when it cost 0.4 pawns. It now gets one when the chance to win drops by at least 5 points, on the curve that the review uses, or when a mate is missed or allowed. Two pawns matter in an open game and hardly at all in a won one. In a game that was decided already, the lesson says that instead of calling the move good. The sets hold only moves from open games, so few of their lessons change.

**Concrete reasons first.** Reading lessons by hand showed three things: a theme such as more space can be true and still not be the reason, the coach missed plain attacks, and a wrong reason is worse than none. A lesson without mate or material now looks for its reason in this order:

1. a piece that was under attack before the move, if the better move deals with it and the played one lets it be taken;
2. what the better move threatens, if the played move threatens nothing;
3. what the opponent's reply to the played move threatens, if the reply to the better move threatens nothing or less;
4. a motif, only if it passes every test:
   - it is on the board after the reply, two half-moves later and at the end of the line;
   - it isn't there on either board of the other line;
   - the lesson can name its squares or pieces;
   - the played move doesn't win more than the better one;
   - another move that changes it too takes back at least 70% of the lost chance to win. Without such a move nothing shows that the motif matters.

Otherwise the lesson shows the better move and says that the coach finds no clear reason. Where the reason comes from, in lessons without mate or material:

| Reason | Tuning, before | After | Check, before | After |
|---|---:|---:|---:|---:|
| a piece left under attack | | 1 of 86 | | 0 of 75 |
| what the better move attacks | 15 of 86 | 15 of 86 | 19 of 75 | 18 of 75 |
| what the opponent's reply attacks | | 23 of 86 | | 20 of 75 |
| something on the board | 66 of 86 | 9 of 86 | 54 of 75 | 5 of 75 |
| no clear reason | 5 of 86 | 38 of 86 | 2 of 75 | 32 of 75 |

So nearly half of these lessons now give no reason, and most of the vague ones are gone. The sets were recorded once more for this change, because a lesson now also reads the opponent's threats and eight first moves instead of three. The mistakes are the same.

**Reasons that every good move shares.** 20 lessons were checked one by one with an engine. No strong player has checked them yet. All 20 moves were real mistakes, but only 10 reasons were the real one, and 5 lessons said something untrue. The worst reason was "You could have attacked ...": right in 1 of 7. The better move happened to attack something, and another good move attacked nothing. So:

- **What the played move allows** is a reason only if no good move allows it too. The coach plays the same reply after each good move and looks whether it still threatens the same.
- **What the better move attacks** is a reason only if every good move attacks something, and the attacked piece has to move away, without a capture or a check.
- **What the moved piece did where it stood** is a new reason: it guarded a square, or kept a line closed. So are a check that the opponent blocks with an attack, a capture that works only after the better move, and a threat of mate, which comes before lost material.
- **A motif** has to be made by the move or the reply, and it names a piece and its square. Motifs that weigh one piece against another are gone.
- **A good move** is within 4 points of the best one, each scored by a search of its own. One search that compares eight moves had put some of them up to 8 points too close, and 4 of the 5 untrue lessons called such a move good.
- **An open game** is one where the better move leaves a chance to win from 30% to 90%. The checked lessons that came too late, in a lost game, had 20% to 26%; the next one had 37%. A mate that is missed or allowed always gets a lesson, and so does a move that throws a won game away.
- **A missed win** has to hold against the opponent's other good replies. The lesson names the smallest one.

More lessons say that the coach finds no clear reason: 68 of 200 in the tuning set and 62 of 160 in the check set. Without lost or won material it was 38 of 86 and is 64 of 90, and it was 32 of 75 and is 55 of 76. In about half of those nothing is attacked at all. Lessons change less with a longer search: 47 of 228 before and 38 now, 43 of 198 before and 36 now.

The 20 lessons and three earlier ones became [test cases](../../tests/unit/test_coach_reasons.py). They helped to build this version, so they don't show how good it is. Lessons of the check set were read while it was built too, so its counts are no independent check of this change. The sets were recorded once more, because a lesson reads other lines now. The mistakes are the same.

**Compare the two lines first.** 20 more lessons were checked with an engine, from games that no version had used. All 20 moves were real mistakes, and 17 lessons were true, but only 12 gave the real reason. The rules built from the first 20 had hardly helped on new ones. So the coach now asks simpler questions before it looks for an attack:

- **Which piece took?** If every good move takes the same piece with another one, that is the lesson: "Take with the pawn, not the king."
- **What was protected?** A capture that loses more than it wins, a piece moved to a square where the opponent wins it, and the only guard of a piece that could have been taken are reasons of their own.
- **When?** If the better line plays the same capture one move later, the order was wrong. If the better move attacks a piece and the played line gets to it later, it should have come first.
- **What got away?** The trade put an opposing piece on a better square, or the piece that every good move takes has left.
- **A guard** has to be the one that mattered. The coach puts the piece back and looks whether the opponent's move would fail then. It also sees a guarded square that is empty.
- **An attack** has to be new: the same piece didn't attack the same target before the move. And the move has to be worse than doing nothing, or else the attack isn't what is wrong with it.
- **Lost material** has to be lost after the player's other good answers too. An exchange that is still going on after ten half-moves is read to its end, but a single pawn that late is no proof.
- **Another good move** is offered only if a longer search puts it within 3 points of the best one.

"What the opponent's reply attacks" and "other material" shrank most, because these questions explain the same moves better. The price is more silence: 79 of 200 in the tuning set and 65 of 160 in the check set, from 68 and 62. A lesson that says "take with the queen" gives no reason when nothing on the board shows why.

All 43 checked lessons are test cases now, so they don't show how good this version is. An independent check of 645 recorded lessons on the board found untrue sentences in the first two versions, such as a piece that "got away" and was taken on the next move. They are fixed. The check set was counted after each round of corrections, four times in all, and never to choose between two versions. The sets were recorded once more, because a lesson reads two new kinds of lines. The mistakes are the same.

**Only what the lines prove.** 20 more lessons were checked, by an AI with an engine, and not by a strong player. All the moves but one were real mistakes, but 4 lessons said something untrue, 6 gave the wrong reason and 12 didn't say what the better move has to do with it. So the coach now searches more and says less:

- **The same search for every move.** The best move, the played move and up to two other good moves each get 300,000 positions of their own, and the best score decides. When the cost is within 3 points of the limit for a mistake, both moves are searched again three times as long.
- **Danger that was there before.** The coach also searches the opponent's reply as if the player had made no move. If it wins or attacks the same piece then, the lesson says that the player left the piece in danger, and doesn't blame the move for an attack that came anyway.
- **What the better move does** is read from the line after the better move and the same reply: the reply is stopped, a square stays guarded, the attacked piece has a safe square, or the player wins something back. If nothing of that is found, the reason isn't given.
- **A free piece comes first.** When the better move takes a piece that is worth more than what the played move loses, the lesson is about the missed piece.
- **An attack has to cost something.** Chasing a piece is a reason only if the piece has to go straight back or take a detour, or if something else falls.
- **A better move that looks like a blunder** comes with its defence: what the opponent takes, what the player does then and who is ahead.
- **Which good move?** When several are about as good, the lesson shows the one whose job is easiest to see.
- **No habit, no reason.** A positional motif gives the player nothing to check next time, so it is no longer a reason.

The price is silence again: 107 of 199 in the tuning set and 99 of 162 in the check set, from 79 and 65. The 20 lessons became test cases, and an AI judged further unseen lessons between the rounds of corrections, so there is still no independent check of this version. The sets were recorded once more, because a lesson reads new lines. The mistakes are the same.
