# Weak squares in reviewed group 25

Stockfish’s best line shows a piece using a square that pawns cannot guard in **9 of 40** sampled game families (22.5%). In six lines the piece gives check. In three it newly attacks a rook. The other 31 lines produced no qualifying example. The nine matches establish a use for one square in each line. They do not establish a lasting weakness across several squares of that colour, or that the weak square explains the starting evaluation.

All 40 book notes were read against the proposed theme. One author gives the same checking continuation (43181), 18 describe a different idea or line, and 21 give too little detail to judge the reason. None explicitly identifies the missing pawn guard as the reason. Each comparison identifies the annotated move, including when that move led *into* the starting position.

## How the 40 families were chosen

1. Use the original 56-group assignments. Of 477 group 25 positions, 94 are in the validation or test partition. These partition names come from the game split. The original 56-group fit itself used all partitions.
2. Read all 168 positions in the human review packet, three from each group. Collect every game with a note immediately before or after each reviewed position. The game split maps those games to 138 distinct families. Excluding these families removes 45 of the 94 candidate positions.
3. Require each candidate’s attached games to resolve to one family and the same partition as the assignment. All 94 resolved. Take the lowest registry position ID in each remaining family. This removes nine later positions, leaving 21 validation and 19 test families. Select before reading the lines, explanations or book comments.
4. For duplicate game entries within a family, use the lowest attached game ID. Prefer a note on a move from the sampled position, then the earliest note ID. Otherwise use the note on the move into it. Check the FEN and White-relative score against the fit and replay the entire recorded line in algebraic notation.

The selection reproduced the draft’s 40 IDs, lines, scores, associated notes and nine matches. Four of 21 validation families and five of 19 test families matched. This measures the frequency of this check in the selected group. The sample does not measure how specific the idea is to group 25.

## What counts

Replay the stored single best Stockfish 11 line. In its first 12 half-moves, look for the first entry into the opponent’s half by a knight, bishop, rook or queen belonging to the side favoured by at least half a pawn. After the entry, no enemy pawn may guard that square or be able to guard it by advancing straight ahead on its current file. Even a blocked pawn counts as potential cover if it is on the right file far enough back. Exclude a piece that the opponent can legally capture on the next move.

The entering piece must itself check the king or newly attack a more valuable rook or queen. The attack test skips pieces pinned to their king. An attack on a rook is evidence of pressure. A claim that the rook is won would need the subsequent moves. For another game, follow the piece to its entry square, look for enemy pawns on the neighbouring files, then see what the piece actually attacks.

For a fresh position, pass the results of the [Stockfish 11 assessment](https://github.com/spot64-chess/spot64/issues/187) directly to `find_weak_square(board.fen(), result.line, result.group, result.score_cp_white)`. The returned `line` contains the moves from the starting board through the entry, and `explanation()` describes the position at that entry. The function returns `None` when it has no supported example.

## Reproduce the evaluation

From the repository root, with the annotated chess dataset available locally, run

```sh
uv run python -m benchmarks.factor_calibration.evaluate_weak_squares \
  /mnt/ironwolf/datasets/chess/classic-chess-annotated > /tmp/group-25.json
jq -se 'map(del(.provenance.commit)) | .[0] == .[1]' \
  benchmarks/factor_calibration/weak-square-cases.json /tmp/group-25.json
uv run pytest -q tests/unit/test_weak_squares.py
```

The evaluator checks SHA-256 digests for the assignments, review packet, game split and registry before publishing results. The SQLite digest covers the database image visible in one read transaction, including committed changes in its write-ahead log. The configuration digest covers these inputs, the evaluator and detector source, the book readings and the registry's Stockfish settings and binary digest. Stockfish 11 uses classical evaluation and has no neural network file.

The run records the Git commit and whether the source or benchmarks had uncommitted changes, excluding the output case file. A later checkout records its own commit, so the comparison above checks every other field. To reproduce the file byte for byte, run the evaluator in a clean checkout of the recorded commit and compare its output with the published file.

The [40 recorded cases](weak-square-cases.json) include the family and registry IDs, partition, FEN, side to move, White-relative score in centipawns, whole line in UCI and SAN, entry ply, explanation, source book, attached note and the reason for its comparison. A null entry ply means the rule found no qualifying move. The [book readings](weak-square-book-readings.tsv) are keyed by note ID and joined after selection. The regression test replays all positions without the research dataset or an engine installation.

## The nine matching lines

### 22327 · Williams, Elijah – Wyvill, Marmaduke

Black to move · Stockfish 11, depth 12 · **-1.50** pawns from White’s side

FEN `b2r1r1k/pq5p/1pn1p1p1/2p1PpP1/2P2Pn1/P1BP1NP1/3QB3/3RR1K1 b - - 1 28`

Best line `28...Nd4 29. Bxd4 Rxd4 30. Qc3 Rfd8 31. Qa1 R4d7 32. a4 Ne3 33. Rb1 Qc6 34. Qb2`

| What the line shows | What the book says |
| --- | --- |
| With 32...Ne3, Black’s knight moves from g4 to the dark square e3 and attacks the rook on d1. After that move, no white pawn guards e3, and none can reach a square that guards it just by moving straight ahead. | On **Kg8**, the move **from** this position. “Part of a profound and beautiful combination, which never could be perfected while the K. stood at his R's sq.” [Howard Staunton, The Chess Tournament (1852)](https://archive.org/details/bub_gb__SUCAAAAYAAJ) |

Different idea. Staunton explains why Black moved the king. In the engine line the knight later attacks the rook, which moves to b1.

### 24307 · Staunton, Howard – Cochrane, John

White to move · Stockfish 11, depth 12 · **-2.10** pawns from White’s side

FEN `r5k1/pp4pb/3p1r1p/2p2q1P/3n1N2/3P2Q1/P2B1RP1/5RK1 w - - 1 28`

Best line `28. Qh4 Qg5 29. Qxg5 hxg5 30. Nh3 Rh6 31. Bxg5 Re6 32. Bd2 Bxd3 33. Nf4 Bxf1 34. Nxe6 Nxe6 35. Kxf1`

| What the line shows | What the book says |
| --- | --- |
| With 32...Bxd3, Black’s bishop moves from h7 to the light square d3 and attacks the rook on f1. After that move, no white pawn guards d3, and none can reach a square that guards it just by moving straight ahead. | On **Be3**, the move **from** this position. “If Kt. to Kt.’s 6th, White replies with Kt. to K’s 7th (ch.), and wins at least, a Piece.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Different idea. The note gives a reply to a knight move. In the engine line the bishop takes the rook on f1 one move after attacking it.

### 25260 · Horwitz, Bernhard – Staunton, Howard

White to move · Stockfish 11, depth 12 · **+1.19** pawns from White’s side

FEN `r4rk1/pp1b1ppp/1qnpp3/8/2PNP3/P2P4/1P3QPP/R3NRK1 w - - 1 18`

Best line `18. Nb5 d5 19. Qxb6 axb6 20. cxd5 exd5 21. Nc7 Ra5 22. Nxd5 Be6 23. Nc7 Rd8 24. Nxe6 fxe6`

| What the line shows | What the book says |
| --- | --- |
| With 21. Nc7, White’s knight moves from b5 to the dark square c7 and attacks the rook on a8. After that move, no black pawn guards c7, and none can reach a square that guards it just by moving straight ahead. | On **Nb5**, the move **from** this position. “Very cleverly played, as it wins a Pawn at the least.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Too little to judge. Staunton says Nb5 wins at least a pawn. He gives no reason for the later knight entry on c7.

### 31208 · J. H. Blackburne – T. B. Wilson

Black to move · Stockfish 11, depth 12 · **+3.46** pawns from White’s side

FEN `r2q2kr/p3b1pp/1p3p2/1B2Q3/3p2b1/2N1B3/PPP3PP/3R1RK1 b - - 0 19`

Best line `19...Bxd1 20. Qe6+ Kf8 21. Rxd1 Bc5 22. Bf2 a6 23. Bc4 Qe8 24. Qxe8+ Rxe8 25. Bxd4 Bxd4+ 26. Rxd4 b5 27. Bb3 h6 28. Rd7 Re1+ 29. Kf2`

| What the line shows | What the book says |
| --- | --- |
| With 20. Qe6+, White’s queen moves from e5 to the light square e6 and checks the king on g8. After that move, no black pawn guards e6, and none can reach a square that guards it just by moving straight ahead. | On **Qxe5**, the move **into** this position. “The Manchester Evening News thus described the effect of this stroke: "The onlookers who had been watching the game entirely from Mr. Wilson's point of view, and evidently thought the blindfold player was getting the worst of it, were quite startled by this little bit of Morphy".” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The note records the spectators' surprise at White's previous capture. The check comes after Black's bishop takes the rook on d1.

### 31226 · J. H. Blackburne – F. O. Egger

Black to move · Stockfish 11, depth 12 · **+2.63** pawns from White’s side

FEN `r1b1kb1r/ppp1qppp/3p1n2/4N1B1/2B1P3/1QN5/PP3PPP/R3K2R b KQkq - 0 9`

Best line `9...Qxe5 10. Bxf7+ Kd8 11. Bh4 c6 12. O-O Kc7 13. Bg3`

| What the line shows | What the book says |
| --- | --- |
| With 10. Bxf7+, White’s bishop moves from c4 to the light square f7 and checks the king on e8. After that move, no black pawn guards f7, and none can reach a square that guards it just by moving straight ahead. | On **Qxe5**, the move **from** this position. “Black must lose a Pawn whatever he does.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The note predicts a pawn loss. The bishop takes a pawn on f7 with check, but the author gives no reason involving its pawn guard.

### 31764 · J. H. Blackburne – Mr. Lowe

Black to move · Stockfish 11, depth 12 · **+2.37** pawns from White’s side

FEN `r1q1k2r/pp1n1ppp/2p1n3/8/Q7/B1N1R3/P4PPP/3R2K1 b kq - 2 20`

Best line `20...Qc7 21. Qh4 c5 22. Nb5 Qd8 23. Nd6+ Kf8 24. Qxd8+ Rxd8 25. Nxb7 Ke7 26. Bb2 Nf6 27. Nxd8`

| What the line shows | What the book says |
| --- | --- |
| With 23. Nd6+, White’s knight moves from b5 to the dark square d6 and checks the king on e8. After that move, no black pawn guards d6, and none can reach a square that guards it just by moving straight ahead. | On **b6**, the move **from** this position. “This, of course, is lost time, but it is difficult to suggest a good move for him. P - QR 4 followed by P - QKt 4 might have been tried.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Different idea. The author discusses Black's b6 and suggests a different pawn plan. The knight check occurs after Stockfish's Qc7 instead.

### 34136 · NN – NN

White to move · Stockfish 11, depth 12 · **+1.94** pawns from White’s side

FEN `rnbq1k1r/ppp4p/3n1p2/2bpp1PQ/8/3P3N/PPP2P1P/RNB1KB1R w KQ - 0 10`

Best line `10. Nc3 c6 11. gxf6 Qxf6 12. Bg5 Qf7 13. Bh6+ Ke7 14. Qxe5+ Qe6 15. Qxe6+ Bxe6 16. Nf4 Bb4 17. Nxe6 Kxe6`

| What the line shows | What the book says |
| --- | --- |
| With 13. Bh6+, White’s bishop moves from g5 to the dark square h6 and checks the king on f8. After that move, no black pawn guards h6, and none can reach a square that guards it just by moving straight ahead. | On **gxf6**, the move **into** this position. “If the Black, at his ninth move, instead of taking the doubled pawn, had advanced his king's knight's pawn one square, the White should retire immediately his queen to king's second square, certain of maintaining the given pawn. I say to king's second square, for if the White queen had checked at adversary's king's rook's third square, the Black, by moving his king to its own square, would have forced the queen to move to rook's fourth square to prevent losing her. The losing of the queen is given by Salvio, in the Twentieth Chapter of his Fourth Book in a far more brilliant manner than that given above.” [John Cochrane, A Treatise on the Game of Chess (1822)](https://archive.org/download/atreatiseongame00riogoog/atreatiseongame00riogoog.pdf) |

Different idea. The book examines an alternative to Black's previous pawn capture. Its hypothetical queen check on h6 is a different move from the bishop check in the engine line.

### 35092 · Capablanca, Jose Raul – Schroeder, Alfred

White to move · Stockfish 11, depth 12 · **+1.58** pawns from White’s side

FEN `r3r1k1/5pp1/p3p2p/q1b3N1/Pp2Q3/1P2P3/5PPP/2R1K2R w K - 0 20`

Best line `20. Qh7+ Kf8 21. Ne4 Bb6 22. Qh8+ Ke7 23. Qxg7 Qf5 24. Nd6 Kxd6 25. Qg3+ Ke7 26. Qh4+ Kd6 27. O-O Ke5 28. Qxb4`

| What the line shows | What the book says |
| --- | --- |
| With 20. Qh7+, White’s queen moves from e4 to the light square h7 and checks the king on g8. After that move, no black pawn guards h7, and none can reach a square that guards it just by moving straight ahead. | On **h6**, the move **into** this position. “P — Kt 3 was much better. White would then have played Q — B 3!” [José Raúl Capablanca, My Chess Career (1920)](https://en.wikisource.org/wiki/My_Chess_Career) |

Different idea. Capablanca recommends a different pawn move on the preceding turn and gives White's queen reply. He does not describe the queen entry on h7 in the position shown.

### 43181 · Lipschuetz, Salomon – Weiss, Miksa

Black to move · Stockfish 11, depth 12 · **-2.04** pawns from White’s side

FEN `rnb1k2r/pp3ppp/8/3pP3/1b1P3q/8/P1P1KQPP/R1B2BNR b kq - 4 10`

Best line `10...Qe4+ 11. Kd1 Bc3 12. Bd3 Qg4+ 13. Be2 Qxd4+ 14. Qxd4 Bxd4 15. Rb1 Bb6 16. Kd2 O-O 17. Bb2 Rd8 18. Nf3 Nc6 19. h3 Be6 20. Bd3 Rac8`

| What the line shows | What the book says |
| --- | --- |
| With 10...Qe4+, Black’s queen moves from h4 to the light square e4 and checks the king on e2. After that move, no white pawn guards e4, and none can reach a square that guards it just by moving straight ahead. | On **Qxf2+**, the move **from** this position. “White was nicely caught to lose two Pawns anyhow, and in such a position Black need not have hurried to exchange Queens, and might have well proceeded with 10...Q—K5 ch.; 11 K—Q sq. (or 11 B—K3, 11 Q x BP ch.; 12 K—B3, 12 Q—K5 ch.; 13 K—K2, 13 Kt—B3, with a fine attack), 11...B—B6; 12 K—Kt sq., 12 B x P, with a much more easily won game than he obtained in actual play.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Same continuation. Steinitz gives the queen check on e4 as an alternative to exchanging queens and continues with Kd1 and Bc3, as Stockfish does. He describes the attack without attributing it to the pawn guard.

## The 31 lines without a match

### 3981 · Alekhine, Alexander – Vajda, Arpad

White to move · Stockfish 11, depth 12 · **+1.46** pawns from White’s side

FEN `r1r2nk1/3q2p1/1p2pp1p/pb1p4/3P1N2/Q1R1P1NP/PP3PP1/2R3K1 w - - 0 23`

Best line `23. Rxc8 Rxc8 24. Rxc8 Qxc8 25. Qd6 Bd7 26. Qxb6 Qc1+ 27. Nf1 Qa1`

| What the line shows | What the book says |
| --- | --- |
| The rooks enter c8, but Black takes each one immediately. The exchanges on c8 do not give White a piece that can stay there on the next turn. | On **a5**, the move **into** this position. “It is curious that this plausible move leads to the inevitable loss of the game. 22. ....P—K 4 would also be bad, because of 23. Kt×P!, etc. On the other hand, 22. ....R×R; 23. Q×R, B—R 3!, or 23. R×R, P—K 4, would have yielded Black a satisfactory defence, temporarily at least.” [Alexander Alekhine, My Best Games of Chess 1908–1923 (1927)](https://archive.org/details/mybestgamesofche0000alex_f6z2) |

Different idea. Alekhine gives alternatives to the previous pawn move and shows how Black could defend.

### 7349 · Zukertort, Johannes Hermann – Blackburne, Joseph Henry

White to move · Stockfish 11, depth 12 · **+1.46** pawns from White’s side

FEN `2r3k1/pbr1q2p/1p2pnp1/3p4/3P1P2/1P1BR3/PB1Q2PP/5RK1 w - - 0 23`

Best line `23. f5 Ne4 24. Bxe4 dxe4 25. f6 Qf7 26. Rc3 Rxc3 27. Bxc3 a5 28. Rf2`

| What the line shows | What the book says |
| --- | --- |
| White pushes the f-pawn twice. The pawn’s advance is visible in the line, but it supplies no qualifying entry by a knight, bishop, rook or queen. | On **f5**, the move **from** this position. “The commencement of a very great and admirable combination. (Steinitz.)” [Emanuel Lasker, Manual of Chess (1927)](https://archive.org/details/bwb_S0-CIH-670) |

Too little to judge. The book calls f5 the start of a combination. It names no target square.

### 30660 · J. H. Blackburne – Mr. Chamier

Black to move · Stockfish 11, depth 12 · **+2.09** pawns from White’s side

FEN `r4rk1/pp1nbqpp/2p1bn2/3p2B1/3P3Q/2NBNR2/PPP3PP/5RK1 b - - 3 16`

Best line `16...h6 17. Bxh6 Qh5 18. Qxh5 Nxh5 19. Bf5 Bxf5 20. Nxf5 Rf7 21. Bc1 Ndf6 22. Re1 Re8 23. Bg5 Bf8 24. Rxe8 Nxe8`

| What the line shows | What the book says |
| --- | --- |
| White’s bishop takes on h6, but from there it neither gives check nor newly attacks a heavier piece. The recorded line goes on to exchange queens. | On **g6**, the move **from** this position. “Weakening, but he could do no better.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The book calls g6 weakening without naming a square. Stockfish starts with h6.

<details><summary>Other 28 lines without a match, with all attached book notes</summary>

### 5571 · NN – NN

Black to move · Stockfish 11, depth 12 · **-1.18** pawns from White’s side

FEN `r4brk/p1qb1p1p/2p1p1p1/2npP3/3N1P2/2N1B1RQ/PPP3PP/R5K1 b - - 7 17`

Best line `17...Na6 18. Rb1 Rg7 19. Bf2 c5 20. Nf3 Nb4 21. Ng5`

| What the line shows | What the book says |
| --- | --- |
| After 20...Nb4 the black knight attacks the pawns on a2 and c2. Either pawn would guard b4 from the third rank. | On **Nb7**, the move **from** this position. “(k) Serving two purposes. Bardeleben suggests instead Kt—K 5. Is it good?” [David A. Mitchell, Mitchell’s Guide to the Game of Chess (1920)](https://archive.org/details/mitchellsguideto00lask) |

Too little to judge. The author says Nb7 serves two purposes but names neither.

### 10640 · Marshall, Frank James – Rubinstein, Akiba

White to move · Stockfish 11, depth 12 · **+1.20** pawns from White’s side

FEN `3r1rk1/pp3pp1/4b2p/q2N4/8/3Q2P1/Pb2PPBP/1R3RK1 w - - 2 18`

Best line `18. Rfd1 Be5 19. Rxb7 Kh8 20. f4 Rb8 21. Rxb8 Bxb8 22. e4 Rc8 23. Qd2 Qc5+ 24. Kh1`

| What the line shows | What the book says |
| --- | --- |
| After 19.Rxb7 the white rook attacks two pawns, on a7 and f7. Its next capture on b8 is answered by 21...Bxb8. | On **Rad8**, the move **into** this position. “To play B xKt here would leave Bishops of opposite colours and would have given Black drawing chances.” [Frank J. Marshall and J. C. H. Macbeth, Chess Step by Step (1924)](https://archive.org/details/chessstepbystep0000mars) |

Different idea. The note says an exchange would leave opposite-coloured bishops and give Black drawing chances.

### 11347 · Marshall, Frank James – Chigorin, Mikhail Ivanovich

White to move · Stockfish 11, depth 12 · **+1.52** pawns from White’s side

FEN `4rn1r/pp3kpp/1qpb1p2/3p1b2/3P3N/2PB2N1/PP2QPPP/1R3RK1 w - - 3 15`

Best line `15. Ngxf5 Bxh2+ 16. Kxh2 Qc7+ 17. g3 Rxe2 18. Bxe2 Ne6 19. Ne3 Ra8 20. Nf3 g6 21. Bd3 Re8`

| What the line shows | What the book says |
| --- | --- |
| After 15.Ngxf5 the knight attacks Black's bishop on d6. Black still has a pawn on g7 that could guard f5 from g6. | On **Nhxf5**, the move **from** this position. “Black on the previous move should have played BxKt first before offering exchanges.” [Frank J. Marshall, Marshall’s Chess “Swindles” (1914)](https://pdfcoffee.com/frank-j-marshall-marshallx27s-chess-swindles-pdf-free.html) |

Different idea. The author explains the order in which Black should have exchanged pieces on the previous move.

### 12942 · Harrwitz, Daniel – Anderssen, Adolf

Black to move · Stockfish 11, depth 12 · **-1.85** pawns from White’s side

FEN `r4k2/ppp4p/4br2/3p1n1B/5qQ1/8/PPP2N1P/4R1KR b - - 3 27`

Best line `27...Qxf2+ 28. Kxf2 Nh6+ 29. Kg3 Nxg4 30. Bxg4 Bxg4 31. Kxg4 Kf7 32. Rhf1 Rg8+ 33. Kh3 h6 34. Rc1 Ke7 35. Rxf6 Kxf6`

| What the line shows | What the book says |
| --- | --- |
| Black's queen gives check on f2, but White's king takes it on the next move. | On **Qd6**, the move **from** this position. “The best reply.” [Henry Edward Bird, Chess Masterpieces (1875)](https://books.google.com/books?id=iTYCAAAAQAAJ) |

Too little to judge. The author calls Qd6 best without giving a reason.

### 13429 · Harrwitz, Daniel – Morphy, Paul

White to move · Stockfish 11, depth 12 · **+1.11** pawns from White’s side

FEN `r4rk1/pb4pp/np1p2q1/2p2p2/2P2P1b/2NBP1N1/PP1Q2PP/4RRK1 w - - 4 16`

Best line `16. e4 Bxg3 17. hxg3 Qxg3 18. Re3 Qh4 19. exf5 Qf6 20. Be4 Qd4 21. Qxd4 cxd4 22. Bxb7 dxe3 23. Bxa6`

| What the line shows | What the book says |
| --- | --- |
| White advances the e-pawn to e4 and later captures on f5 with it. White's bishop reaches b7 only after the first twelve half-moves. | On **Nd5**, the move **from** this position. “Surely P. to K. 4 would be much stronger.” [Henry Edward Bird, Chess Masterpieces (1875)](https://books.google.com/books?id=iTYCAAAAQAAJ) |

Too little to judge. The author prefers the pawn move e4, which also begins the engine line, without saying why.

### 14455 · Loewenthal, Johann Jacob – Brien/Wormald,

White to move · Stockfish 11, depth 12 · **+2.19** pawns from White’s side

FEN `r3kb1r/1pp2ppp/p1p1bq2/2n1N2Q/8/8/PPPP1PPP/RNB1R1K1 w kq - 3 10`

Best line `10. d4 g6 11. Qe2 Nd7 12. Nxd7 Kxd7 13. Nd2 Bd6 14. Nf3 h6 15. c4`

| What the line shows | What the book says |
| --- | --- |
| White's knight takes on d7 and Black's king immediately takes it back. | On **Qf6**, the move **into** this position. “Not good, P. to K. Kt. 3 was necessary.” [Henry Edward Bird, The Chess Openings (1880)](https://archive.org/details/chessopenings00bird) |

Too little to judge. The author recommends a pawn move instead of Qf6 without explaining what it would guard.

### 15838 · Schiffers, Emanuel Stepanovich – Gunsberg, Isidor

Black to move · Stockfish 11, depth 12 · **+1.76** pawns from White’s side

FEN `r2qkb1r/1bp1nppp/p2p4/1p6/4P3/1BN2Q2/PPP2PPP/R1B1K2R b KQkq - 3 10`

Best line `10...d5 11. exd5 Qd7 12. a4 b4 13. Ne4 Qf5 14. Qxf5 Nxf5 15. Bf4 Nd6`

| What the line shows | What the book says |
| --- | --- |
| White's queen takes Black's queen on f5. Black's knight immediately takes the white queen. | On **Qf3**, the move **into** this position. “This and the next few moves of the Queen does not advance White's game. Q to R 5, followed by P to B 4 or K R to K sq according to Black's move, would have been a stronger line of play.” [Horace F. Cheshire, The Hastings Chess Tournament 1895 (1896)](https://archive.org/details/cu31924029919820) |

Different idea. The author says White lost time with the queen and suggests a different plan for the queen and rook or pawn.

### 18996 · Owen, John – Morphy, Paul

Black to move · Stockfish 11, depth 12 · **-1.91** pawns from White’s side

FEN `r3qrk1/pp1bn1p1/2n1p2p/2bpP3/6Q1/2PB1N2/P4PPP/RNB2RK1 b - - 5 13`

Best line `13...Rxf3 14. Qxf3 Nxe5 15. Qg3 Nxd3 16. Qxd3 Bb5 17. Qh3 Bxf1 18. Qxe6+ Qf7 19. Qxf7+ Kxf7 20. Kxf1 Ke6 21. Ba3 Kd6 22. Ke2 Rf8`

| What the line shows | What the book says |
| --- | --- |
| Black's rook takes on f3, where White's queen takes it. Later the black knight takes on d3, where the same queen takes the knight. | On **Rxf3**, the move **from** this position. “Bold and good.” [Howard Staunton, Chess Praxis (1860)](https://archive.org/details/chesspraxisasup00staugoog) |

Too little to judge. The book praises the rook capture without giving a reason.

### 20386 · Greenaway and Medley – Brien, T. A. Worrell and NN

Black to move · Stockfish 11, depth 12 · **+1.68** pawns from White’s side

FEN `3r1r1k/pp2q1pn/7p/n1pBpp2/P3P3/B2PP1QP/2P3P1/R4RK1 b - - 1 20`

Best line `20...fxe4 21. Bxe4 Nf6 22. Bg6 b6 23. Bb2 Nc6 24. Rf5 Qd7 25. Bxe5 Ne7 26. Bxf6 Rxf6 27. Rxf6 gxf6`

| What the line shows | What the book says |
| --- | --- |
| White's bishop reaches g6 on move 22. It gives no check and gains no new attack on a rook or queen there. | On **fxe4**, the move **from** this position. “Variation—<br>20. K. Kt. to K. B’s 3rd.<br>21. K. R. takes K. B’s P. 21. K. Kt. takes K’s B.<br>22. K. R. takes K’s R. (ch.) 22. Q. takes K’s R.<br>23. K. P. takes K’s Kt. 23. R. takes P.<br>24. P. to K’s 4th. 24. R. to Q’s 5th.<br>25. Q. takes K’s P. 25. R. takes Q. R’s P.<br>26. B. to K. B’s sq.<br>With the advantage.” [Howard Staunton, Chess Praxis (1860)](https://archive.org/details/chesspraxisasup00staugoog) |

Too little to judge. The book gives a variation and an assessment without identifying what makes a square weak.

### 21735 · Macdonnell – Wisker

White to move · Stockfish 11, depth 12 · **+0.92** pawns from White’s side

FEN `r1bkr3/1ppp1ppp/p1n4n/5q2/P3N3/2N3P1/1PP1BP1P/1R1Q1RK1 w - - 7 15`

Best line `15. Bf3 d6 16. Bg2 Bd7 17. Re1 Kc8 18. Nd5 Kb8 19. Qd2 Qh5 20. Nec3 Re5 21. Nf4`

| What the line shows | What the book says |
| --- | --- |
| When White's knight reaches d5, Black still has a c7-pawn that could guard d5 from c6. | On **Bd3**, the move **from** this position. “This Bishop ought to have been played to K. B's 3rd.” [Howard Staunton, Chess: Theory and Practice (1876)](https://archive.org/details/chesstheorypract00stau) |

Too little to judge. The book recommends Bf3, the first engine move, without explaining the bishop's purpose there.

### 22410 · Williams, Elijah – Staunton, Howard

Black to move · Stockfish 11, depth 12 · **-3.30** pawns from White’s side

FEN `5bk1/p1p2pp1/2p1q1P1/4pNR1/4n3/PrN2Q2/2r2P2/4B1RK b - - 0 27`

Best line `27...Nxg5 28. Rxg5 fxg6 29. Ne3 Rc1 30. Rg1 Rcxc3 31. Bxc3 Rxc3 32. Qg4 Qxg4 33. Nxg4 e4 34. Kg2 Rxa3 35. Re1 g5 36. Rxe4`

| What the line shows | What the book says |
| --- | --- |
| Black's rook reaches c1. When it takes on c3 on the following move, White's bishop takes it back. | On **hxg6**, the move **into** this position. “He would have done better by taking the Kt., ex. gr.— 27. Q. takes Kt. 27. B. takes Kt. 28. R. takes B. (best.) 28. R. takes Kt. 29. B. takes R. And Black's advantage is not so evident as in the text.” [Howard Staunton, The Chess Tournament (1852)](https://archive.org/details/bub_gb__SUCAAAAYAAJ) |

Different idea. The author compares captures and gives a series of exchanges in which Black's advantage is less clear.

### 24052 · Popert – Staunton, Howard

Black to move · Stockfish 11, depth 12 · **-1.76** pawns from White’s side

FEN `r3r1k1/ppp2pp1/2b3qp/4p3/4nPPQ/2BB3P/PPP5/4RRK1 b - - 1 24`

Best line `24...exf4 25. Rxf4 Qg5 26. Qxg5 Nxg5 27. Rxe8+ Rxe8 28. Kh2 Re3 29. Bf1 f6 30. h4 Nf3+ 31. Kg3 Nd2+ 32. Kf2 Nxf1 33. Kxf1`

| What the line shows | What the book says |
| --- | --- |
| From e3 Black's rook attacks the bishop on d3 and the pawn on h3. Neither is worth more than the rook. | On **Rde1**, the move **into** this position. “No advantage could have accrued from attacking the Q. with the K. B. P., either now or on the following move, as White might immediately have challenged an exchange of Queens at his K. Kt.’s 4th.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Different idea. The note explains how White could offer a queen exchange in answer to a pawn attack.

### 24439 · Staunton, Howard – Cochrane, John

White to move · Stockfish 11, depth 12 · **+1.29** pawns from White’s side

FEN `r1b2rk1/p2p2qp/1p1b2p1/3Pp1B1/3pB1Q1/3P4/PP3PPP/2R2RK1 w - - 0 17`

Best line `17. Qh3 Ba6 18. Bh6 Qf7 19. Bxf8 Rxf8 20. Rb1 Bb7 21. b4 Kg7 22. Rb2 h5 23. a3`

| What the line shows | What the book says |
| --- | --- |
| White's bishop reaches h6, then captures on f8. Black's rook immediately takes the bishop on f8. | On **f4**, the move **from** this position. “A great point for Black as it opens his game, and allows every Piece to have a share in the contest.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Different idea. The author credits the pawn move with opening lines so that all the pieces can play.

### 26952 · Staunton – B. Greville

White to move · Stockfish 11, depth 12 · **-1.08** pawns from White’s side

FEN `r2q1r2/1pp1nkpp/p1nb4/4pp2/Q7/P1N1P3/1P1P2PP/R1B1KB1R w KQ - 0 13`

Best line `13. Qc4+ Kf6 14. Qh4+ Ke6 15. Be2 h6 16. O-O Kd7 17. d3 Kc8 18. Bd2 Kb8 19. Rac1`

| What the line shows | What the book says |
| --- | --- |
| White's queen gives two checks. Stockfish favours Black on the starting board, and Black's replies to those checks are king moves. | On **Kxf7**, the move **into** this position. “By taking with the Rook, he would have lost it in exchange for a Bishop.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Different idea. The author compares recaptures on f7. Taking with the rook would cost it for a bishop.

### 27254 · Staunton, Howard – NN

White to move · Stockfish 11, depth 12 · **-1.69** pawns from White’s side

FEN `rn1q1rk1/ppp1n1pp/3b4/4p1B1/3pPp2/3P2NP/PPP1B1P1/R2QK2R w KQ - 0 11`

Best line `11. Nf5 Qd7 12. Nxd6 Qxd6 13. c3 Nec6 14. Qb3+ Kh8 15. O-O Nd7 16. Qd5 h6 17. Bh4 Nc5 18. Rac1`

| What the line shows | What the book says |
| --- | --- |
| White's knight lands on d6 and Black's queen takes it from Black's own half of the board. | On **Nf5**, the move **from** this position. “The opening of this game has many points of interest and novelty, and appears to have been played with great care by both parties.” [Howard Staunton, The Chess-Player’s Companion (1849)](https://archive.org/details/chessplayerscom02staugoog) |

Too little to judge. The note praises both players' handling of the opening without naming a square or a threat.

### 29430 · J. H. Blackburne – Mr. De Vere

Black to move · Stockfish 11, depth 12 · **+1.08** pawns from White’s side

FEN `r4rk1/1pp2ppp/1bb5/6P1/p3PB1P/P1PP4/qP1NQ3/2KR3R b - - 0 20`

Best line `20...Bd7 21. Kc2 f5 22. Ra1 Qe6 23. Raf1 fxe4 24. Qxe4 Ra5 25. Qxe6+ Bxe6 26. h5 Rb5`

| What the line shows | What the book says |
| --- | --- |
| White's queen takes on e6 with check, and Black's bishop immediately takes the queen. | On **Ba5**, the move **from** this position. “An attacking move that needs attention.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The author calls Ba5 an attacking move without identifying its target.

### 29578 · J. H. Blackburne – Mr. Puller

Black to move · Stockfish 11, depth 12 · **+1.16** pawns from White’s side

FEN `r4rk1/ppp1nppp/2npbq2/8/4PP2/2NBB3/PP1Q2PP/R4RK1 b - - 6 12`

Best line `12...a6 13. Be2 h6 14. Nd5 Bxd5 15. exd5 Na7 16. g4 Qh4 17. f5 c5 18. dxc6 Naxc6 19. Qxd6`

| What the line shows | What the book says |
| --- | --- |
| White's knight reaches d5. Black's bishop takes it on the next move. | On **Nd4**, the move **from** this position. “This is a useless move, although a Pawn ahead his game is difficult. P - KR 3 was as good as anything else.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The author calls Nd4 useless and suggests a pawn move without explaining the reason.

### 29693 · J. H. Blackburne – Dr. Ballard

Black to move · Stockfish 11, depth 12 · **+1.91** pawns from White’s side

FEN `r1b2rk1/pp2nnb1/2pp2p1/q4pP1/3NPP2/2NB4/PPPQ4/R3K1BR b KQ - 4 17`

Best line `17...fxe4 18. Bxe4 Re8 19. O-O-O c5 20. Ndb5 Nf5 21. Qh2 Rxe4 22. Nxe4 Qxb5 23. Nf6+ Bxf6`

| What the line shows | What the book says |
| --- | --- |
| White's knight checks from f6, where Black's bishop immediately takes it. | On **Nh8**, the move **from** this position. “Hoping that his King may steal over to the Queen's side.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Different idea. The author explains the knight retreat as an attempt to let the king reach the queenside.

### 30118 · J. H. Blackburne – Sheriff Spens

Black to move · Stockfish 11, depth 12 · **+1.29** pawns from White’s side

FEN `rn2k2r/ppp1nppp/3b4/3P4/2PP1p1q/5B2/PP4PP/RNBQ1K1R b kq - 0 9`

Best line `9...b6 10. b4 Nf5 11. c5 Ng3+ 12. Kg1 Nxh1 13. cxd6 cxd6 14. Kxh1 O-O 15. Nc3 Nd7 16. Ne4 Rae8 17. Bd2`

| What the line shows | What the book says |
| --- | --- |
| Black's knight gives check on g3 and later takes on h1. White, the side Stockfish favours here, pushes pawns and moves the king during those exchanges. | On **Nf5**, the move **from** this position. “The beginning of a combination which proves unsound.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The author calls the combination unsound without giving the refutation.

### 31337 · H. E. Bird – J. H. Blackburne

White to move · Stockfish 11, depth 12 · **-1.97** pawns from White’s side

FEN `1r3r1k/p1p3p1/7p/5b1q/3P1b1B/1PP1nN2/PQ2P1PP/2R1KB1R w K - 4 20`

Best line `20. c4 Be4 21. Bf2 Ng4 22. Bg1 Bg6 23. Rc3 Rbe8 24. Kd1 Qf5 25. g3 Be3 26. Rxe3 Nxe3+ 27. Bxe3 Rxe3`

| What the line shows | What the book says |
| --- | --- |
| After 20...Be4 Black's bishop attacks a knight on f3. That target is neither a rook nor a queen. | On **Ne3**, the move **into** this position. “Much better than winning the exchange.” [J. H. Blackburne, Mr. Blackburne’s Games at Chess (1899)](https://dokumen.pub/blackburnes-chess-games-9780486238579-0486238571.html) |

Too little to judge. The author prefers Ne3 to winning the exchange without identifying what the knight achieves.

### 32752 · Owen, John – Morphy, Paul

White to move · Stockfish 11, depth 12 · **+1.91** pawns from White’s side

FEN `r3kbnr/pp1b3p/1qn1p1p1/3pP3/2pP4/2PBBN2/PP3PPP/RN1Q1RK1 w kq - 0 9`

Best line `9. Bxc4 Qxb2 10. Nbd2 dxc4 11. Ne4 Qb5 12. Rb1 Qd5`

| What the line shows | What the book says |
| --- | --- |
| White's bishop takes on c4. White also puts a knight on e4 and a rook on b1. All three squares are on White's own half of the board. | On **c4**, the move **into** this position. “Far better than at once capturing the Kt's P., in which case White would have played Q. to B's 2nd, and Black could not have taken the Rook without endangering his Queen.” [J. Löwenthal, Morphy's Games of Chess (1860)](https://archive.org/details/morphysgamesofch00morpiala) |

Different idea. The note compares c4 with taking a pawn. It explains how a rook capture in that variation would endanger Black's queen.

### 33225 · Morphy, Paul – Journoud, Paul

White to move · Stockfish 11, depth 12 · **+1.89** pawns from White’s side

FEN `r3qkr1/pp4p1/2npb2p/3Np1B1/4P3/1Q6/PP3PPP/R4RK1 w - - 0 14`

Best line `14. f4 Rh8 15. Bh4 Kg8 16. f5 Nd4 17. Qxb7 Rb8 18. Qe7 Bxd5 19. exd5 Qxe7 20. Bxe7 Rxb2 21. Bxd6`

| What the line shows | What the book says |
| --- | --- |
| After 17.Qxb7 White's queen attacks the rook on a8. The queen gives no check, and the rook is worth less than the queen. | On **f4**, the move **from** this position. “Charmingly played.” [J. Löwenthal, Morphy's Games of Chess (1860)](https://archive.org/details/morphysgamesofch00morpiala) |

Too little to judge. The author praises f4 without explaining the move.

### 34696 · Capablanca, Jose Raul – Janowski, Dawid Markelowicz

Black to move · Stockfish 11, depth 12 · **-1.07** pawns from White’s side

FEN `6k1/4qppp/1p1bb3/pP1pn3/N2Nn3/PQ2P3/1B2BPPP/6K1 b - - 2 23`

Best line `23...Nc4 24. g3 Nxb2 25. Nxb2 Bxa3 26. f3 Bxb2 27. Qxb2 Ng5 28. Qb3 h6 29. Kf2 f6`

| What the line shows | What the book says |
| --- | --- |
| Black's knight takes on b2 and is taken by White's knight. When Black's bishop later takes on b2, White's queen takes it. | On **Bb2**, the move **into** this position. “Perhaps either P — B 3 or Kt × B, followed by P — B 3, would have held the game, but, at any rate, Black had an advantage.” [José Raúl Capablanca, My Chess Career (1920)](https://en.wikisource.org/wiki/My_Chess_Career) |

Too little to judge. The author suggests two defensive tries and assesses Black's advantage without explaining a weak square.

### 37907 · Chigorin, Mikhail Ivanovich – Judd, Max

White to move · Stockfish 11, depth 12 · **+1.26** pawns from White’s side

FEN `3rk2r/1pbbqppp/p1pp1n2/4pPB1/1P2P3/2NP1N2/1PP1Q1PP/R4R1K w k - 1 15`

Best line `15. Qf2 O-O 16. Qh4 Ra8 17. Ne2 a5 18. Bxf6 Qxf6 19. Qxf6 gxf6 20. bxa5 Rxa5 21. Rxa5 Bxa5`

| What the line shows | What the book says |
| --- | --- |
| White's bishop takes on f6 and Black's queen takes it. White's queen then takes on f6 and Black's g-pawn takes the queen. | On **Rd8**, the move **into** this position. “We think that Black would have been safer, nevertheless, with his King by O—O—O than on the other wing, where he is driven to take shelter subsequently. His Rook is also an obstruction now for his QB, which subsequently has to be posted at Q sq.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Different idea. The author weighs king safety after castling and the rook blocking its own bishop.

### 38486 · Burille, Constant Ferdinand – Bird, Henry Edward

Black to move · Stockfish 11, depth 12 · **-2.31** pawns from White’s side

FEN `2r2rk1/pb1p2pp/1p2p1n1/5pn1/2PP3q/PP1B1PN1/1B4PP/2Q1RRK1 b - - 2 18`

Best line `18...Nf4 19. Qc2 Nxd3 20. Qxd3 f4 21. Ne4 Bxe4 22. Rxe4 Rf6 23. Bc1 Nxe4 24. fxe4 Rf7`

| What the line shows | What the book says |
| --- | --- |
| Black's knight takes on d3 and White's queen takes it back immediately. | On **Ng3**, the move **into** this position. “An error which is severely punished. B—B3, followed by B—Q2, was the right play.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Too little to judge. The author calls Ng3 a mistake and gives a bishop manoeuvre without saying how Ng3 is punished.

### 39493 · Gunsberg, Isidor – Judd, Max

Black to move · Stockfish 11, depth 12 · **+1.02** pawns from White’s side

FEN `1rbqrnk1/p3bppp/2p1p3/2P3N1/1p1PN2P/1B2Q3/PP3PP1/2KR3R b - - 0 19`

Best line `19...Qc7 20. Qf3 f6 21. Nh3 a5 22. Nf4 Ra8 23. Ba4 Ra6 24. Kb1 h6 25. Qh5 Qxf4 26. Qxe8`

| What the line shows | What the book says |
| --- | --- |
| When White's queen reaches h5, Black still has the g7-pawn, which could guard h5 from g6. | On **c5**, the move **into** this position. “Black's pieces are now much blocked, but, in our opinion, the advance in the text weakened too much the QP for the ending, and we would have preferred P—KB4, followed by P—KKt4, which eventually reserved the option for White of effecting a breach in the Q centre by P—Q5, after removing K—Kt sq.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Different idea. The author weighs the weakness of the queen's pawn in an ending against the chance of a later pawn break.

### 41955 · Mason, James – Pollock, William Henry Kraus

White to move · Stockfish 11, depth 12 · **-2.06** pawns from White’s side

FEN `2br2k1/2p1qpp1/p2r1n1p/2b1p3/2n1P1PB/PpPB1N1P/1P2QP2/3RKN1R w K - 3 20`

Best line `20. Ne3 Bxe3 21. fxe3 Qd7 22. Nd4 Nxe3 23. Qxe3 exd4 24. cxd4 Rxd4 25. Bxf6`

| What the line shows | What the book says |
| --- | --- |
| Black's bishop takes on e3 and White takes back with a pawn. When Black's knight later takes on e3, White takes back with the queen. | On **Nd4**, the move **from** this position. “There was hardly anything better, bad as this is.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Too little to judge. The author says White had little choice without explaining what makes Nd4 bad.

### 42742 · Chigorin, Mikhail Ivanovich – Pollock, William Henry Kraus

White to move · Stockfish 11, depth 12 · **-1.65** pawns from White’s side

FEN `8/pp1q2kp/1bp2pn1/3prP1Q/3P4/1NN4P/P1b3P1/4BRK1 w - - 1 28`

Best line `28. Na4 Rxf5 29. Rxf5 Qxf5 30. Qxf5 Bxf5 31. Nxb6 axb6 32. Bg3 Bb1 33. a3 Be4 34. Bc7 b5 35. Kf2`

| What the line shows | What the book says |
| --- | --- |
| Black's bishop reaches b1 and attacks the a2-pawn. From e4 it attacks the g2-pawn. Neither move gives check or newly attacks a rook or queen. | On **Re5**, the move **into** this position. “An excellent move which, by attacking the KBP once more, compels White to shut his Queen out of play by the advance of the KtP.” [William Steinitz, The Book of the Sixth American Chess Congress (1891)](https://archive.org/details/booksixthameric00steigoog) |

Different idea. The book says the renewed attack on the bishop's pawn forces a pawn advance that shuts White's queen out of play. The engine line starts with a knight move instead.

</details>
