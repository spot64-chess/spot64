"""The words of a coach lesson. Every sentence a player can read comes from this file.

Each positional motif has two parts: what one side has ("a knight on d5 that no pawn can drive
away") and why that matters. The rules decide which motif is on the board (`motif_rules.py`);
these words must not claim more than its rule checks.

Between braces stands a fact from the board, seen from the side that has the motif:

- `{K} {Q} {R} {B} {N} {P}`: the squares of its own pieces of that kind, and in small letters
  the squares of the other side's;
- `{mine}`, `{theirs}`: its own pieces and the other side's, such as "knight on d5";
- `{empty}`, `{all}`: the empty squares, and all squares;
- `{my}`, `{their}`, `{they}`, `{them}`, `{they have}`: "your" and "Black's", or the reverse.

A part between square brackets is left out when a fact in it is missing or too long to read.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Literal

import chess

# A piece with its square: "knight on f3".
NAMED = re.compile(r"\b(king|queen|rook|bishop|knight|pawn) on [a-h][1-8]\b")
MOST_SQUARES = 3  # more squares than this in one sentence are too many to read

MOTIFS: dict[int, tuple[str, str]] = {
    1: ("the pair of bishops", "Together two bishops cover squares of both colours."),
    5: (
        "a bishop[ on {B}] that reaches both sides of the board",
        "It can attack on one side and defend on the other.",
    ),
    6: (
        "a knight[ on {N}] that suits this blocked position",
        "Blocked pawns stop a bishop, but a knight jumps over them.",
    ),
    7: (
        "a knight[ on {N}] that no pawn can drive away",
        "A pawn protects it, so it can stay there.",
    ),
    8: (
        "a knight[ on {N}] that attacks a piece at once",
        "A pawn can still chase it away, so it has to act soon.",
    ),
    9: (
        "a knight[ on {N}] right in front of {their} pawn[ on {p}]",
        "The pawn can't move while the knight stands there.",
    ),
    10: ("a knight in the centre[ on {N}]", "From there it reaches both sides of the board."),
    11: (
        "a bishop[ on {B}] that has a long diagonal to itself",
        "{They have} no bishop that could stand against it.",
    ),
    12: (
        "a bishop on the long diagonal[ on {B}] that can't be traded for a bishop",
        "{They have} no bishop on squares of that colour.",
    ),
    13: ("a strong queen[ on {Q}]", "It is safe there and has several targets."),
    14: ("the more active pieces", "{Their} {theirs} can hardly move."),
    15: (
        "an attack on a piece that can't get away",
        "{Their} {theirs} can't go to a safe square.",
    ),
    16: (
        "a rook[ on {R}] deep in {their} position",
        "From there it can attack pawns from the side and shut in the king.",
    ),
    17: (
        "two rooks deep in {their} position",
        "Together they can take pawns and threaten mate.",
    ),
    18: (
        "a rook[ on {R}] on {their} back row",
        "From there it can attack pieces and pawns from behind.",
    ),
    19: ("a rook[ on {R}] on a file without pawns", "No pawn blocks its way forward."),
    20: (
        "a rook[ on {R}] with an open road to {their} pawns",
        "None of {my} own pawns stands in front of it.",
    ),
    21: ("two rooks on the same file", "They protect each other, so the front one is safe."),
    22: (
        "the queen and both rooks on one line",
        "They protect each other and all push the same way.",
    ),
    23: (
        "the only file without pawns",
        "{My} rook[ on {R}] controls it, and {they have} no rook on it.",
    ),
    24: (
        "a rook[ on {R}] behind a passed pawn",
        "The rook gets more room with every step of the pawn.",
    ),
    25: (
        "a rook[ on {R}] that keeps {their} king away",
        "The king can't cross the rook's line.",
    ),
    26: (
        "the more active rook[ on {R}]",
        "{Their} rook[ on {r}] can hardly move.",
    ),
    27: (
        "a rook[ on {R}] that can move along its row",
        "It stands in front of its own pawns and can join an attack quickly.",
    ),
    28: ("a rook[ on {R}] behind {their} pawns", "It attacks the pawn[ on {p}] from behind."),
    29: (
        "a rook[ on {R}] that guards a way in[ on {empty}]",
        "Another piece can go to that square and is protected there.",
    ),
    30: ("the queen and a rook on one line", "They protect each other and push the same way."),
    31: (
        "a hole in {their} position[ on {empty}]",
        "{Their} pawns can't guard that square any more, so a piece can settle there.",
    ),
    32: (
        "the dark squares in {their} position[ on {empty}]",
        "{Their} pawns can't guard them any more.",
    ),
    33: (
        "the light squares in {their} position[ on {empty}]",
        "{Their} pawns can't guard them any more.",
    ),
    34: (
        "a way into {their} position[ on {empty}]",
        "At least two pieces reach that square, and nothing guards it.",
    ),
    35: ("control of the centre", "Pieces in the centre reach every part of the board."),
    36: (
        "control of the squares next to {their} king",
        "The king has fewer places to go.",
    ),
    37: (
        "control of the square where a pawn wants to become a queen[ on {empty}]",
        "The pawn[ on {p}][ on {P}] needs that square.",
    ),
    38: (
        "control of a square that {their} knight wants[ on {empty}]",
        "The knight has to take a slower way into the game.",
    ),
    39: (
        "control of the square in front of a weak pawn",
        "The pawn can't move forward safely.",
    ),
    40: (
        "a well protected {mine}",
        "Not all of its protectors are needed, so they can do other work.",
    ),
    41: ("fewer groups of pawns", "Pawns that stand together can protect each other."),
    42: ("the healthier pawns", "{They have} more pawns that stand alone or behind each other."),
    43: (
        "a target: {their} pawn[ on {p}] that stands alone",
        "No other pawn can protect it, so a piece has to.",
    ),
    44: (
        "a target: {their} pawn[ on {p}] that was left behind",
        "The pawns next to it have moved on, and it can't follow safely.",
    ),
    45: (
        "a target: {their} two pawns on the same file[ on {p}]",
        "They stand in each other's way and can't protect each other.",
    ),
    46: (
        "a target: {their} two pawns side by side[ on {p}]",
        "No other pawn can protect them.",
    ),
    47: (
        "two pawns side by side[ on {P}] that can move forward",
        "They can open lines for the pieces behind them.",
    ),
    48: (
        "a central pawn[ on {P}] that gives the pieces room",
        "It stands alone, so it is strong only while the pieces are active.",
    ),
    49: (
        "a passed pawn[ on {P}] that another pawn protects",
        "No pawn can stop it any more.",
    ),
    50: (
        "a passed pawn[ on {P}] far away from the other pawns",
        "A piece or the king has to go there to stop it.",
    ),
    51: (
        "two passed pawns next to each other[ on {P}]",
        "They can protect each other as they move forward.",
    ),
    52: (
        "a passed pawn[ on {P}] close to becoming a queen",
        "A piece has to stay back to stop it.",
    ),
    53: (
        "a piece right in front of {their} passed pawn[ on {p}]",
        "The pawn can't move while the piece stands there.",
    ),
    54: ("more pawns on one side of the board", "They can make a passed pawn there."),
    55: (
        "more pawns on the side away from {their} king",
        "The king is far away if one of them runs.",
    ),
    56: (
        "the better pawns on one side of the board",
        "{Their} pawns there stand behind each other, so they can't make a passed pawn easily.",
    ),
    57: ("a chain of pawns that protect each other", "Each one is protected by the one behind it."),
    58: (
        "an attack on the first pawn of {their} chain[ on {p}]",
        "If it falls, the pawns in front of it lose their support.",
    ),
    59: (
        "a target: {their} pawn[ on {p}] that can't move",
        "It is blocked, so it can't run away.",
    ),
    60: ("a pawn[ on {P}] that can break through", "Its way forward can open quickly."),
    61: (
        "more space in the centre",
        "The pieces behind those pawns have more squares to choose from.",
    ),
    62: (
        "more space on the kingside",
        "The pieces behind those pawns have more squares to choose from.",
    ),
    63: (
        "more space on the queenside",
        "The pieces behind those pawns have more squares to choose from.",
    ),
    64: (
        "a grip on the centre with two pawns[ on {P}]",
        "{They} can hardly push the d-pawn.",
    ),
    65: ("a brake on {their} extra pawns", "They can't move forward safely."),
    66: (
        "a brake on {their} pawn[ on {p}]",
        "If it moves forward, it can be lost.",
    ),
    67: (
        "a net around {their} {theirs}",
        "Every square it could go to is guarded.",
    ),
    68: (
        "the better placed pieces",
        "{Their} {theirs} stand in each other's way.",
    ),
    69: ("much more room", "All of {their} pieces still stand on the first two rows."),
    70: ("more room to move", "{Their} pieces have fewer squares to go to."),
    71: ("two pieces that protect each other[ on {all}]", "That makes both harder to attack."),
    72: (
        "several pieces against {their} {theirs}",
        "{They} must keep it protected.",
    ),
    73: (
        "the queen and a bishop on one diagonal",
        "They protect each other and push the same way.",
    ),
    74: (
        "a hidden attack along a line[ on {all}]",
        "If the piece in between moves, the line opens.",
    ),
    75: (
        "a target: a piece of {their} army that has two jobs",
        "It protects two things at once and can't do both for long.",
    ),
    76: (
        "the freer pieces",
        "{Their} {theirs} can't leave, because each protects something.",
    ),
    77: (
        "a target: two pieces that depend on each other",
        "{Their} {theirs} protect each other, and both are attacked.",
    ),
    78: (
        "more pieces on one side of the board",
        "{They} can't bring as many to defend there.",
    ),
    79: (
        "pieces that change sides faster",
        "An attack can move from one side of the board to the other.",
    ),
    80: (
        "the better connected pieces",
        "{Their} pieces stand on both sides of the board and don't protect each other.",
    ),
    81: ("the safer king", "More pawns stand in front of it."),
    82: ("a target: {their} king", "No pawn stands next to it, and several pieces aim at it."),
    83: ("an open file to {their} king", "A rook or the queen can attack along it."),
    84: ("an open diagonal to {their} king", "The king has to watch that line all the time."),
    85: (
        "a bishop[ on {B}] that nothing opposes near {their} king",
        "{They have} no bishop that could guard those squares.",
    ),
    86: ("a target: {their} king, which has no free square", "One safe check can be enough."),
    87: (
        "more pieces near {their} king than {they have} to defend it",
        "That is when an attack can work.",
    ),
    88: (
        "a target: {their} back row",
        "{Their} king has no way out there, so a rook or queen can threaten mate.",
    ),
    89: ("time to attack {their} king", "It can't castle safely right now."),
    90: (
        "a pawn[ on {P}] close to {their} king",
        "It takes a square from the king and helps an attack.",
    ),
    101: ("an active king[ on {K}]", "Near the end of a game the king is a strong piece."),
    102: (
        "the better place for the king",
        "The two kings face each other, and {they have} to move.",
    ),
    103: ("a king that reaches the key squares", "From there it can bring a pawn home."),
    104: ("the faster pawn", "It can become a queen first."),
    105: ("a pawn move in reserve", "It can make {them} run out of good moves."),
}

# What a tactic is, by its number in `tactical_motifs.md`. The first one that fits is named.
TACTICS: dict[int, str] = {
    23: "That is a double check: only a king move helps.",
    10: "The {victim} had no safe square to go to.",
    13: "That is a pin: the {victim} can't leave that line, because the king stands behind it.",
    1: "Nothing protected it.",
}

type Tone = Literal["serious", "cheerful", "child", "drama"]
TONES: tuple[Tone, ...] = ("serious", "cheerful", "child", "drama")

# Sentences that only state facts. They are the same in every tone.
FACTS: dict[str, str] = {
    "was checking": "{Foe}'s {attacker} was checking your king.",
    "was attacking": "{Foe}'s {attacker} was attacking your {target}.",
    "best": "{Best}.",
    "best threatens": "{Best}. {Effect}, so {Foe} has to respond.",
    "best opens": "{Best}. That opens lines for {opened}.",
    "reply": "{Foe} can {reply}.",
    "first reply": "First, {Foe} can {reply}.",
    "now reply": "Now {Foe} can {reply}.",
    "then": "{Effect}.",
    "then can": "Then {Foe} can {move}.",
    "threatens fork": "Then you threaten to {move}. There it would attack {targets} at once.",
    "then mates": "If you don't stop it, {Foe} can then {move}. That is checkmate.",
    "then forks": "If you don't stop it, the {piece} can {deed} and attack {targets} at once.",
    "forks": "There it attacks {targets} at once.",
    "you can fork": "Then you can {move}. There it attacks {targets} at once.",
    "pinned": "Your king stands behind it, so it can't get away.",
    "foe can fork": "Then {Foe} can {move}. There it attacks {targets} at once.",
    "blocks": "{Foe} can {reply}. That blocks the check and attacks your {target}.",
    "wins": "{Foe} can {do} that way.",
    "first": "First {best}. "
    "Then your {piece} can take the {target}[, and your {keeper} protects it].",
    "idea attacked": "You attacked {target}.",
    "idea uncovered": "You opened an attack on {target}.",
    "idea mate": "You threatened checkmate on {square}.",
    "straight back": "Your {piece} then goes straight back to {square}: two moves for nothing.",
    "long way": "Your {piece} then takes {moves} moves to get to {square} instead of one.",
    "then takes": "Then {Foe}'s {by} attacks your {piece}.",
    "no way out": "Your {piece} has no safe square to go to.",
    "state": "{was}. Now {now}.",
    "if it goes": "If the {piece} goes to {square}, you can {move}.",
    "two moves": "If your {piece} goes back to {square}, you have used two moves for nothing.",
    "castles": "That brings your king out of the center.",
    "still blocks": "Your {keeper} still blocks that line.",
    "moves away": "There it is safe.",
    "makes room": "Then your {piece} can go to {square}, where it is safe.",
    "punishes": "If {Foe} does the same then, you can {capture}.",
    "attacks only": "Then the {piece} attacks only {target}.",
    "attacks nothing": "Then the {piece} attacks nothing.",
    "attacks both": "It attacks {targets} at once.",
    "direct": "That way your {piece} needs only one move.",
    "gives no time": "{Foe} has to answer the check first.",
    "stays safe": "Your {piece} is safe where it stands.",
    "wins it": "That wins a {prize}.",
    "no mate": "Then {Foe} has no checkmate.",
    "looks bad": "{Foe} can take your {piece}, but you get enough for it.",
    "costs less": "{Foe} can take your {piece}, but the move you played costs more.",
    "no guard": "Nothing guards it.",
    "goes home": "{Foe}'s {piece} then goes all the way back to {square}.",
    "save one": "It is hard to save both.",
    "no check": "Then a {piece} gives no check.",
    "still attacks": "Your {piece} still attacks the {target} then.",
    "removes": "Then {Foe}'s {gone} is gone.",
    "now guards": "There it guards {guarded}.",
    "stands before": "There it stops {Foe}'s {pawn}.",
    "blocks way": "There it blocks the way from {start} to {end}.",
    "develops": "That brings out a new piece.",
    "trades": "That trades your {yours} for {Foe}'s {theirs}.",
    "opens way": "That opens the way for your {bishop}.",
    "attacks and gains time": "It attacks {target}, so {Foe} has to respond.",
    "guards": "There it still guards {guarded}.",
    "still guards": "Your {keeper} still guards {guarded}.",
    "attacks": "It attacks {target}.",
    "target": "The target is {target}.",
    "there attacks": "There it attacks {target}.",
    "was guarding": "{Foe}'s {guard} was guarding the {target}.",
    "can take it": "{Foe} can {reply} and {do} that way.",
    "counts": "{Foe} has {attackers} there, and you have only {guards}.",
    "gave time": "Your move gave {Foe} time to {reply}.",
    "one guard": "Only {Foe}'s {guard} guards the {target}. {Best}.",
    "then take": "Then you can {move} and {do} that way.",
}

# What to check in the next game. The same reason always has the same words: repeating them helps.
HABITS: dict[str, str] = {
    "protected": "before you take, check what can take back",
    "danger": "before you move, check that your own pieces are safe",
    "count": "count the attackers and the guards on a square before you move there",
    "guarding": "before you move a piece, ask what it was guarding",
    "behind": "before you move a piece, look at what is behind it",
    "other piece": "when two pieces can take, check the reply to each",
    "early": "bring your other pieces in before you attack",
    "reply": "look first for moves that force a reply, and check what comes next",
    "got away": "before you attack a piece, look at where it can go",
    "pawn push": "check whether an enemy pawn can move up and hit something",
    "king pawn": "before you push a pawn in front of your king, "
    "check which squares it stops guarding",
    "two pieces": "check whether one enemy move can attack two of your pieces",
    "safe square": "check that each of your pieces has a safe square to go to",
    "uncovers": "check what opens up when an enemy piece moves out of the way",
    "easy threat": "before you make a threat, check whether one move can stop it and attack you",
    "new square": "before you move a piece, check what can attack it on its new square",
    "two things": "when you can take two things, compare what each capture leaves behind",
    "take first": "when a piece is attacked, look for something you can take before you move it",
    "save": "when you're losing, look for a move that attacks two unprotected pieces",
    "check": "before you give check, see how it can be blocked",
    "only guard": "when a piece has one guard, look for a way to take it",
    "trade": "before you trade, picture which piece takes back",
    "captures": "look at every piece you can take before you move",
    "king": "before you move, check that your king is safe",
    "checks": "look at every check you can give before you move",
}
NEXT_TIME = "Next time: {habit}."

# What a beginner asks next, and the answer.
QUESTIONS: dict[str, tuple[str, str]] = {
    "take back": (
        "Can't I just take back?",
        "You can use your {yours}, but then {Foe}'s {guard} takes it, and {Foe} is still ahead.",
    ),
    "sacrifice": (
        "Doesn't that lose my {piece}?",
        "{Foe} can {capture}. Then you can {answer}.[ {Foe}'s {caught} has no safe square then.]"
        "[ After that, {stands}.]",
    ),
    "take it": (
        "Can't I take the {piece}?",
        "No: {Foe}'s {guard} protects it. You would lose your {yours} for less.",
    ),
}

# The sentences that carry the tone. Each tone has its own words for the same facts.
LESSON: dict[Tone, dict[str, str]] = {
    "serious": {
        "best move": "That was the best move.",
        "good move": "That was a good move.",
        "little better": "Only a little better: {best}.",
        "lost anyway": "That changed little: {Foe} was winning already.",
        "won anyway": "That changed little: you are still winning.",
        "could": "You could have {done}.",
        "lets": "Your move lets {Foe} {do}.",
        "left": "You left your {piece} under attack.",
        "exposed": "You left your {piece} in danger.",
        "trapped": "Your {piece} was about to be trapped.",
        "wrong piece": "You took the wrong piece.",
        "save": "You missed a chance to save the game.",
        "best mates": "{Best}. That is checkmate.",
        "reply mates": "{Foe} can {reply}. That is checkmate.",
        "better": "Better: {best}.",
        "also": "Also good: {others}.",
        "has": "Your move gives {Foe} {idea}.",
        "missed idea": "You could have had {idea}.",
        "no reason": "There was a better move, but the coach finds no clear reason.",
        "early": "Right idea, wrong order.",
        "check helped": "Your check helped {Foe}.",
        "undone guard": "Your {piece} stopped guarding {guarded}.",
        "undone king": "Your {piece} was protecting your king.",
        "undone line": "Your {piece} was blocking a line to your {target}.",
        "undone lines": "You could have opened lines for your {pieces}.",
        "took": "You took a protected {piece}.",
        "into": "Your {piece} isn't safe on {square}.",
        "other piece": "Take with the {right}, not the {wrong}.",
        "only guard": "You could have taken the {piece}'s only guard.",
        "trade": "Your trade put {Foe}'s {piece} on {square}.",
        "escaped": "You let {Foe}'s {piece} escape.",
        "now": "{Do} first.",
    },
    "cheerful": {
        "best move": "That was the best move. Well done!",
        "good move": "That was a good move. Well done!",
        "little better": "Just a tiny bit better: {best}.",
        "lost anyway": "Don't worry about this one: {Foe} was winning already.",
        "won anyway": "No harm done: you are still winning.",
        "could": "So close! You could have {done}.",
        "lets": "Watch out: your move lets {Foe} {do}.",
        "left": "Oops! You left your {piece} under attack.",
        "exposed": "Oops! You left your {piece} in danger.",
        "trapped": "Watch out: your {piece} was about to be trapped.",
        "wrong piece": "So close! You took the wrong piece.",
        "save": "So close! You missed a chance to save the game.",
        "best mates": "{Best}. That is checkmate!",
        "reply mates": "{Foe} can {reply}. That is checkmate.",
        "better": "Next time, try this: {best}.",
        "also": "These were good too: {others}.",
        "has": "Watch out: your move gives {Foe} {idea}.",
        "missed idea": "Next time, look for this: you could have had {idea}.",
        "no reason": "There was a better move, but the coach can't find a clear reason either.",
        "early": "So close! Right idea, wrong order.",
        "check helped": "A check isn't always good: yours helped {Foe}.",
        "undone guard": "Oops! Your {piece} stopped guarding {guarded}.",
        "undone king": "Oops! Your {piece} was protecting your king.",
        "undone line": "Oops! Your {piece} was blocking a line to your {target}.",
        "undone lines": "Next time, look for this: you could have opened lines for your {pieces}.",
        "took": "Watch out: that {piece} was protected.",
        "into": "Watch out: your {piece} isn't safe on {square}.",
        "other piece": "So close! Take with the {right}, not the {wrong}.",
        "only guard": "So close! You could have taken the {piece}'s only guard.",
        "trade": "Watch out: your trade put {Foe}'s {piece} on {square}.",
        "escaped": "Oops! You let {Foe}'s {piece} escape.",
        "now": "Next time, start with this: {do}.",
    },
    "child": {
        "best move": "That was the best move. Great!",
        "good move": "That was a good move. Great!",
        "little better": "This one is a little better: {best}.",
        "lost anyway": "That didn't change much. {Foe} was winning already.",
        "won anyway": "That didn't change much. You are still winning.",
        "could": "Here you had a chance to {do}.",
        "lets": "Careful! Now {Foe} can {do}.",
        "left": "Your {piece} was in danger, and you left it there.",
        "exposed": "Your {piece} was in danger, and you left it there.",
        "trapped": "Your {piece} was almost caught, and you left it there.",
        "wrong piece": "You took a piece, but there was a better one to take.",
        "save": "Here you could still save the game.",
        "best mates": "{Best}. That is checkmate, and you win!",
        "reply mates": "{Foe} can {reply}. That is checkmate, and the game is over.",
        "better": "This is better: {best}.",
        "also": "These moves are good too: {others}.",
        "has": "Now {Foe} has {idea}.",
        "missed idea": "Here you could get {idea}.",
        "no reason": "There is a better move, but the coach can't say why.",
        "early": "Good idea, but too early.",
        "check helped": "Your check helped {Foe}, not you.",
        "undone guard": "Your {piece} doesn't guard {guarded} any more.",
        "undone king": "Your {piece} was keeping your king safe.",
        "undone line": "Your {piece} no longer stands in front of your {target}.",
        "undone lines": "Here you could make room for your {pieces}.",
        "took": "Careful! That {piece} had a guard.",
        "into": "Careful! Your {piece} isn't safe on {square}.",
        "other piece": "Use the {right} to take, not the {wrong}.",
        "only guard": "Here you could take the only guard of the {piece}.",
        "trade": "You swapped, and now {Foe}'s {piece} stands on {square}.",
        "escaped": "{Foe}'s {piece} got away.",
        "now": "Do this first: {do}.",
    },
    "drama": {
        "best move": "The best move on the board, and you found it.",
        "good move": "A good move, and the fight goes on.",
        "little better": "Only one move shines a little brighter: {best}.",
        "lost anyway": "That changed nothing: {Foe} was winning already.",
        "won anyway": "That changed nothing: victory is still yours to take.",
        "could": "A chance slipped away: you could have {done}.",
        "lets": "Danger! Your move lets {Foe} {do}.",
        "left": "Your {piece} stood in the line of fire, and you left it there.",
        "exposed": "Danger was in the air, and you left your {piece} in it.",
        "trapped": "The trap around your {piece} was closing.",
        "wrong piece": "A prize was taken, but the wrong one.",
        "save": "One move could still have saved the game.",
        "best mates": "{Best}. Checkmate. The king falls.",
        "reply mates": "{Foe} can {reply}. Checkmate. The king falls.",
        "better": "The hero's choice: {best}.",
        "also": "The board offered more: {others}.",
        "has": "Your move hands {Foe} {idea}.",
        "missed idea": "It was within reach: you could have had {idea}.",
        "no reason": "There was a better move, but the coach finds no clear reason.",
        "early": "The right idea, one move too soon.",
        "check helped": "A check that struck back: it helped {Foe}.",
        "undone guard": "The guard left its post: your {piece} no longer watches {guarded}.",
        "undone king": "Your {piece} was your king's shield, and it is gone.",
        "undone line": "Your {piece} was the shield of your {target}, and it is gone.",
        "undone lines": "It was within reach: open lines for your {pieces}.",
        "took": "A trap: the {piece} you took was protected.",
        "into": "Your {piece} marched into danger on {square}.",
        "other piece": "The right move, the wrong hero: take with the {right}, not the {wrong}.",
        "only guard": "It was within reach: the {piece}'s only guard.",
        "trade": "The trade had a price: {Foe}'s {piece} now stands on {square}.",
        "escaped": "{Foe}'s {piece} was in your hands, and it slipped away.",
        "now": "Strike first: {do}.",
    },
}

LETTERS = {
    chess.KING: "K",
    chess.QUEEN: "Q",
    chess.ROOK: "R",
    chess.BISHOP: "B",
    chess.KNIGHT: "N",
    chess.PAWN: "P",
}


def listed(items: Iterable[str], last: str = "and") -> str:
    """ "c4", "c4 and e4", "c4, d4 and e4"."""
    *head, tail = items
    return f"{', '.join(head)} {last} {tail}" if head else tail


def fill(template: str, facts: Mapping[str, str]) -> str:
    """The sentence with its facts. An unknown fact outside square brackets is an error."""

    def put(text: str) -> str:
        return re.sub(r"\{([^}]+)\}", lambda name: facts[name[1]], text)

    def optional(part: re.Match[str]) -> str:
        known = all(name in facts for name in re.findall(r"\{([^}]+)\}", part[1]))
        return put(part[1]) if known else ""

    return put(re.sub(r"\[([^\]]*)\]", optional, template))


def _facts(
    board: chess.Board, squares: chess.SquareSet, holder: chess.Color, player: chess.Color
) -> dict[str, str]:
    groups: dict[str, list[str]] = {"all": [], "empty": []}
    pieces: dict[str, list[str]] = {"mine": [], "theirs": []}
    for square in squares:
        name, piece = chess.square_name(square), board.piece_at(square)
        groups["all"].append(name)
        if piece is None:
            groups["empty"].append(name)
            continue
        own, letter = piece.color == holder, LETTERS[piece.piece_type]
        groups.setdefault(letter if own else letter.lower(), []).append(name)
        kind = chess.piece_name(piece.piece_type)
        pieces["mine" if own else "theirs"].append(f"{kind} on {name}")
    facts = {key: listed(names) for key, names in groups.items() if 0 < len(names) <= MOST_SQUARES}
    for key, names in pieces.items():
        facts[key] = listed(names) if 0 < len(names) <= MOST_SQUARES else "pieces"
    colour = chess.COLOR_NAMES[not player].capitalize()
    you = {"my": "your", "they": "you", "them": "you", "they have": "you have"}
    foe = {"my": f"{colour}'s", "they": colour, "them": colour, "they have": f"{colour} has"}
    side, other = (you, foe) if holder == player else (foe, you)
    facts |= {"my": side["my"], "their": other["my"]}
    facts |= {key: other[key] for key in ("they", "them", "they have")}
    for key in ("my", "their", "they", "they have"):
        facts[key[0].upper() + key[1:]] = facts[key][0].upper() + facts[key][1:]
    return facts


def motif(
    number: int,
    board: chess.Board,
    squares: chess.SquareSet,
    holder: chess.Color,
    player: chess.Color,
) -> tuple[str, str]:
    """What `holder` has on this board, and why it matters, told to `player`."""
    facts = _facts(board, squares, holder, player)
    idea, why = MOTIFS[number]
    return fill(idea, facts), fill(why, facts)
