"""What a coach lesson says, and that the board shows it."""

import re

import chess
import pytest

from spot64.api.review_coach import lesson_evidence
from spot64.explanations.motifs.lesson import JUDGEMENT, explain_move
from spot64.explanations.motifs.lines import Line, Lines, after
from spot64.explanations.motifs.motif_rules import NAMES
from spot64.explanations.motifs.plain import move_words
from spot64.explanations.motifs.telling import Telling, tell
from spot64.explanations.motifs.wording import FACTS, LESSON, MOTIFS, TONES, fill, listed, motif
from tests.unit.coach_mistakes import CHECKED, MISTAKES, explain, lesson_of

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _balance(board: chess.Board, player: chess.Color) -> int:
    return sum(
        value * (len(board.pieces(kind, player)) - len(board.pieces(kind, not player)))
        for kind, value in VALUE.items()
    )


def test_every_sentence_plays_on_the_board() -> None:
    for entry in MISTAKES:
        told = tell(explain(entry))
        assert told.happened.moves, entry["site"]
        assert len(lesson_evidence(explain(entry), "serious")) == len(told.sentences)
        for sentence in told.sentences:
            for line in (sentence.moves, *sentence.choices):
                board = chess.Board(entry["fen"])
                for move in line:
                    assert move in board.legal_moves, (entry["site"], sentence.text)
                    board.push(move)


def test_the_moves_of_a_material_lesson_show_the_material() -> None:
    seen = 0
    for entry in MISTAKES:
        lesson = explain(entry)
        told = tell(lesson)
        shown = told.happened
        if lesson.kind not in ("tactical", "missed tactic") or "mate" in shown.text:
            continue
        if lesson.left:  # the loss comes last, unless the capture alone shows it
            shows = (lesson.played_line[:2], lesson.lost)
            shown = [line for line in told.more if line.moves in shows][-1]
        elif lesson.why != "material":  # another reason comes first, then what the line wins
            shown = next((line for line in told.more if " wins " in line.text), None)
            if shown is None:
                continue
        seen += 1
        root = chess.Board(entry["fen"])
        board = root.copy()
        for move in shown.moves:
            board.push(move)
        change = _balance(board, root.turn) - _balance(root, root.turn)
        lost = lesson.kind == "tactical"
        assert change <= -1 if lost else change >= 1, (entry["site"], shown.text)
    assert seen > 100


@pytest.mark.parametrize(
    ("game", "text"),
    [
        (
            "hr4bnpwm",
            "Your move lets White chase your knight away. White can move the pawn from c2 to "
            "c4. It attacks your knight on d5. Better: move your pawn from f5 to f4. It attacks"
            " the knight on g3. Also good: move your bishop from c8 to a6.",
        ),
        (
            "1m5zjihi",
            "You left your bishop on g4 under attack. White can use the pawn on h3 to take your"
            " bishop on g4. Better: move your bishop from g4 to e6. Also good: move your bishop"
            " from g4 to f5 or move your bishop from g4 to h5.",
        ),
        (
            "rpzrf8yk",
            "Your move lets White win a rook. First, White can move the knight from d5 to b6. "
            "There it attacks your queen on d7 and your rook on a8 at once. Better: use your "
            "bishop on g6 to take the pawn on e4. Also good: castle on the queenside or move "
            "your pawn from h7 to h5.",
        ),
        (
            "vaa06ch4",
            "Your move lets Black win a pawn. First, Black can move the pawn from d5 to d4. It "
            "attacks your pawn on e3. Better: move your queen from a4 to h4. Also good: move "
            "your rook from a1 to c1 or move your pawn from g2 to g3.",
        ),
        (
            "r5urywfn",
            "You could have won a knight for a pawn. Move your pawn from f2 to f3. The knight "
            "on g4 had no safe square to go to.",
        ),
        (
            "x5gszz4i",
            "You could have attacked White's queen. Move your bishop from f5 to c2. It attacks "
            "the queen on d1, so White has to respond.",
        ),
        (
            "xrzn2h4d",
            "Your move lets White chase your bishop away. White's pawn on a3 was attacking your"
            " bishop on b4. White can move the pawn from b2 to b4. It attacks your bishop on "
            "a5. Better: move your bishop from b4 to d6. Also good: move your bishop from b4 to"
            " e7 or use your bishop on b4 to take the knight on c3.",
        ),
        (
            "5q8tchf7",
            "Your move gives White a net around your knight on h5. Every square it could go to "
            "is guarded. Better: move your knight from f6 to e4. It attacks the bishop on g5. "
            "Also good: move your pawn from d5 to d4 or move your queen from c5 to d6.",
        ),
        (
            "fl7asfa0",
            "There was a better move, but the coach finds no clear reason. Better: move your "
            "pawn from h2 to h4.",
        ),
        (
            "scss3c5n",
            "Your queen stopped guarding your bishop on e7. Now White can use the rook on e1 to"
            " take your bishop on e7. White wins a bishop that way. Better: move your pawn from"
            " d6 to d5. Your queen on g5 still guards your bishop on e7. Also good: move your "
            "rook from f8 to d8 or move your pawn from g7 to g6.",
        ),
        (
            "k4g1iapp",
            "Your move lets Black threaten checkmate. Black can move the knight from b8 to c6. "
            "Then Black can move the queen from c5 to b4. That is checkmate. Better: move your "
            "bishop from c1 to e3. It attacks the queen on c5.",
        ),
        (
            "11384e14",
            "Right idea, wrong order. Now White can use the king on e1 to take your bishop on "
            "f2. First move your queen from d8 to b6. Then your bishop on c5 can take the pawn "
            "on f2, and your queen on b6 protects it.",
        ),
        (
            "7b0k1kyu",
            "Your pawn was protecting your king. Now Black can move the knight from f6 to h5. "
            "Then Black can move the queen from d8 to h4 with check, and your king has to move."
            " Better: use your knight on e2 to take the pawn on f4. Also good: move your pawn "
            "from d2 to d3 or move your pawn from a2 to a3.",
        ),
        (
            "rubbg18o",
            "Your check helped White. White can move the bishop from e3 to d2. That blocks the "
            "check and attacks your queen on b4. Better: move your knight from e7 to d5. It "
            "attacks the bishop on e3. Also good: move your pawn from a5 to a4 or move your "
            "pawn from h7 to h5.",
        ),
        (
            "n9fy1zxi",
            "You could have won a rook for a bishop. Move your knight from c6 to d4. Then you "
            "threaten to use your knight on d4 to take the pawn on c2. There it would attack "
            "White's queen on e1 and White's rook on a1 at once.",
        ),
        (
            "wkc0hzao",
            "That was a good move. Only a little better: move your rook from e1 to c1.",
        ),
        (
            "4gx4mkad",
            "That was the best move.",
        ),
    ],
)
def test_the_kinds_of_lesson(game: str, text: str) -> None:
    assert tell(lesson_of(game)).text == text


def test_a_pawn_that_becomes_a_queen_is_not_called_a_lost_queen() -> None:
    told = tell(lesson_of("0pylpukg"))
    assert told.happened.text == "Your move lets Black get a new queen."


def _mate(fen: str, played: str, best: Line, reply: Line) -> Telling:
    lines = Lines(best, reply)
    return tell(explain_move(chess.Board(fen), chess.Move.from_uci(played), lines))


def _line(moves: str, *, cp: int | None = None, mate: int | None = None) -> Line:
    return Line(tuple(chess.Move.from_uci(uci) for uci in moves.split()), cp=cp, mate=mate)


def test_a_mate_is_told_from_both_sides() -> None:
    """1.f3 e5 2.g4 Qh4#, before White's second move and before Black's."""
    white = "rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq e6 0 2"
    told = _mate(white, "g2g4", _line("e2e4 g8f6", cp=-40), _line("d8h4", mate=1))
    assert told.text == (
        "Your move lets Black checkmate you at once. "
        "Black can move the queen from d8 to h4. That is checkmate. "
        "Better: move your pawn from e2 to e4."
    )
    assert [move.uci() for move in told.happened.moves] == ["g2g4", "d8h4"]

    black = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2"
    told = _mate(black, "d7d5", _line("d8h4", mate=1), _line("e2e3", cp=-150))
    assert told.text == (
        "You could have checkmated White at once. Move your queen from d8 to h4. That is checkmate."
    )


def test_a_move_in_a_decided_game_is_not_called_good() -> None:
    board, a3 = chess.Board(), chess.Move.from_uci("a2a3")

    def text(best: int, played: int) -> str:
        lines = Lines(_line("e2e4", cp=best), _line("e7e5", cp=-played))
        return tell(explain_move(board, a3, lines)).text

    assert text(-900, -1100) == "That changed little: Black was winning already."
    # A real mistake in a lost game still shows the better move.
    assert text(-250, -500) == (
        "That changed little: Black was winning already. Better: move your pawn from e2 to e4."
    )
    assert text(1100, 900) == "That changed little: you are still winning."
    assert text(40, 30) == (
        "That was a good move. Only a little better: move your pawn from e2 to e4."
    )


def test_a_move_that_mates_is_the_best_move() -> None:
    """The engine names the other mate in one."""
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/1Q2R1K1 w - - 0 1")
    lines = Lines(_line("e1e8", mate=1), Line((), mate=0))
    told = tell(explain_move(board, chess.Move.from_uci("b1b8"), lines))
    assert told.text == "That was the best move."


def test_a_lesson_offers_the_good_moves_and_plays_each_of_them() -> None:
    board = chess.Board()
    choices = (_line("e2e4 e7e5", cp=40), _line("d2d4 d7d5", cp=38), _line("g1f3", cp=35))
    lines = Lines(choices[0], _line("e7e5", cp=60), choices=choices)
    lesson = explain_move(board, chess.Move.from_uci("a2a3"), lines)
    offer = next(sentence for sentence in lesson_evidence(lesson, "serious") if sentence.premises)
    assert offer.text == (
        "Also good: move your pawn from d2 to d4 or move your knight from g1 to f3."
    )
    assert [(move.text, move.moves) for move in offer.premises] == [
        ("d4", ["d2d4", "d7d5"]),
        ("Nf3", ["g1f3"]),
    ]


def test_the_board_marks_what_the_better_move_attacks() -> None:
    def marked(game: str) -> list[list[str]]:
        return [line.squares for line in lesson_evidence(lesson_of(game), "serious")]

    # The pawn that moves attacks the knight on g3.
    assert marked("x5gszz4i")[1] == ["d1"]
    # The reply attacks the bishop, and so does the better move.
    assert marked("hr4bnpwm")[2:4] == [["d5"], ["g3"]]

    # The rook attacks f7 from f1, and it isn't there before White castles.
    board = chess.Board("r1bqk1nr/pppp1ppp/2n5/8/8/8/PPPP2PP/RNBQK2R w KQkq - 0 1")
    lines = Lines(
        _line("e1g1 a7a6", cp=300),
        _line("a7a6", cp=0),
        threat_best=_line("f1f7 a7a6", cp=400),
    )
    castles = explain_move(board, chess.Move.from_uci("a2a3"), lines)
    assert lesson_evidence(castles, "serious")[1].squares == ["f7"]


def test_a_tone_changes_the_words_and_never_a_fact() -> None:
    """Every tone has every sentence, with the same facts, moves and squares."""
    assert not FACTS.keys() & LESSON["serious"].keys()

    def facts(template: str) -> set[str]:
        found = set(re.findall(r"\{[^}]+\}", template)) - {"{Foe}"}
        return {"{do}" if fact == "{done}" else fact for fact in found}

    for tone in TONES:
        assert LESSON[tone].keys() == LESSON["serious"].keys()
        for key, template in LESSON[tone].items():
            assert facts(template) == facts(LESSON["serious"][key]), (tone, key)
    for entry in MISTAKES:
        lesson = explain(entry)
        serious = tell(lesson)
        for tone in TONES[1:]:
            told = tell(lesson, tone)
            assert told.text != serious.text
            assert not re.search(r"[][{}]", told.text), told.text
            for ours, theirs in zip(told.sentences, serious.sentences, strict=True):
                assert (ours.moves, ours.choices) == (theirs.moves, theirs.choices)
                assert set(re.findall(r"\b[a-h][1-8]\b", ours.text)) == set(
                    re.findall(r"\b[a-h][1-8]\b", theirs.text)
                ), (ours.text, theirs.text)


# "Nf3", "dxe4", "f4" as a move, "O-O", "Qh4#", "e8=Q".
NOTATION = re.compile(r"\b[KQRBN][a-h1-8]?x?[a-h][1-8]|\b[a-h]x[a-h]|O-O|[+#=]")


def test_a_lesson_has_no_notation() -> None:
    """A square comes after "on", "to", "from" or "guards", so nothing reads like a move."""
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        for tone in TONES:
            text = tell(lesson, tone).text
            assert not NOTATION.search(text), text
            for square in re.finditer(r"\b[a-h][1-8]\b", text):
                before = text[: square.start()]
                assert re.search(
                    r"\b(on|to|from|guard\w*|watches)( [a-h][1-8](,| and))* $", before
                ), text


def test_every_piece_that_a_lesson_names_stands_there() -> None:
    """On a board of the lines that the lesson plays, and on the side that the lesson says."""
    seen = 0
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        boards = [
            after(lesson.root, line[:ply])
            for line in (lesson.played_line, lesson.best_line)
            for ply in range(4)
        ]
        you, foe = lesson.root.turn, chess.COLOR_NAMES[not lesson.root.turn].capitalize()
        for whose, piece, square in re.findall(
            rf"(your|the|{foe}'s) (king|queen|rook|bishop|knight|pawn) (?:on|from) ([a-h][1-8])",
            tell(lesson).text,
        ):
            seen += 1
            sides = {"your": [you], "the": [you, not you]}.get(whose, [not you])
            assert any(
                board.piece_at(chess.parse_square(square))
                == chess.Piece(chess.PIECE_NAMES.index(piece), side)
                for board in boards
                for side in sides
            ), (entry["site"], whose, piece, square)
    assert seen > 500


def test_a_quiet_move_can_be_the_threat() -> None:
    """After Nh6 the knight goes on to g4 and wins the queen on h3. It becomes no queen itself."""
    fen = "2kr1bnr/ppp2pp1/8/3pB2p/8/1P1PP1Pq/P1P2P1P/RN1Q1RK1 b - - 0 11"
    lines = Lines(
        _line("g8h6 d1f3", cp=0),
        _line("d1f3", cp=200),
        threat_best=_line("h6g4 d1g4 h5g4 b1c3", cp=600),
    )
    told = tell(explain_move(chess.Board(fen), chess.Move.from_uci("g8e7"), lines))
    assert told.text == (
        "You could have threatened to win the queen for a knight. "
        "Move your knight from g8 to h6. Then your knight on h6 can go to g4 and win the queen "
        "for a knight, so White has to respond."
    )


def test_a_pawn_can_threaten_to_become_a_knight() -> None:
    fen = "8/4Pk2/8/8/8/3q4/8/K7 w - - 0 1"
    lines = Lines(
        _line("a1b2 d3d4", cp=300),
        _line("d3d4", cp=0),
        threat_best=_line("e7e8n f7f8 b2a3 f8f7", cp=400),
    )
    told = tell(explain_move(chess.Board(fen), chess.Move.from_uci("a1a2"), lines))
    assert "threatened to win a knight for a pawn" in told.happened.text
    assert "Then your pawn on e7 can become a knight" in told.text


@pytest.mark.parametrize(
    ("game", "loss"),
    [
        ("2vajp8xl", "Your move lets Black win a pawn."),  # the knight is won back
        ("aqqqx7db", "Your move lets White win a rook for a pawn."),  # you take a pawn back
        ("v0x6pevt", None),  # the bishop is all that falls
    ],
)
def test_a_piece_left_under_attack_comes_with_the_real_loss(game: str, loss: str | None) -> None:
    told = tell(lesson_of(game))
    assert "under attack" in told.happened.text
    assert next((s.text for s in told.more if s.text.startswith("Your move lets")), None) == loss


def test_a_lesson_is_short() -> None:
    """45 words after the headline, without the other moves that were good too. A guard that left
    takes a few more, because both moves are compared."""
    long = 0
    for entry in (*MISTAKES, *CHECKED):
        told = tell(explain(entry))
        offers = LESSON["serious"]["also"].split("{")[0]
        words = " ".join(line.text for line in told.more if not line.text.startswith(offers))
        assert len(words.split()) <= 55, words
        long += len(words.split()) > 45
    assert long <= 5


@pytest.mark.parametrize(
    ("fen", "uci", "words"),
    [
        (
            "rnbqkbnr/ppp1pppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3",
            "e5d6",
            "use your pawn on e5 to take the pawn on d5 in passing, landing on d6",
        ),
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1", "castle on the kingside"),
        ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8c8", "castle on the queenside"),
        (
            "3n3k/4P3/8/8/8/8/8/K7 w - - 0 1",
            "e7e8q",
            "move your pawn from e7 to e8 and turn it into a queen with check",
        ),
        (
            "3n3k/4P3/8/8/8/8/8/K7 w - - 0 1",
            "e7d8n",
            "use your pawn on e7 to take the knight on d8 and become a knight",
        ),
    ],
)
def test_a_special_move_in_words(fen: str, uci: str, words: str) -> None:
    board = chess.Board(fen)
    assert move_words(board, chess.Move.from_uci(uci), board.turn) == words


def test_every_motif_that_can_be_a_reason_has_words_for_both_sides() -> None:
    assert MOTIFS.keys() == NAMES.keys() - JUDGEMENT
    board, nowhere = chess.Board(), chess.SquareSet()
    for number in MOTIFS:
        for holder in chess.COLORS:
            for text in motif(number, board, nowhere, holder, chess.WHITE):
                assert text and not re.search(r"[][{}]|  | [.,:]", text), (number, text)


def test_a_missing_fact_makes_the_sentence_shorter() -> None:
    assert fill("a knight[ on {N}] that stays", {"N": "d5"}) == "a knight on d5 that stays"
    assert fill("a knight[ on {N}] that stays", {}) == "a knight that stays"
    with pytest.raises(KeyError):
        fill("a knight on {N}", {})
    assert [listed(names) for names in (["a"], ["a", "b"], ["a", "b", "c"])] == [
        "a",
        "a and b",
        "a, b and c",
    ]
