"""What a coach lesson says, and that the board shows it."""

import re
from collections import Counter

import chess
import pytest

from benchmarks.coach_faults.stored import read
from spot64.api.review_coach import lesson_read
from spot64.explanations.concepts import static_exchange
from spot64.explanations.motifs.advice import job, tempting
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import JUDGEMENT
from spot64.explanations.motifs.lines import Line, Lines, after
from spot64.explanations.motifs.motif_rules import NAMES
from spot64.explanations.motifs.plain import move_words
from spot64.explanations.motifs.telling import Telling, tell
from spot64.explanations.motifs.wording import FACTS, LESSON, MOTIFS, TONES, fill, listed, motif
from tests.unit.coach_mistakes import CHECKED, MISTAKES, ROOT, explain, lesson_of

WINS = r"win .* that way|^Your move lets \w+ win |^You could have won "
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
        read = lesson_read(explain(entry), "serious")
        assert 1 + len(read.text) + bool(read.also) == len(told.sentences)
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
        sentences = [told.happened] if lesson.why == "material" else []
        # A fork says what it attacks, and the sentence after it what that wins.
        shown = next(
            (line for line in (*sentences, *told.more) if re.search(WINS, line.text)), None
        )
        if lesson.kind not in ("tactical", "missed tactic") or shown is None:
            continue
        seen += 1
        root = chess.Board(entry["fen"])
        change = _balance(after(root, shown.moves), root.turn) - _balance(root, root.turn)
        lost = lesson.kind == "tactical"
        assert change <= -1 if lost else change >= 1, (entry["site"], shown.text)
    assert seen > 50


@pytest.mark.parametrize(
    ("game", "text"),
    [
        (
            "hr4bnpwm",
            "You left your knight on d5 in danger. First, White can move the pawn from c2 to "
            "c4. There it attacks your knight on d5. Better: move your pawn from f5 to f4. If "
            "White does the same then, you can use your pawn on f4 to take the knight on g3. "
            "Also good: move your bishop from c8 to a6.",
        ),
        (
            "1m5zjihi",
            "You left your bishop on g4 under attack. You attacked White's knight on f3. White "
            "can use the pawn on h3 to take your bishop on g4 and win a pawn that way. Better: "
            "move your bishop from g4 to e6. There it is safe. Also good: move your bishop from"
            " g4 to f5 or move your bishop from g4 to h5.",
        ),
        (
            "rpzrf8yk",
            "Your pawn stopped guarding b6. You attacked White's bishop on b5. Now White can "
            "move the knight from d5 to b6. White can win a rook for a pawn that way. Better: "
            "castle on the queenside. Your pawn on a7 still guards b6. Also good: use your "
            "bishop on g6 to take the pawn on e4 or move your pawn from h7 to h5.",
        ),
        (
            "vaa06ch4",
            "There was a better move, but the coach finds no clear reason. Better: move your "
            "pawn from g2 to g3. Also good: move your queen from a4 to h4 or move your rook "
            "from a1 to c1.",
        ),
        (
            "r5urywfn",
            "You could have won a knight for a pawn. Move your pawn from f2 to f3. The knight "
            "on g4 had no safe square to go to.",
        ),
        (
            "6oaznx42",
            "There was a better move, but the coach finds no clear reason. Better: move your "
            "knight from c6 to b4. It attacks the queen on d3, so White has to respond.",
        ),
        (
            "xrzn2h4d",
            "There was a better move, but the coach finds no clear reason. White's pawn on a3 "
            "was attacking your bishop on b4. Better: use your bishop on b4 to take the knight "
            "on c3. That trades your bishop for White's knight on c3. Also good: move your "
            "bishop from b4 to d6 or move your bishop from b4 to e7.",
        ),
        (
            "5q8tchf7",
            "There was a better move, but the coach finds no clear reason. Better: move your "
            "queen from c5 to d6. Also good: move your knight from f6 to e4 or move your pawn "
            "from d5 to d4.",
        ),
        (
            "fl7asfa0",
            "You left your bishop on g3 in danger. First, Black can move the pawn from h5 to "
            "h4. There it attacks your bishop on g3. You were better. Now it is about even. "
            "Better: move your pawn from h2 to h4. There it stops Black's pawn on h5.",
        ),
        (
            "scss3c5n",
            "Your queen stopped guarding your bishop on e7. Now White can use the rook on e1 to"
            " take your bishop on e7. White can win a bishop for a pawn that way. Better: move "
            "your rook from f8 to d8. Your queen on g5 still guards your bishop on e7. Also "
            "good: move your pawn from d6 to d5 or move your pawn from g7 to g6.",
        ),
        (
            "k4g1iapp",
            "Your move lets Black threaten checkmate. Black can move the knight from b8 to c6. "
            "If you don't stop it, Black can then move the queen from c5 to b4. That is "
            "checkmate. Better: move your bishop from c1 to e3. If Black does the same then, "
            "you can use your bishop on e3 to take the queen on c5.",
        ),
        (
            "11384e14",
            "Right idea, wrong order. Now White can take back on f2 with the king from e1. "
            "First move your queen from d8 to b6. Then your bishop on c5 can take the pawn on "
            "f2, and your queen on b6 protects it.",
        ),
        (
            "7b0k1kyu",
            "Your pawn was protecting your king. Now Black can move the knight from f6 to h5. "
            "Then Black can move the queen from d8 to h4 with check. Better: use your knight on"
            " e2 to take the pawn on f4. Your pawn on g3 still blocks that line. Also good: "
            "move your pawn from d2 to d3.",
        ),
        (
            "rubbg18o",
            "Your check helped White. White can move the bishop from e3 to d2. That blocks the "
            "check and attacks your queen on b4. Better: move your knight from e7 to d5. It "
            "attacks the bishop on e3, so White has to respond. Also good: move your pawn from "
            "a5 to a4 or move your pawn from h7 to h5.",
        ),
        (
            "n9fy1zxi",
            "You could have won a rook for a bishop. Move your knight from c6 to d4. Then you "
            "threaten to use your knight on d4 to take the pawn on c2. There it would attack "
            "White's queen on e1 and White's rook on a1 at once.",
        ),
        (
            "wkc0hzao",
            "That was a good move. Only a little better: move your queen from c2 to c4.",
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
    assert "Your move lets Black get a new queen." in tell(lesson_of("0pylpukg")).text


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
        "Better: move your pawn from e2 to e4. Then Black has no checkmate."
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
    lines = Lines(choices[0], _line("e7e5", cp=60), choices=choices, offers=choices[1:])
    lesson = explain_move(board, chess.Move.from_uci("a2a3"), lines)
    offer = lesson_read(lesson, "serious").also
    assert offer
    assert offer.text == (
        "Also good: move your pawn from d2 to d4 or move your knight from g1 to f3."
    )
    assert [(move.text, move.moves) for move in offer.premises] == [
        ("d4", ["d2d4", "d7d5"]),
        ("Nf3", ["g1f3"]),
    ]


def test_the_board_draws_the_better_move_and_what_it_goes_for() -> None:
    def drawn(game: str) -> tuple[list[str], set[str]]:
        chance = tell(lesson_of(game)).chance
        assert chance
        moves = [move.uci() for move in chance.moves]
        return moves, {chess.square_name(square) for square in chance.squares}

    assert drawn("6oaznx42") == (["c6b4"], {"d3"})  # the knight attacks the queen
    assert drawn("pcgn8m4c") == (["a4c6", "f3e5"], {"c6", "e5"})  # the guard, then the pawn
    assert drawn("11384e14") == (["d8b6", "c5f2"], {"f2"})  # the right order

    # The rook attacks f6 from f1, and it isn't there before White castles.
    board = chess.Board("r1b1k2r/pppp3p/2n2n2/q7/8/8/PPPP2PP/RNBQK2R w KQkq - 0 1")
    lines = Lines(
        _line("e1g1 f6d5", cp=300),
        _line("a7a6 e1g1", cp=0),
        threat_best=_line("f1f6 a7a6", cp=400),
    )
    castles = tell(explain_move(board, chess.Move.from_uci("a2a3"), lines)).chance
    assert castles and [chess.square_name(square) for square in castles.squares] == ["f6"]


def test_a_line_of_moves_has_one_button() -> None:
    """The sentences of one line share the button of the one that shows most of it."""
    for game in ("qkx0z0b7", "5fwpae88", "zlbj5b9i"):
        read = lesson_read(lesson_of(game), "serious")
        shown = [line.moves for line in (read.headline, *read.text) if line.moves]
        assert len({tuple(moves) for moves in shown}) == len(shown)
        assert not any(a != b and b[: len(a)] == a for a in shown for b in shown)


def test_a_reason_comes_with_one_habit() -> None:
    habits = dict[str, set[str | None]]()
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        told = tell(lesson)
        assert (told.habit is None) == (lesson.kind == "fine" or lesson.why in (None, "motif"))
        habits.setdefault(str(lesson.why), set()).add(told.habit)
    # Repeating a habit helps, so the same reason never has a second way to say it.
    # Only a better move that takes something changes what to look for.
    assert habits["left"] == {
        "Next time: before you move, check that your own pieces are safe.",
        "Next time: when a piece is attacked, look for something you can take before you move it.",
    }
    assert habits["took"] == {"Next time: before you take, check what can take back."}


def _named(text: str, side: str) -> chess.Square:
    """The square of the first piece that the text gives to this side."""
    found = re.search(side + r" \w+ on ([a-h][1-8])", text)
    assert found, text
    return chess.parse_square(found[1])


def test_an_answered_question_is_true_on_the_board() -> None:
    """The player can take, the named piece takes back, and that loses something."""
    seen = 0
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        asked = tell(lesson).question
        if asked is None or tempting(lesson, lesson.best):
            continue
        seen += 1
        board = after(lesson.root, lesson.played_line[:2])
        there = lesson.played_line[1].to_square
        take = chess.Move(_named(asked.answer, "[yY]our"), there)
        assert board.is_legal(take) and board.is_capture(take), entry["site"]
        guard = chess.Move(_named(asked.answer, "'s"), there)
        assert after(board, (take,)).is_legal(guard), entry["site"]
    assert seen > 5


def test_a_better_move_that_looks_like_a_blunder_is_defended() -> None:
    """The lesson says what the opponent can take, what the player does then, and who is ahead."""
    seen = 0
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        line = tempting(lesson, lesson.best)
        if line is None or lesson.why is None:
            continue
        seen += 1
        asked = tell(lesson).question
        assert asked, entry["site"]
        there, (capture, answer) = after(lesson.root, line.moves[:1]), line.moves[1:3]
        lost = there.piece_type_at(capture.to_square)
        assert there.is_capture(capture) and lost
        assert asked.text == f"Doesn't that lose my {chess.piece_name(lost)}?"
        assert f"your {chess.piece_name(lost)} on {chess.square_name(capture.to_square)}" in (
            asked.answer
        )
        now = after(there, (capture,))
        assert f"Then you can {move_words(now, answer, lesson.root.turn)}." in asked.answer
        if "has no safe square then" in asked.answer:
            # It is attacked too. A piece that only can't move is in no danger.
            then = after(now, (answer,))
            then.turn = lesson.root.turn
            assert _wins(then, capture.to_square), entry["site"]
        ahead = "you are better" in asked.answer or "you are winning" in asked.answer
        assert not ahead or line.win > 0.5, entry["site"]
    assert seen >= 5


def _wins(board: chess.Board, square: chess.Square) -> bool:
    """Whether the side to move wins something on this square."""
    return any(
        static_exchange(board, capture) >= 1
        for capture in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square])
    )


def test_what_the_better_move_does_is_true_on_the_board() -> None:
    seen = Counter[str]()
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        if lesson.kind == "fine":
            continue
        root, reply = lesson.root, lesson.played_line[1]
        for move in (line[0] for line in (lesson.best_line, *lesson.others)):
            does = job(lesson, move)
            if does is None:
                continue
            seen[does.key] += 1
            there = after(root, (move,))
            named = [chess.parse_square(s) for s in re.findall(r"[a-h][1-8]", str(does.facts))]
            replay = next((line for line in lesson.replays if line[0] == move), ())
            match does.key:
                case "moves away":
                    assert not _wins(there, move.to_square), entry["site"]
                case "makes room":
                    step = chess.Move(named[0], does.squares[0])
                    now = after(root, replay[:2])
                    assert now.is_legal(step), entry["site"]
                    assert not _wins(after(now, (step,)), step.to_square), entry["site"]
                case "now guards" | "guards":
                    assert named[0] in there.attacks(move.to_square), entry["site"]
                case "still guards":
                    assert named[0] in there.attacks(named[-1]), entry["site"]
                case "still blocks":
                    assert there.piece_at(named[0]) == root.piece_at(named[0]), entry["site"]
                case "blocks way":
                    assert move.to_square in chess.SquareSet(chess.between(*named)), entry["site"]
                case "stands before":
                    assert chess.square_file(move.to_square) == chess.square_file(named[0])
                    assert not there.is_legal(reply), entry["site"]
                case "opens way":
                    assert there.piece_type_at(named[0]) == chess.BISHOP
                    assert len(there.attacks(named[0])) > len(root.attacks(named[0]))
                case "trades":
                    taken = root.piece_type_at(move.to_square)
                    assert root.is_capture(move) and taken
                    assert VALUE[taken] == VALUE[root.piece_type_at(move.from_square) or 0]
                case "removes":
                    assert root.is_capture(move) and move.to_square == named[0]
                case "wins it":
                    prize = VALUE[root.piece_type_at(move.to_square) or 0]
                    assert static_exchange(root, move) >= prize, entry["site"]
                case "gives no time":
                    assert there.is_check() and not there.is_legal(reply), entry["site"]
                case "no check":
                    assert not there.gives_check(reply), entry["site"]
                case "attacks" | "attacks both" | "attacks and gains time":
                    for square in named:
                        assert square in there.attacks(move.to_square), entry["site"]
                case "attacks only" | "attacks nothing":
                    now = after(root, replay[:2])
                    hit = now.attacks(named[0]) & now.occupied_co[root.turn]
                    assert len(hit) == (does.key == "attacks only"), entry["site"]
                case "stays safe":
                    now = after(root, replay[:2]) if lesson.why not in ("into", "took") else there
                    passed = now.copy(stack=False)
                    passed.turn = not root.turn
                    assert not _wins(passed, named[0]), entry["site"]
                case "punishes":
                    now = after(root, replay[:2])
                    assert now.is_capture(replay[2]) and named[-1] == replay[2].to_square
                    assert static_exchange(now, replay[2]) >= 1, entry["site"]
                case "direct":
                    path = [m for m in lesson.played_line[::2] if m.to_square == move.to_square]
                    assert path, entry["site"]
                case "castles" | "develops" | "no mate":
                    pass
                case _:
                    raise AssertionError(f"no check for {does.key}")
    assert len(seen) >= 20


def test_a_tone_changes_the_words_and_never_a_fact() -> None:
    """Every tone has every sentence, with the same facts, moves and squares."""
    assert not FACTS.keys() & LESSON["serious"].keys()

    def facts(template: str) -> set[str]:
        found = set(re.findall(r"\{[^}]+\}", template)) - {"{Foe}"}
        return {"{do}" if fact in ("{done}", "{Do}") else fact for fact in found}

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
            told = tell(lesson, tone)
            asked = told.question
            text = (
                f"{told.text} {told.habit or ''} {f'{asked.text} {asked.answer}' if asked else ''}"
            )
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
        _line("d1f3 g8h6", cp=200),
        threat_best=_line("h6g4 d1g4 h5g4 b1c3", cp=600),
    )
    told = tell(explain_move(chess.Board(fen), chess.Move.from_uci("a7a6"), lines))
    assert told.text == (
        "Threaten to win the queen for a knight first. "
        "Move your knight from g8 to h6. Then your knight on h6 can go to g4 and win the queen "
        "for a knight, so White has to respond. "
        "Your move gave White time to move the queen from d1 to f3."
    )


def test_a_pawn_can_threaten_to_become_a_knight() -> None:
    fen = "8/4Pk2/8/8/8/3q4/7P/K7 w - - 0 1"
    lines = Lines(
        _line("a1b2 d3d4", cp=300),
        _line("d3d4 a1b2", cp=0),
        threat_best=_line("e7e8n f7f8 b2a3 f8f7", cp=400),
    )
    told = tell(explain_move(chess.Board(fen), chess.Move.from_uci("h2h3"), lines))
    assert "Threaten to win a knight for a pawn first." == told.happened.text
    assert "Then your pawn on e7 can become a knight" in told.text


@pytest.mark.parametrize(
    ("game", "text"),
    [
        ("2vajp8xl", "take your knight on e4 and win a pawn that way"),  # the knight is won back
        ("0pylpukg", "Your move lets Black get a new queen."),  # the pawn is only the start
        ("aqqqx7db", "take your rook on a8 and win a rook for a pawn that way"),
    ],
)
def test_a_piece_left_under_attack_comes_with_the_real_loss(game: str, text: str) -> None:
    assert text in tell(lesson_of(game)).text


def test_a_lesson_is_short() -> None:
    """At most 70 words after the headline, and in most lessons 50, without the other moves that
    were good too."""
    long = 0
    for entry in (*MISTAKES, *CHECKED):
        told = tell(explain(entry))
        offers = LESSON["serious"]["also"].split("{")[0]
        words = " ".join(line.text for line in told.more if not line.text.startswith(offers))
        assert len(words.split()) <= 70, words
        long += len(words.split()) > 50
    assert long <= 20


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


def test_a_pinned_piece_is_said_to_be_stuck() -> None:
    """After Be3 the rook comes to e8, and the king is on e1. The bishop has squares to go to."""
    lesson = lesson_of("ayxflpm0")
    text = tell(lesson).text
    assert "It attacks your bishop on e3. Your king stands behind it, so it can't get away." in text
    assert after(lesson.root, lesson.played_line[:2]).is_pinned(lesson.root.turn, chess.E3)
    assert not after(lesson.root, lesson.played_line[:1]).is_pinned(lesson.root.turn, chess.E3)


def test_a_long_trade_names_only_the_biggest_piece() -> None:
    assert "win the queen for less that way" in tell(lesson_of("7hvhc1t7")).text


def test_a_free_piece_matters_more_than_a_lost_pawn() -> None:
    """17...d4 loses a pawn, and 17...gxf6 takes a bishop that nothing guards."""
    fen = "4rrk1/pq3ppp/2p1bB2/3p4/1b6/1BN5/PPP1QPPP/3RR1K1 b - - 0 17"
    lines = Lines(
        _line("g7f6 e2f3 g8g7 f3g3 g7h8 g3h4 b4e7 c3e2 f8g8 h2h3", cp=-45),
        _line("f6d4 c6c5 d4e3 b4c3 b2c3 b7c7 b3c4 e6c4 e2c4", cp=450),
    )
    lesson = explain_move(chess.Board(fen), chess.Move.from_uci("d5d4"), lines)
    assert lesson.kind == "missed tactic"
    assert tell(lesson).happened.text == "You could have won a bishop."


def test_a_target_is_what_the_reply_goes_for() -> None:
    """The bishop attacks the knight on d3. The queens are only traded on the way."""
    assert "target is your queen" not in tell(lesson_of("m2npft6y")).text
    seen = 0
    for entry in (*MISTAKES, *read(ROOT / "benchmarks/coach_faults/check.json")):
        lesson = explain(entry)
        named = re.search(r"The target is your \w+ on ([a-h][1-8])", tell(lesson).text)
        if named is None:
            continue
        seen += 1
        before = after(lesson.root, lesson.played_line[:1])
        there = after(lesson.root, lesson.played_line[:2])
        square = chess.parse_square(named[1])
        attackers = there.attackers(not lesson.root.turn, square)
        assert len(attackers) > 0 and attackers != before.attackers(not lesson.root.turn, square)
    assert seen > 0


def test_the_habit_fits_how_the_chance_was_missed() -> None:
    def next_time(game: str) -> str | None:
        return tell(lesson_of(game)).habit

    assert next_time("am10l4s5") == "Next time: look at every piece you can take before you move."
    assert next_time("rb0xcaov") == "Next time: look at every check you can give before you move."
    assert next_time("r5urywfn") == (
        "Next time: look first for moves that force a reply, and check what comes next."
    )


def test_a_pushed_pawn_that_is_taken_was_no_trade() -> None:
    assert tell(lesson_of("4kk1rudp")).habit == (
        "Next time: count the attackers and the guards on a square before you move there."
    )


def test_the_drawing_marks_the_piece_that_the_text_names() -> None:
    entries = read(ROOT / "benchmarks/coach_faults/check.json")
    lesson = explain(next(entry for entry in entries if entry["site"].endswith("rzqpkm3h")))
    told = tell(lesson)
    assert "It attacks your pawn on g3." in told.text
    assert told.threat is not None
    assert chess.G3 in told.threat.squares
