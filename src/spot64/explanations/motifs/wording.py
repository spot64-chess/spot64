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

SQUARE = re.compile(r"\b[a-h][1-8]\b")
MOST_SQUARES = 3  # more squares than this in one sentence are too many to read

MOTIFS: dict[int, tuple[str, str]] = {
    1: ("the pair of bishops", "Together two bishops cover squares of both colours."),
    2: (
        "the better bishop[ on {B}]",
        "{Their} own pawns stand in the way of the bishop[ on {b}].",
    ),
    3: (
        "a knight[ on {N}] that is better than {their} bishop[ on {b}]",
        "{Their} own pawns stand in the way of that bishop, and the knight can attack them.",
    ),
    4: (
        "a bishop[ on {B}] that is better than {their} knight[ on {n}]",
        "The bishop reaches both sides of the board, and the knight has few squares.",
    ),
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
        "the dark squares in {their} position[: {empty}]",
        "{Their} pawns can't guard them any more.",
    ),
    33: (
        "the light squares in {their} position[: {empty}]",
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
        "control of the square where a pawn wants to become a queen[: {empty}]",
        "The pawn[ on {p}][ on {P}] needs that square.",
    ),
    38: (
        "control of a square that {their} knight wants[: {empty}]",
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
        "a target: {their} two pawns on the same file[: {p}]",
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
        "an attack on the first pawn of {their} chain[: {p}]",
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
    71: ("two pieces that protect each other[: {all}]", "That makes both harder to attack."),
    72: (
        "several pieces against {their} {theirs}",
        "{They} must keep it protected.",
    ),
    73: (
        "the queen and a bishop on one diagonal",
        "They protect each other and push the same way.",
    ),
    74: (
        "a hidden attack along a line[: {all}]",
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
    5: "That is a fork: one piece attacks two at once.",
    6: "That is a fork: one piece attacks the king and the queen at once.",
    7: "That is a fork: one pawn attacks two pieces at once.",
    23: "That is a double check: only a king move helps.",
    22: "That is a discovered check: one piece moves away and opens the line of another.",
    21: "That is a discovered attack: one piece moves away and opens the line of another.",
    18: "That is a skewer: when the front piece moves, the one behind it falls.",
    10: "The piece had no safe square to go to.",
    13: "That is a pin: the piece can't move, because its king stands behind it.",
    14: "That is a pin: if the piece in front moves, the one behind it falls.",
    26: "That takes away the piece that protected another one.",
    27: "That pulls a protector away from its job.",
    29: "One protector had two jobs at once.",
    1: "Nothing protected it.",
    2: "It was attacked more often than it was protected.",
}

type Tone = Literal["serious", "cheerful", "child", "drama"]
TONES: tuple[Tone, ...] = ("serious", "cheerful", "child", "drama")

# The sentences of a lesson. A tone has its own words for each of them and the same facts.
LESSON: dict[Tone, dict[str, str]] = {
    "serious": {
        "best move": "{played} is the best move.",
        "good move": "{played} is a good move. {best} is only a little better.",
        "lost anyway": "{played} changed little: {Foe} was winning already.",
        "won anyway": "{played} changed little: you are still winning.",
        "mated at once": "After {played}, {reply} is mate.",
        "mated": "After {played}, {Foe} can force mate in {n}, starting with {reply}.",
        "loses": "After {played}, {reply} wins {material}.",
        "loses later": "After {played}, {Foe} wins {material}, starting with {reply}.",
        "loses to a queen": "After {played}, {Foe} gets a new queen, starting with {reply}.",
        "missed mate at once": "You missed mate in one move.",
        "missed mate": "You missed a mate in {n}.",
        "missed": "You missed a chance to win {material}.",
        "missed a queen": "You missed a chance to get a new queen.",
        "left": "You left your {piece} under attack.",
        "missed a threat": "You missed a strong threat.",
        "lets threaten": "After {played}, {reply} threatens {answer}.",
        "has": "After {played}, {Foe} has {idea}.",
        "still has": "After {played}, {Foe} still has {idea}.",
        "missed idea": "You could have had {idea}.",
        "gives up": "{played} gives up {idea}.",
        "no reason": "{played} is not the best move, but the coach finds no clear reason.",
        "could": "You could have played {moves}.",
        "best": "{best} was best.",
        "best: no mate": "{best} was best: it stops the mate.",
        "best: avoids": "{best} was best: it avoids this.",
        "best: takes away": "{best} was best: it takes that away.",
        "best: keeps": "{best} was best: it keeps this.",
        "best: gets": "{best} was best: it gives you this.",
        "best: mate": "{best} was best: it forces mate.",
        "best: threatens": "{best} was best: it threatens {threat}.",
    },
    "cheerful": {
        "best move": "{played} is the best move. Well done!",
        "good move": "{played} is a good move. {best} is just a tiny bit better.",
        "lost anyway": "Don't worry about {played}: {Foe} was winning already.",
        "won anyway": "No harm done: after {played} you are still winning.",
        "mated at once": "Watch out: after {played}, {reply} is mate!",
        "mated": "Watch out: after {played}, {Foe} can force mate in {n}, starting with {reply}.",
        "loses": "Oops: after {played}, {reply} wins {material}.",
        "loses later": "Oops: after {played}, {Foe} wins {material}, starting with {reply}.",
        "loses to a queen": "Oops: after {played}, {Foe} gets a new queen, starting with {reply}.",
        "missed mate at once": "So close! There was mate in one move.",
        "missed mate": "So close! There was a mate in {n}.",
        "missed": "Nearly! You had a chance to win {material}.",
        "missed a queen": "Nearly! You had a chance to get a new queen.",
        "left": "Oops! You left your {piece} under attack.",
        "missed a threat": "There was a nice threat here.",
        "lets threaten": "Watch out: after {played}, {reply} threatens {answer}.",
        "has": "After {played}, {Foe} is happy to have {idea}.",
        "still has": "After {played}, {Foe} is happy to keep {idea}.",
        "missed idea": "Next time, look for this: you could have had {idea}.",
        "gives up": "{played} lets go of {idea}.",
        "no reason": "{played} isn't the best move, but the coach finds no clear reason either.",
        "could": "You had good choices: {moves}.",
        "best": "{best} was the star move.",
        "best: no mate": "{best} was the star move: it stops the mate.",
        "best: avoids": "{best} was the star move: it avoids this.",
        "best: takes away": "{best} was the star move: it takes that away.",
        "best: keeps": "{best} was the star move: it keeps this.",
        "best: gets": "{best} was the star move: it gives you this.",
        "best: mate": "{best} was the star move: it forces mate.",
        "best: threatens": "{best} was the star move: it threatens {threat}.",
    },
    "child": {
        "best move": "{played} is the best move. Great!",
        "good move": "{played} is a good move. {best} is a little better.",
        "lost anyway": "{played} didn't change much. {Foe} was winning already.",
        "won anyway": "{played} didn't change much. You are still winning.",
        "mated at once": "After {played}, {reply} is checkmate. The game is over.",
        "mated": "After {played}, {Foe} can checkmate you in {n} moves. The first move is {reply}.",
        "loses": "After {played}, {Foe} plays {reply} and wins {material}.",
        "loses later": "After {played}, {Foe} can win {material}. The first move is {reply}.",
        "loses to a queen": (
            "After {played}, {Foe} can turn a pawn into a queen. The first move is {reply}."
        ),
        "missed mate at once": "Here you could checkmate in one move.",
        "missed mate": "Here you could checkmate in {n} moves.",
        "missed": "Here you could win {material}.",
        "missed a queen": "Here you could turn a pawn into a queen.",
        "left": "Your {piece} was in danger, and you left it there.",
        "missed a threat": "Here you could make a strong threat.",
        "lets threaten": "After {played}, {reply} threatens {answer}.",
        "has": "After {played}, {Foe} has {idea}.",
        "still has": "After {played}, {Foe} still has {idea}.",
        "missed idea": "Here you could get {idea}.",
        "gives up": "With {played} you give away {idea}.",
        "no reason": "There is a better move than {played}, but the coach can't say why.",
        "could": "Good moves here are {moves}.",
        "best": "The best move is {best}.",
        "best: no mate": "The best move is {best}. It stops the checkmate.",
        "best: avoids": "The best move is {best}. It avoids this.",
        "best: takes away": "The best move is {best}. It takes that away.",
        "best: keeps": "The best move is {best}. It keeps this.",
        "best: gets": "The best move is {best}. It gives you this.",
        "best: mate": "The best move is {best}. It leads to checkmate.",
        "best: threatens": "The best move is {best}. It threatens {threat}.",
    },
    "drama": {
        "best move": "{played}! The best move on the board.",
        "good move": "{played} is a good move. Only {best} shines a little brighter.",
        "lost anyway": "{played} changed nothing: {Foe} was winning already.",
        "won anyway": "{played} changed nothing: victory is still yours to take.",
        "mated at once": "{played}, and the curtain falls: {reply} is mate.",
        "mated": (
            "{played}, and the king is lost: {Foe} can force mate in {n}, starting with {reply}."
        ),
        "loses": "{played}, and disaster strikes: {reply} wins {material}.",
        "loses later": (
            "{played}, and a storm gathers: {Foe} wins {material}, starting with {reply}."
        ),
        "loses to a queen": (
            "{played}, and a pawn is crowned: {Foe} gets a new queen, starting with {reply}."
        ),
        "missed mate at once": "Victory was one move away: there was mate at once.",
        "missed mate": "Victory was in the air: there was a mate in {n}.",
        "missed": "A treasure lay on the board: you could win {material}.",
        "missed a queen": "A crown lay ready: you could get a new queen.",
        "left": "Your {piece} stood in the line of fire, and you left it there.",
        "missed a threat": "A sharp threat stayed in the shadows.",
        "lets threaten": "{played}, and danger comes closer: {reply} threatens {answer}.",
        "has": "{played}, and {Foe} seizes the moment. Now {Foe} has {idea}.",
        "still has": "{played} changes nothing: {Foe} still has {idea}.",
        "missed idea": "It was within reach: you could have had {idea}.",
        "gives up": "{played} throws away {idea}.",
        "no reason": "Something is wrong with {played}, but the coach finds no clear reason.",
        "could": "The board offered you {moves}.",
        "best": "{best} was the hero's move.",
        "best: no mate": "{best} was the hero's move: it stops the mate.",
        "best: avoids": "{best} was the hero's move: it avoids this.",
        "best: takes away": "{best} was the hero's move: it takes that away.",
        "best: keeps": "{best} was the hero's move: it keeps this.",
        "best: gets": "{best} was the hero's move: it gives you this.",
        "best: mate": "{best} was the hero's move: it forces mate.",
        "best: threatens": "{best} was the hero's move: it threatens {threat}.",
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
