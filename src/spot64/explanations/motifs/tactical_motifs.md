# Tactical motifs

128 tactical motifs in 11 families, by Sydney Lewis. The rules in `tactic_rules.py` and `tactic_mates.py` find each one in a line of moves and read its name from these tables, so keep the numbers and the table layout. The T sets these numbers apart from the [positional motifs](positional_motifs.md).

Several motifs can fit one event: a pawn fork is both T005 and T007. Each is tied to the move that decides it. Some show on a single board, such as a smothered mate. Others need the line, such as a square cleared by one move and used by a later one. A line shows what can happen; that something is forced needs a check of the other replies.

## A. Loose pieces and multiple threats

| No. | Motif | Question for the position |
|---:|---|---|
| T001 | Hanging piece | Can the attacker take the piece without a sufficient reply? |
| T002 | Insufficient defence | Which attacker remains after all sound recaptures? |
| T003 | Counting exchanges | How does the order of captures change the material left on the square? |
| T004 | Double attack | What two threats arise together, and can one move meet both? |
| T005 | Fork | Which two or more targets does the same piece attack from its new square? |
| T006 | Royal fork | Can the king escape the check while saving the queen? |
| T007 | Pawn fork | Which pawn advance or capture attacks two pieces? |
| T008 | Double attack on squares | Which two entry or promotion squares are threatened at once? |
| T009 | Mate threat and material threat | What material must be left behind to prevent mate? |
| T010 | Trapped piece | Which retreat, capture or counterattack could still save the piece? |
| T011 | Domination | Can one piece cover every useful destination of another before attacking it? |
| T012 | Desperado | What can a doomed piece take or force before it falls? |

## B. Pins and line attacks

| No. | Motif | Question for the position |
|---:|---|---|
| T013 | Absolute pin | Which move off the line would expose the king to check? |
| T014 | Relative pin | What valuable target or critical square would moving the screen expose? |
| T015 | Cross-pin | Which two lines impose different obligations on the same piece? |
| T016 | Exploiting a pin | Which capture, advance or invasion works because the pinned unit cannot reply effectively? |
| T017 | Breaking a pin | Can a counterattack, interposition or king move restore the pinned piece’s freedom? |
| T018 | Skewer | If the more valuable front target moves, what becomes vulnerable behind it? |
| T019 | X-ray attack | Which enemy unit screens the more distant target from a slider? |
| T020 | X-ray defence | Which recapture becomes possible once the intervening unit moves? |
| T021 | Discovered attack | Which move uncovers a different piece’s attack, and on what target? |
| T022 | Discovered check | Which piece opens the line, and which stationary piece checks? |
| T023 | Double check | Which two pieces check together, and what king moves remain? |
| T024 | Windmill | Can repeated discoveries reset the checking position while taking material? |
| T025 | Collinear move | How does sliding along the line without capturing the opposing slider change the threats? |

## C. Defenders and clearance

| No. | Motif | Question for the position |
|---:|---|---|
| T026 | Capture of a defender | After the defender is taken, which target can be captured or invaded? |
| T027 | Deflection | What duty does the responding piece abandon when it is drawn away? |
| T028 | Attraction | Why is the opponent more vulnerable on the square it is drawn to? |
| T029 | Overloading | Which two obligations cannot be met together by the same defender? |
| T030 | Interference | Which defensive line is cut by placing a unit between two enemy pieces? |
| T031 | Mutual interference | How do two enemy defenders obstruct one another on the same critical square? |
| T032 | Self-block | Which reply puts an enemy piece on a square needed by its own king or another piece? |
| T033 | Blocking a retreat | Which escape route does the attacker close before trapping the target? |
| T034 | Square clearance | Which piece uses the vacated square, and what does it accomplish there? |
| T035 | Line clearance | Which later move uses the opened rank, file or diagonal? |
| T036 | Opening a file or diagonal by capture | Which pawn or piece disappears, and which attacker can then enter? |
| T037 | Removing the guard by pinning | What is left effectively undefended even though its guard is still present? |

## D. Move order and forcing play

| No. | Motif | Question for the position |
|---:|---|---|
| T038 | Intermediate move (zwischenzug) | Which expected recapture can wait while a stronger threat is made? |
| T039 | Intermediate check | Which reply to the check improves the eventual recapture? |
| T040 | Countercheck | How does meeting a check with another check reverse the initiative? |
| T041 | Double threat of mate | Which two mating continuations must the defender stop? |
| T042 | Quiet move | Which threat becomes decisive after a move without check, capture or immediate material attack? |
| T043 | Waiting move | Which useful reply is the opponent denied by delaying the main idea? |
| T044 | Move with tempo | Which improvement comes with a threat the opponent has to answer? |
| T045 | Retreat with a threat | What new target or line appears when the piece withdraws? |
| T046 | Inverting the move order | Which defence works against the obvious first move but fails if the moves are reversed? |
| T047 | Forcing a recapture | Which recapturing piece or pawn must be induced onto the square? |
| T048 | Choice of recapture | How does choosing another recapturer change the next tactic? |
| T049 | Cross-check by interposition | Which blocking piece simultaneously gives check on another line? |

## E. Sacrifices and attacks on the king

| No. | Motif | Question for the position |
|---:|---|---|
| T050 | Sacrifice | What is offered and what changes if the opponent accepts or declines? |
| T051 | Exchange sacrifice | What does giving up a rook for a minor piece enable immediately? |
| T052 | Queen sacrifice | What forcing resource survives the loss of the queen? |
| T053 | Sacrifice to open the king shelter | Which cover pawn is removed and what line becomes usable? |
| T054 | Greek gift | After the bishop offer on h7 or h2, which defenders and king routes decide the attack? |
| T055 | Double bishop sacrifice | What is left of the king shelter after the second bishop is offered? |
| T056 | Attack on f2 or f7 | Why does the defence of the f-pawn fail in this position? |
| T057 | Exposed king | What concrete check or entry exploits the lack of cover? |
| T058 | Kingside attack | Which attacker breaks through around the king on the kingside? |
| T059 | Queenside attack | Which attacker breaks through around the king on the queenside? |
| T060 | King hunt | Which forced king moves carry it farther from its defenders? |
| T061 | Preventing castling | Which check, capture or threatened transit square keeps the king in the centre? |

## F. Pawns and promotion

| No. | Motif | Question for the position |
|---:|---|---|
| T062 | Advanced pawn | What concrete threat does the advanced pawn create now? |
| T063 | Pawn breakthrough | Which pawn exchanges or offers leave a clear route for another pawn? |
| T064 | Passed pawn as a decoy | Which duty must a piece abandon to stop promotion? |
| T065 | Promotion with check | Does the check gain the tempo needed to stop the other side’s plan? |
| T066 | Promotion by capture | Which defender or obstacle disappears on the promotion square? |
| T067 | Knight underpromotion | Which check, fork or mating square requires the knight’s move? |
| T068 | Rook underpromotion | Which square must the promoted piece leave unattacked on a diagonal to avoid stalemate or another drawback? |
| T069 | Bishop underpromotion | Which rank or file must remain uncontrolled while the diagonal is needed? |
| T070 | Promotion race | Which pawn promotes first after checks, captures and the side to move are accounted for? |
| T071 | Stopping promotion by sacrifice | What must be given up, and can the remaining position be held? |
| T072 | En passant clearance | Which line opens when the moving pawn and the captured pawn leave different squares? |
| T073 | En passant as the only defence | What threat can be met only during this one-move capture window? |

## G. Defensive tactics

| No. | Motif | Question for the position |
|---:|---|---|
| T074 | Defensive move | What immediate threat is stopped, and which alternatives fail? |
| T075 | Interposition | Which piece blocks the line of attack without conceding a decisive follow-up? |
| T076 | Counterattack | Can a stronger threat make the opponent abandon the original attack? |
| T077 | Returning material | Which threat disappears if part of the material advantage is given back? |
| T078 | Eliminating the attacker | Does exchanging the key attacker end the combination? |
| T079 | Evacuation | Can moving the threatened target remove the point of the combination? |
| T080 | Flight square (luft) | Which newly available king square refutes the mating threat? |
| T081 | Declining a sacrifice | Why does refusing the offered material leave the attacker short of a resource? |
| T082 | Defensive sacrifice | Which immediate loss is prevented by giving up material? |
| T083 | Defence by simplification | Which forced exchange removes enough attacking force to hold? |
| T084 | Poisoned capture | What reply punishes taking material that looks available? |
| T085 | Tactical stalemate trap | Which tempting capture would leave the other side with no legal move and no check? |

## H. Draws and endgame tactics

| No. | Motif | Question for the position |
|---:|---|---|
| T086 | Stalemate | Is the side to move out of check with no legal move? |
| T087 | Perpetual check | Can the defender keep checking against every relevant attempt to escape? |
| T088 | Perpetual pursuit | Can repeated attacks on a piece force repetition without continuous checks? |
| T089 | Threefold repetition | Has the same position occurred three times with the same turn and legal possibilities? |
| T090 | Zugzwang | Which result would passing preserve that every legal move gives up? |
| T091 | Reciprocal zugzwang | Does changing only the side to move reverse who is at a disadvantage? |
| T092 | Triangulation | Which route returns to the same arrangement while handing over the move? |
| T093 | Shouldering | Which king route denies the opposing king the shortest path to its target? |
| T094 | Réti manoeuvre | How can a king approach two objectives until the opponent must concede one? |
| T095 | Rook checks from the flank | Does the checking distance let the rook keep the king away from the passer? |
| T096 | Building a bridge | Which interposition shelters the king from checks so the pawn can promote? |
| T097 | Fortress breakthrough | Which forced exchange or sacrifice creates an entry into an apparently sealed position? |

## I. Mating combinations and special checks

| No. | Motif | Question for the position |
|---:|---|---|
| T098 | Philidor’s legacy | Does a knight discovery or double check set up a queen offer that forces the defender to smother its own king? |
| T099 | Légal’s mate | When the knight breaks a relative pin and the opponent takes the queen, how do the minor pieces give mate? |
| T100 | Back-rank deflection | Which defender must be tempted away before a heavy piece can mate on the last rank? |
| T101 | Mating net | Which apparently available king route has a forcing answer at every exit? |
| T102 | Castling with check | How does the rook’s arrival by castling force the next reply? |

## J. Rook and minor-piece mates

| No. | Motif | Question for the position |
|---:|---|---|
| T103 | Back-rank mate | Which friendly units confine the king to its home rank as the heavy piece checks? |
| T104 | Anastasia’s mate | Which two exits does the knight take from the edge king, and which friendly unit blocks the gap? |
| T105 | Arabian mate | How does the knight guard the mating rook and cover the corner king’s remaining exit? |
| T106 | Hook mate | Which pawn protects the knight, which in turn protects the mating rook? |
| T107 | Vuković mate | Which third unit protects the mating rook while the knight shuts off the king’s exits? |
| T108 | Corner mate | Which rank or file is cut off by the heavy piece when the knight checks the corner king? |
| T109 | Pillsbury’s mate | Which flight square does the bishop deny as the rook checks along the file? |
| T110 | Morphy’s mate | Which escape route does the rook cut off while the bishop gives mate? |
| T111 | Opera mate | Which bishop protects the rook giving mate on the back rank? |
| T112 | Blind swine mate | How do two rooks confine the king in the last two ranks and close the final exit? |
| T113 | Ladder mate | How do the heavy pieces alternate cutting off a rank or file and driving the king to the edge? |
| T114 | Smothered mate | Is every on-board neighbour of the knight-checked king occupied by a friendly unit? |
| T115 | Suffocation mate | Which escape squares does a bishop take away for the mating knight? |
| T116 | Boden’s mate | Which crossing bishop diagonals and friendly obstructions seal the king in? |
| T117 | Double bishop mate | How do bishops on neighbouring parallel diagonals cover the king and its exits? |
| T118 | Two knights mate | Which exits does the second knight remove, and what else prevents escape? |
| T119 | Blackburne’s mate | How do the two bishops and knight divide the check and control of the flight squares? |

## K. Queen and pawn mates

| No. | Motif | Question for the position |
|---:|---|---|
| T120 | Balestra mate | Which escape squares does the queen take away while the bishop gives mate? |
| T121 | Dovetail mate | When a protected queen checks diagonally from next to the king, which two friendly units block the remaining exits? |
| T122 | Swallow’s tail mate | When a protected queen checks straight from next to the king, which two rear diagonal exits are occupied? |
| T123 | Epaulette mate | Which pieces occupy the two flights on opposite sides of the king across the checking line? |
| T124 | Kill box mate | Which flights does the rook or queen cover as its partner gives mate from the opposite corner of a three-by-three box? |
| T125 | Triangle mate | How do the queen and rook form a triangle with the king across a single gap? |
| T126 | Damiano’s mate | How does a pawn on g6 support the queen on h7, or the equivalent reflected pattern? |
| T127 | Lolli’s mate | How does a pawn on f6 protect the mating queen on g7, or the equivalent reflected pattern? |
| T128 | Pawn mate | Which opposing exits are covered or occupied when the pawn itself delivers checkmate? |
