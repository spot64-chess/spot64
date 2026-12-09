# Tactics in the coaching groups (#228)

Groups 1, 12 and 24 now try three tactical readings when their own reading finds nothing. The archived motif map lists these tactics among each group's recurring evidence: knight forks, removed defenders and discovered checks for group 12, pawn forks for group 24, and discovered checks for group 1. The other 53 groups are unchanged.

| Reading | What the displayed line must show | Gained positions |
| --- | --- | ---: |
| Double attack | One move attacks two pieces (or the king and a piece). The same piece takes one of them on its next move. From then to the 12th ply, the favoured side keeps a gain of at least two points of material. | 214 |
| Defence that works | The side the engine does not favour makes a non-capturing double attack, and a piece that is not one of the targets takes the attacker at once. The next ply does not take back on that square. | 17 |
| Loose piece | The favoured side takes a piece that has no defender and that no piece can take back. From then to the 12th ply, it keeps a gain of at least two points. The sentence is true on the shown board, or it names the move after which it is true; the piece stays undefended from that board to the capture. If that move took the last defender away, the text says how. A piece that has just made a capture is excluded, because taking it back is an exchange. | 359 |
| Discovered check | A piece moves out of the way, and the piece behind it gives check. After the reply, the moved piece takes a piece, and the gain of at least two points stays to the 12th ply. The text says "must answer" only when one reply is legal. | 28 |

Material uses pawn 1, knight 3, bishop 3, rook 5, queen 9. Every gain counts from the board the player sees and from the ply before the tactic, so an earlier trade in the line is not a won piece. Every reading words only the moves up to the cited ply. The engine score still decides which side is favoured. The text only states piece moves and captures from the line.

## Results

[`group-line-coverage-228-r2.json`](group-line-coverage-228-r2.json) is the unchanged evaluator (`evaluate_group_lines.py`) run at commit `5771a31` with a clean tree, after the PR #289 review. Its inputs, Stockfish 11 configuration and binary digest (`4d3ae69a…`) are identical to the [original replay](group-line-coverage.json). Both the original replay and the first #228 replay ([`group-line-coverage-228.json`](group-line-coverage-228.json), 2,307 matches at `8357e2c`) stay as they were recorded.

| | Positions | Before | After | Gained | Lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| All positions | 29,885 | 1,629 | 2,247 | 618 | 0 |
| Separate game families | 4,237 | 219 | 327 | 108 | 0 |

In the separate families, matches cover 242 families against 160 before, still across 27 groups. The tactics are found in group 12 (17 → 119 of 432), group 24 (4 → 9 of 106) and group 1 (1 → 2 of 95).

Against the first #228 replay, the review fixes remove 60 explanations: gains that net less than two points from the shown board, and defences that the next ply takes back. Of the 28 discovered checks that remain, 25 say "answers" and 3, with one legal reply, say "must answer". Of the 359 loose pieces, 165 are undefended on the shown board, 69 name the move after which they are ("After …,"), and 125 name how the last defender went.

<details><summary>Counts for all 56 groups</summary>

| Group | Positions | Before | After | Gained | Lost | Separate families: positions | Before | After | Gained | Lost |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 828 | 2 | 2 | 0 | 0 | 110 | 0 | 0 | 0 | 0 |
| 1 | 633 | 7 | 11 | 4 | 0 | 95 | 1 | 2 | 1 | 0 |
| 2 | 114 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| 3 | 20 | 9 | 9 | 0 | 0 | 1 | 1 | 1 | 0 | 0 |
| 4 | 25 | 1 | 1 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| 5 | 1,094 | 3 | 3 | 0 | 0 | 125 | 0 | 0 | 0 | 0 |
| 6 | 6 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 7 | 36 | 1 | 1 | 0 | 0 | 4 | 0 | 0 | 0 | 0 |
| 8 | 170 | 7 | 7 | 0 | 0 | 19 | 1 | 1 | 0 | 0 |
| 9 | 192 | 6 | 6 | 0 | 0 | 14 | 0 | 0 | 0 | 0 |
| 10 | 574 | 4 | 4 | 0 | 0 | 77 | 2 | 2 | 0 | 0 |
| 11 | 22 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 12 | 2,691 | 112 | 699 | 587 | 0 | 432 | 17 | 119 | 102 | 0 |
| 13 | 119 | 13 | 13 | 0 | 0 | 12 | 1 | 1 | 0 | 0 |
| 14 | 40 | 3 | 3 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 15 | 74 | 7 | 7 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| 16 | 106 | 8 | 8 | 0 | 0 | 14 | 1 | 1 | 0 | 0 |
| 17 | 2,956 | 14 | 14 | 0 | 0 | 486 | 3 | 3 | 0 | 0 |
| 18 | 29 | 9 | 9 | 0 | 0 | 4 | 2 | 2 | 0 | 0 |
| 19 | 161 | 7 | 7 | 0 | 0 | 26 | 0 | 0 | 0 | 0 |
| 20 | 15 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 21 | 36 | 2 | 2 | 0 | 0 | 3 | 0 | 0 | 0 | 0 |
| 22 | 829 | 30 | 30 | 0 | 0 | 116 | 3 | 3 | 0 | 0 |
| 23 | 1,627 | 579 | 579 | 0 | 0 | 266 | 82 | 82 | 0 | 0 |
| 24 | 724 | 29 | 56 | 27 | 0 | 106 | 4 | 9 | 5 | 0 |
| 25 | 477 | 72 | 72 | 0 | 0 | 49 | 9 | 9 | 0 | 0 |
| 26 | 586 | 30 | 30 | 0 | 0 | 70 | 2 | 2 | 0 | 0 |
| 27 | 300 | 4 | 4 | 0 | 0 | 43 | 0 | 0 | 0 | 0 |
| 28 | 29 | 3 | 3 | 0 | 0 | 3 | 2 | 2 | 0 | 0 |
| 29 | 963 | 89 | 89 | 0 | 0 | 148 | 17 | 17 | 0 | 0 |
| 30 | 142 | 2 | 2 | 0 | 0 | 16 | 0 | 0 | 0 | 0 |
| 31 | 2,735 | 103 | 103 | 0 | 0 | 376 | 11 | 11 | 0 | 0 |
| 32 | 13 | 2 | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 33 | 212 | 14 | 14 | 0 | 0 | 28 | 2 | 2 | 0 | 0 |
| 34 | 52 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 35 | 42 | 2 | 2 | 0 | 0 | 7 | 0 | 0 | 0 | 0 |
| 36 | 8 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 37 | 22 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 38 | 90 | 1 | 1 | 0 | 0 | 16 | 0 | 0 | 0 | 0 |
| 39 | 1,991 | 4 | 4 | 0 | 0 | 291 | 0 | 0 | 0 | 0 |
| 40 | 19 | 2 | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 41 | 22 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| 42 | 26 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 43 | 149 | 2 | 2 | 0 | 0 | 23 | 0 | 0 | 0 | 0 |
| 44 | 112 | 6 | 6 | 0 | 0 | 12 | 1 | 1 | 0 | 0 |
| 45 | 369 | 35 | 35 | 0 | 0 | 49 | 5 | 5 | 0 | 0 |
| 46 | 899 | 216 | 216 | 0 | 0 | 85 | 21 | 21 | 0 | 0 |
| 47 | 725 | 13 | 13 | 0 | 0 | 125 | 5 | 5 | 0 | 0 |
| 48 | 1,596 | 59 | 59 | 0 | 0 | 268 | 14 | 14 | 0 | 0 |
| 49 | 53 | 5 | 5 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| 50 | 538 | 18 | 18 | 0 | 0 | 55 | 2 | 2 | 0 | 0 |
| 51 | 942 | 19 | 19 | 0 | 0 | 157 | 1 | 1 | 0 | 0 |
| 52 | 45 | 1 | 1 | 0 | 0 | 6 | 0 | 0 | 0 | 0 |
| 53 | 2,246 | 7 | 7 | 0 | 0 | 280 | 0 | 0 | 0 | 0 |
| 54 | 675 | 20 | 20 | 0 | 0 | 115 | 4 | 4 | 0 | 0 |
| 55 | 686 | 34 | 34 | 0 | 0 | 91 | 5 | 5 | 0 | 0 |
| **All** | **29,885** | **1,629** | **2,247** | **618** | **0** | **4,237** | **219** | **327** | **108** | **0** |

</details>

## Examples

[`group-tactic-cases.json`](group-tactic-cases.json) records each board, score, full line, cited moves, book notes and explanation. Live Stockfish 11 assigns each case to the same group, and its own line keeps the reading.

| Game | Group | White's score | Explanation |
| --- | ---: | ---: | --- |
| Alekhine–Fahrni, Mannheim 1914 | 12 | +9.05 | 22. Nf7+ puts White’s knight on f7, where it attacks the king and the queen on h6. 22...Kc7 moves the king, and the knight takes the queen with 23. Nxh6. |
| Greco (1620), Hoffmann's edition | 12 | −9.31 | 15...Ne2+ puts Black’s knight on e2, where it attacks the king and the queen on c3. 16. Kh1 moves the king, and the knight takes the queen with 16...Nxc3. White takes back with 17. Nxc3. |
| Kennedy–Staunton, *The Chess-player’s Companion* | 1 | −3.20 | 20...Nxd1+ takes the queen on d1 and moves Black’s knight out of the way, so the bishop on e3 gives check. White answers the check with 21. Bxe3, and the knight takes the bishop on e3 with 21...Nxe3. |
| Weiss–Gossip, New York 1889 | 12 | +5.64 | 25...Rab8 takes Black’s rook away from guarding the bishop on a7. From then on, the bishop has no defender. White takes it with 27. Qxa7, and no black piece can take back on a7. |
| Forgács–Cohn, St Petersburg 1909 (the idea fails) | 12 | +5.17 | 25...Be4 puts Black’s bishop on e4, where it attacks the rook on d3 and the queen on g6. White takes the bishop at once with 26. Nxe4, before it can take anything. |

The book notes agree with the lines. Alekhine marks 21. Nd6 as "forcing the win of the Queen". Hoffmann gives 15...Ne2+ "and wins Q." Steinitz gives 25...Rab8 26. Qxb8 Qxe4 27. Qxa7, the engine's own line.

## Reproduce

```sh
uv run python -m benchmarks.factor_calibration.evaluate_group_lines "$DATASET" > /tmp/after.json
jq -s '.[0].groups == .[1].groups' benchmarks/factor_calibration/group-line-coverage-228-r2.json /tmp/after.json
uv run python -m benchmarks.factor_calibration.tactic_cases "$DATASET" > /tmp/cases.json
SPOT64_COACH_STOCKFISH_PATH=/path/to/stockfish11 uv run pytest -q tests/unit/test_group_tactics.py
```

The replay reads the archived lines and starts no engine. It ran under a thermal guard that pauses its process group at 55 °C (CPU or GPU) and resumes it at or below 40 °C (CPU) and 30 °C (GPU); neither run paused.
