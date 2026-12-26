# Positional motifs

115 positional motifs in nine families, by Sydney Lewis. The rules in `motif_rules.py` find each one on a board and read its name from these tables, so keep the numbers and the table layout.

The numbers identify ideas. They carry no weight, and several motifs can apply at once: a rook on the seventh rank (16) can also cut off the king (25) or hold an entry square (29).

A motif says what is on the board for one side, on named squares. It doesn't say who is better. A bishop pair can work on both wings, be shut in by a locked centre, or be outweighed by a missing pawn.

## A. Piece placement and superiority

| No. | Motif | Question for the position |
|---:|---|---|
| 1 | Bishop pair | Which diagonals can the two bishops use together? |
| 2 | Good bishop against bad bishop | Whose pawns restrict their own bishop, and what targets can the other bishop reach? |
| 3 | Knight against bad bishop | Can the knight attack pawns fixed on the bishop’s colour? |
| 4 | Bishop against an inferior knight | Can the bishop act on both wings while the knight lacks a useful post? |
| 5 | Bishop superiority on two wings | Which distant tasks can the bishop perform without changing wings? |
| 6 | Knight superiority in a closed position | Which routes remain open to the knight when the diagonals are shut? |
| 7 | Permanent knight outpost | Can a pawn evict it or a useful piece exchange it? |
| 8 | Temporary knight outpost with tactical consequences | What does the knight threaten before it can be driven away? |
| 9 | Blockading knight | Which pawn does it stop, and what else can it do from the blockade square? |
| 10 | Centralised knight | Which of its contacts influence play on either wing? |
| 11 | Unchallenged bishop on a long diagonal | What lies on the diagonal and who can contest it? |
| 12 | Unopposed fianchettoed bishop | What changed when the opposing bishop of that colour disappeared? |
| 13 | Dominant queen position | How many targets can the queen reach without being chased? |
| 14 | Superior worst-placed piece | Which side’s least useful piece still has a job? |
| 15 | Opponent’s misplaced or trapped piece | What useful route back into play is available? |

## B. Rooks and major pieces

| No. | Motif | Question for the position |
|---:|---|---|
| 16 | Rook on the seventh rank | Which pawns, entry squares or king routes does it control? |
| 17 | Two rooks on the seventh rank | Can the rooks support each other and confine the king? |
| 18 | Rook on the eighth rank | Does it tie down back-rank defenders or disrupt communication? |
| 19 | Control of an open file | Where can the rook enter? |
| 20 | Control of a semi-open file | Can the remaining enemy pawn be attacked or bypassed? |
| 21 | Doubled rooks | Does the rear rook support penetration or only defend the front rook? |
| 22 | Tripled major pieces | Which target bears the pressure and can the front piece move? |
| 23 | Control of the only open file | Can the opponent challenge it or create a second file? |
| 24 | Rook behind a passed pawn | Whose passer is it, and what happens to the rook’s scope as the pawn advances? |
| 25 | Rook cutting off the opposing king | Which route to the critical wing is denied? |
| 26 | Active rook versus passive rook | Which rook can change targets while the other must defend? |
| 27 | Rook lift with lateral influence | What can the rook reach along its new rank? |
| 28 | Rook behind enemy pawns | Which weaknesses can it attack from the rear? |
| 29 | Rook controlling an invasion square | Which other piece can use that square? |
| 30 | Coordinated queen and rook battery | What line do they share and which piece should lead? |

## C. Squares and colour complexes

| No. | Motif | Question for the position |
|---:|---|---|
| 31 | Permanent weak square | Which pawn can no longer challenge an invader? |
| 32 | Weak dark-square complex | Which linked dark squares can be entered and held? |
| 33 | Weak light-square complex | Which linked light squares can be entered and held? |
| 34 | Unchallengeable invasion square | Which piece can reach it, and why can it stay? |
| 35 | Control of key central squares | Which routes or pawn advances does that control permit? |
| 36 | Control of squares around the enemy king | Which attacking pieces can use them? |
| 37 | Control of promotion squares | Which piece can hold or contest the final square? |
| 38 | Control of the opponent’s natural development squares | Which piece has to take a slower route? |
| 39 | Control of squares in front of weak pawns | Can a piece occupy the square and prevent a freeing advance? |
| 40 | Overprotection of a strategically important square | Which defender is free for another duty because the point has spare support? |

## D. Pawn structure

| No. | Motif | Question for the position |
|---:|---|---|
| 41 | Fewer pawn islands | How many independent groups need protection? |
| 42 | Healthier pawn structure | Which side can improve its pieces without leaving permanent pawn targets? |
| 43 | Opponent’s isolated pawn | Can the pawn advance or will a piece have to defend it? |
| 44 | Opponent’s backward pawn | Who controls its advance square and the file behind it? |
| 45 | Opponent’s weak doubled pawns | Can the pawns move, exchange or support a neighbouring file? |
| 46 | Opponent’s weak hanging pawns | Can either pawn advance without leaving a hole? |
| 47 | Mobile hanging pawns | Which advance would open a useful line or create a passer? |
| 48 | Dynamic isolated queen’s pawn | What central break, outpost or open line compensates for isolation? |
| 49 | Protected passed pawn | Which pawn protects it and can the support be undermined? |
| 50 | Outside passed pawn | How far can it draw the defending king from the other wing? |
| 51 | Connected passed pawns | Can they advance together without losing mutual support? |
| 52 | Advanced passed pawn | Who controls the squares still ahead? |
| 53 | Blockaded enemy passed pawn | Can the blockader be driven away or exchanged? |
| 54 | Mobile pawn majority | Can the extra pawn produce a passer? |
| 55 | Distant pawn majority | How far is the opposing king from the majority? |
| 56 | Qualitative pawn majority | Which side can create a passer despite equal pawn numbers on that wing? |
| 57 | Effective pawn chain | What space does the chain secure and where does it point? |
| 58 | Vulnerable base of an opposing pawn chain | Can the base be attacked faster than it can be reinforced? |
| 59 | Fixed pawn weakness | Why can the pawn no longer escape by advancing or exchanging? |
| 60 | Pawn breakthrough potential | Which pawn contacts could leave a clear route to promotion? |

## E. Space and restriction

| No. | Motif | Question for the position |
|---:|---|---|
| 61 | Central space advantage | Which pieces can manoeuvre behind the centre? |
| 62 | Kingside space advantage | Who has room to bring another piece to the kingside? |
| 63 | Queenside space advantage | Which files or entry squares does the extra space secure? |
| 64 | Maróczy Bind | How effectively do the c4 and e4 pawns restrain the freeing ...d5 break? |
| 65 | Restriction of an opposing pawn majority | What keeps the extra pawn from creating a passer? |
| 66 | Prevention of a freeing pawn break | Which square or alignment makes the break difficult? |
| 67 | Domination of a minor piece | Who controls its useful destinations? |
| 68 | Opposing pieces obstructing one another | Which piece blocks the route or line of another? |
| 69 | Opposing army confined to its first two ranks | Where could the confined side emerge? |
| 70 | Superior manoeuvring room | Which side can regroup without disturbing its pawn cover? |

## F. Coordination and interaction

| No. | Motif | Question for the position |
|---:|---|---|
| 71 | Mutually supporting pieces | Can they still operate independently when needed? |
| 72 | Convergence of several pieces on one target | Can the defenders match the pressure without conceding elsewhere? |
| 73 | Queen and bishop battery | What stands on the diagonal and can it be shut? |
| 74 | Long-range X-ray pressure | Which blocker separates the attacker and target? |
| 75 | Opponent’s overloaded defender | Which two duties compete for that piece? |
| 76 | Opponent’s pieces tied to defensive duties | What would be left undefended if they moved? |
| 77 | Opponent’s mutually dependent pieces | Does moving either expose the other? |
| 78 | Local numerical superiority | Which pieces can actually join the fight in that area? |
| 79 | Superior ability to transfer pieces between wings | Which rank, file or diagonal provides the shorter route? |
| 80 | Opponent’s disconnected army | Which group cannot assist the other in time? |

## G. King safety

| No. | Motif | Question for the position |
|---:|---|---|
| 81 | Superior pawn shelter | Which shelter has fewer points of contact for an enemy pawn break? |
| 82 | Exposed opposing king | Can attacking pieces reach the king before it finds cover? |
| 83 | Open file leading to the opposing king | Which heavy pieces can use the file? |
| 84 | Open diagonal leading to the opposing king | What can still interpose on the diagonal? |
| 85 | Missing key defensive bishop | Which squares near the king have lost their natural defender? |
| 86 | Restricted king escape squares | Which exits are occupied by friendly pieces and which are covered by the opponent? |
| 87 | Local superiority of attackers over defenders | Which defenders can reach the king’s sector? |
| 88 | Vulnerable back rank | What prevents the king escaping and ties down a heavy piece? |
| 89 | Opponent unable to castle safely | Are castling rights intact, and which route or shelter is compromised? |
| 90 | Advanced pawn wedge near the opposing king | Which defenders or escape squares does it displace? |

## H. Development, time and initiative

| No. | Motif | Question for the position |
|---:|---|---|
| 91 | Lead in development | How many pieces can contribute immediately on each side? |
| 92 | Initiative | Which side is making threats that demand replies? |
| 93 | Superior mobilisation | Which developed pieces can actually reach the critical area? |
| 94 | Opponent’s loss of tempi | What useful work did the other side complete during the delay? |
| 95 | Ability to open the centre advantageously | Whose pieces and king are better placed for the opening of lines? |
| 96 | Available pawn breaks | Which side can change the structure on favourable terms? |
| 97 | Superior counterplay | Where can an active threat compete with the opponent’s plan? |
| 98 | Opponent’s lack of counterplay | What prevents a break, invasion or useful exchange? |
| 99 | Ability to create threats with tempo | Can a piece improve its position while forcing a reply? |
| 100 | Greater flexibility of plans | How many useful plans remain available without making a commitment? |

## I. Strategic and endgame advantages

| No. | Motif | Question for the position |
|---:|---|---|
| 101 | Active king | Which pawns or entry squares can it reach safely? |
| 102 | Opposition | Which king must yield a square when it is that side’s turn? |
| 103 | Access to key squares | Which route allows penetration or supports promotion? |
| 104 | Superior pawn race | Which pawn arrives first after accounting for the move and checks? |
| 105 | Reserve pawn tempi | Who can wait without changing a critical king position? |
| 106 | Zugzwang potential | Whose remaining legal moves surrender something essential? |
| 107 | Two independent weaknesses | Can one defender cover both targets? |
| 108 | Ability to create a second weakness | Where can pressure shift while the first target ties down the defence? |
| 109 | Favourable exchanges available | Which exchange preserves our advantage or removes the opponent’s best piece? |
| 110 | Favourable transition into an ending | Which advantage survives the removal of major pieces? |
| 111 | Positional compensation for a pawn | What activity, lines or lasting weaknesses offset the missing pawn? |
| 112 | Positional compensation for the exchange | Can the minor piece and supporting structure limit the opposing rook? |
| 113 | Positional compensation for a piece | Which durable threats, pawns or restrictions offset the piece? |
| 114 | Initiative with opposite-coloured bishops | Where can the attacking bishop act without a counterpart? |
| 115 | Defensive fortress | What prevents entry, a pawn break or a useful sacrifice? |
