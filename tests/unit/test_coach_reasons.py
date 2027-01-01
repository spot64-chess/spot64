"""The reference lessons: which reason each of them gives, and what it must not say."""

import re

import chess
import pytest

from benchmarks.coach_faults.count import FOLDER
from benchmarks.coach_faults.stored import lines_from, read
from spot64.explanations.motifs.change import (
    attacked,
    check_answered,
    escapes,
    lost_guard,
    opens_lines,
    other_piece,
    played_next,
    still_works,
    too_early,
    walks_into,
)
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import Why, kind_of
from spot64.explanations.motifs.lines import FORCED_MATE, Line, Lines, after, decided
from spot64.explanations.motifs.material import gain, settled, won
from spot64.explanations.motifs.search import _complete
from spot64.explanations.motifs.telling import tell
from spot64.explanations.motifs.threats import read_threat
from tests.unit.coach_mistakes import CHECKED, MISTAKES, entry_of, explain, lesson_of

LOST = "That changed little: {} was winning already."
NONE = "There was a better move, but the coach finds no clear reason."


@pytest.mark.parametrize(
    ("game", "why", "says"),
    [
        ("88id0ogy", None, NONE),
        ("n9fy1zxi", "material", "You could have won a rook for a bishop."),
        ("ge2p3nb9", "material", "Your move lets Black win a rook and a pawn."),
        ("lt94gl52", None, LOST.format("White")),
        ("qn5tkwfp", None, LOST.format("White")),
        ("8t0sgc4p", None, NONE),
        ("1hioe8uf", None, NONE),
        ("2hd11apg", "undone", "You could have opened lines for your queen and bishop."),
        ("l0txwila", None, LOST.format("Black")),
        ("dh55n5xj", "material", "Your move lets White win a pawn."),
        ("rubbg18o", "check", "Your check helped White."),
        ("k4g1iapp", "mate threat", "Your move lets Black threaten checkmate."),
        ("hr3699v2", "undone", "Your knight stopped guarding e7."),
        ("v5czbxap", None, LOST.format("Black")),
        ("p0j9myl6", "check", "Your check helped White."),
        ("ouq9iixh", None, NONE),
        ("11384e14", "early", "Right idea, wrong order."),
        ("kflqun9h", "check", "Your check helped Black."),
        ("7b0k1kyu", "undone", "Your pawn was protecting your king."),
        ("ujejr1i3", "exposed", "You left your queen on b8 in danger."),
        ("hr4bnpwm", "exposed", "You left your knight on d5 in danger."),
        ("i6dbw2o6", None, LOST.format("Black")),
        ("lxd52sl9", None, "That was a good move."),
        ("gafmatda", "took", "You took a protected pawn."),
        ("2zkt7eif", "left", "You left your bishop on c6 under attack."),
        ("x08zu5eo", "answer", "Your move lets Black chase your knight away."),
        ("5fwpae88", "into", "Your pawn isn't safe on d4."),
        ("pcgn8m4c", "only guard", "You could have taken the pawn's only guard."),
        ("zoa88ygg", "early", "Right idea, wrong order."),
        ("qis21hw9", "piece", "Take with the pawn, not the king."),
        ("gi73zlzs", "into", "Your pawn isn't safe on d4."),
        ("m9s6y9uy", "threat", "Chase White's knight away first."),
        ("hsu2jtnf", "exposed", "You left your bishop on d3 in danger."),
        ("d0osx3i0", "exposed", "You left your queen on g4 in danger."),
        ("2sngcas6", None, NONE),
        ("56xjys3w", "undone", "Your pawn stopped guarding e5."),
        ("qkx0z0b7", "undone", "Your knight stopped guarding d5."),
        ("s9ih7c9d", "exposed", "You left your bishop on c8 in danger."),
        ("4p5b62c2", "trade", "Your trade put White's pawn on e5."),
        ("0g2vusej", "undone", "Your knight was blocking a line to your queen."),
        ("3qbhhefc", "escaped", "You let White's bishop escape."),
        ("nbecvc8m", None, NONE),
        ("kdv3vxc1", "answer", "Your move lets White chase your queen away."),
    ],
)
def test_a_reference_lesson_gives_the_checked_reason(game: str, why: Why, says: str) -> None:
    lesson = lesson_of(game)
    assert (lesson.why, tell(lesson).happened.text) == (why, says)


def test_a_move_is_called_good_only_close_to_the_best_one() -> None:
    """The lessons offered these three, which a search of their own puts further behind."""
    for game, move in (("n9fy1zxi", "d6d5"), ("p0j9myl6", "f6e4"), ("7b0k1kyu", "d2d4")):
        assert chess.Move.from_uci(move) not in {line[0] for line in lesson_of(game).others}
    assert any(explain(entry).others for entry in CHECKED)


@pytest.mark.parametrize(
    ("game", "moves", "squares"),
    [
        ("k4g1iapp", ["b8c6", "c5b4"], ["c3"]),  # the knight, then mate on the king
        ("hr3699v2", ["e1e7"], ["e7", "f7"]),  # the square that the knight guarded, and a check
        ("7b0k1kyu", ["f6h5", "d8h4"], ["e1"]),
        ("kflqun9h", ["d6d5"], ["c4"]),
        ("hr4bnpwm", ["c2c4"], ["d5"]),  # the pawn, and the knight that it attacks
        ("ge2p3nb9", ["b4b2", "b2a1"], ["a1", "b2", "c3", "e1"]),
        ("2hd11apg", None, None),  # what the better move does
        ("11384e14", None, None),
        ("88id0ogy", None, None),  # no reason
    ],
)
def test_the_board_shows_what_the_move_allows(
    game: str, moves: list[str] | None, squares: list[str] | None
) -> None:
    drawn = tell(lesson_of(game)).threat
    if moves is None or squares is None:
        assert drawn is None
    else:
        assert drawn and [move.uci() for move in drawn.moves] == moves
        assert sorted(chess.square_name(square) for square in drawn.squares) == squares


def test_a_drawn_threat_can_be_played() -> None:
    """The second move is the opponent's next one, whatever the player does in between."""
    drawn = 0
    for entry in (*MISTAKES, *CHECKED):
        lesson = explain(entry)
        threat = tell(lesson).threat
        if threat is None:
            continue
        drawn += 1
        board = after(lesson.root, (lesson.played,))
        for move in threat.moves:
            board.turn = not lesson.root.turn
            assert board.is_pseudo_legal(move), entry["site"]
            board.push(move)
    assert drawn > 90


def test_danger_that_was_there_comes_before_the_reason() -> None:
    checked = tell(lesson_of("88id0ogy")).more[0].text
    assert checked == "White's rook on d8 was checking your king."
    attack = tell(lesson_of("8t0sgc4p")).more[0].text
    assert attack == "White's rook on c1 was attacking your queen on c4."


def test_a_decided_game_still_gets_a_lesson_about_a_mate() -> None:
    move = (chess.Move.from_uci("e2e4"),)
    assert decided(Line(move, cp=-300), Line(move, cp=600)) == "lost"
    assert decided(Line(move, cp=700), Line(move, cp=-500)) == "won"
    # From a won game to an even one is a real mistake, and so is a mate.
    assert decided(Line(move, cp=700), Line(move, cp=0)) is None
    assert decided(Line(move, cp=-600), Line(move, mate=2)) is None
    assert decided(Line(move, mate=3), Line(move, cp=-900)) is None


def _move(uci: str) -> chess.Move:
    return chess.Move.from_uci(uci)


def test_a_threat_works_only_if_the_player_has_nothing_to_take_first() -> None:
    """c4 attacks the knight on d5. After f4 the pawn there takes the knight on g3 instead."""
    lesson = lesson_of("hr4bnpwm")
    root, played, reply = lesson.root, lesson.played, lesson.played_line[1]
    lines = lines_from(entry_of("hr4bnpwm")["300000"])
    threat = read_threat(after(root, (played, reply)), lines.answer_played)
    assert threat
    assert not still_works(root, _move("f5f4"), played, reply, threat)
    # After a move that changes nothing, c4 attacks the knight just the same.
    assert still_works(root, _move("h7h6"), played, reply, threat)
    # Once the knight has left, there is nothing to attack.
    assert not still_works(root, _move("d5f6"), played, reply, threat)


def test_a_mate_still_threatens_only_if_it_is_mate() -> None:
    lesson = lesson_of("k4g1iapp")
    assert lesson.answer and lesson.answer.mate == 1 and lesson.answer.worth == FORCED_MATE
    # With the pawn on a3, the queen on b4 doesn't mate.
    args = (lesson.played, lesson.played_line[1], lesson.answer)
    assert not still_works(lesson.root, _move("a2a3"), *args)


def test_a_guard_that_a_good_move_gives_up_too_is_no_reason() -> None:
    """The knight leaves f5, and the rook goes to e7 with check."""
    lesson = lesson_of("hr3699v2")
    line, again = lesson.lost, lesson.replays
    found = lost_guard(lesson.root, lesson.played, (_move("h8d8"),), line, None, again)
    assert found and chess.square_name(found.about) == "e7"
    left = (_move("f5h4"), *again[0][1:2], _move("f7f8"))
    assert lost_guard(lesson.root, lesson.played, (left[0],), line, None, (left,)) is None


def test_a_check_that_is_blocked_without_an_attack_is_no_reason() -> None:
    board = chess.Board("rnbqkbnr/ppp2ppp/8/3pp3/4P3/3P4/PPP2PPP/RNBQKBNR b KQkq - 0 3")
    check = _move("f8b4")
    assert check_answered(board, check, _move("c2c3")) == (chess.BISHOP, chess.B4)
    assert check_answered(board, check, _move("b1c3")) is None
    assert check_answered(board, check, _move("e1e2")) is None


def test_a_capture_came_too_early_only_if_the_best_move_makes_it_work() -> None:
    lesson = lesson_of("11384e14")
    assert too_early(lesson.root, lesson.played, _move("d8b6"))
    assert not too_early(lesson.root, lesson.played, _move("h7h6"))
    # A check only stops the recapture for one move.
    board = chess.Board("4k3/3p4/2n5/8/3P4/8/8/3QKB2 w - - 0 1")
    assert not too_early(board, _move("d4d5"), _move("f1b5"))


def test_lines_open_only_when_another_pawn_could_take() -> None:
    lesson = lesson_of("2hd11apg")
    opened = opens_lines(lesson.root, _move("b2c3"), _move("d2c3"))
    assert opened and [kind for kind, _ in opened.pieces] == [chess.QUEEN, chess.BISHOP]
    assert opens_lines(lesson.root, _move("d2c3"), _move("b2c3")) is None
    assert opens_lines(lesson.root, _move("e1g1"), _move("d2c3")) is None


def test_a_piece_attacks_what_it_can_take_with_a_gain() -> None:
    """The rook attacks a pawn that is protected and a knight that isn't."""
    board = chess.Board("4k3/8/2p5/3p3R/8/8/8/4K2n w - - 0 1")
    assert attacked(board, chess.H5) == ((chess.KNIGHT, chess.H1),)


def test_a_missed_win_has_to_hold_against_every_good_defence() -> None:
    """The pawn takes a knight. One defence wins it back, so the lesson claims no knight."""
    root = chess.Board("4k3/8/8/3n4/4P3/8/8/4K3 w - - 0 1")
    wins, quiet = ("e4d5", "e8e7"), ("e4d5", "e8d7")
    lines = [tuple(_move(uci) for uci in line) for line in (wins, quiet)]
    best, reply = Line(lines[0], cp=300), Line((_move("d5b4"),), cp=0)
    assert kind_of(root, _move("e1e2"), best, reply, lines) == "missed tactic"
    lost = tuple(_move(uci) for uci in ("e1d2", "d5b4"))
    assert kind_of(root, _move("e1e2"), best, reply, (*lines, lost)) == "positional"


def test_a_guard_is_kept_only_where_a_piece_still_stands() -> None:
    """The better move can be the guarded piece leaving. Then nothing is guarded there."""
    seen = 0
    for entry in (*MISTAKES, *CHECKED, *read(FOLDER / "check.json")):
        lesson = explain(entry)
        for keeper, square in re.findall(
            r"(?:on ([a-h][1-8])|There it) still guards (?:your \w+ on )?([a-h][1-8])",
            tell(lesson).text,
        ):
            seen += 1
            board = after(lesson.root, (lesson.best,))
            start = chess.parse_square(keeper) if keeper else lesson.best.to_square
            assert chess.parse_square(square) in board.attacks(start), entry["site"]
            assert lesson.best.from_square != chess.parse_square(square), entry["site"]
    assert seen > 10


def test_lost_or_won_material_is_the_reason_only_if_the_good_moves_differ() -> None:
    seen = 0
    for entry in (*MISTAKES, *read(FOLDER / "check.json")):
        lesson = explain(entry)
        if lesson.why != "material":
            continue
        seen += 1
        side = lesson.root.turn
        others = [gain(lesson.root, line, side) for line in lesson.others]
        if lesson.kind == "tactical":
            assert all(other > gain(lesson.root, lesson.played_line, side) for other in others)
        else:
            assert all(other >= 1 for other in others)
    assert seen > 35


def test_a_position_that_is_mate_either_way_is_not_called_good() -> None:
    root = chess.Board("k7/8/8/8/8/1q6/2r5/K6N w - - 0 1")
    lines = Lines(
        Line((_move("h1g3"), _move("b3b2")), mate=-1),
        Line((_move("b3b2"),), mate=1),
    )
    told = tell(explain_move(root, _move("h1f2"), lines))
    assert told.happened.text == LOST.format("Black")


def test_a_check_leaves_no_king_to_take() -> None:
    """The pawn becomes a queen with check. The next move can't take the king."""
    root = chess.Board("4k3/7p/8/8/8/8/3N2p1/R3K3 b - - 0 1")
    best = tuple(_move(uci) for uci in ("g2g1q", "e1e2", "g1a1", "d2f3", "h7h6"))
    lines = Lines(Line(best, cp=900), Line((_move("e1f2"), _move("h6h5")), cp=0))
    assert "take the king" not in tell(explain_move(root, _move("h7h6"), lines)).text


def test_an_attack_that_the_opponent_can_ignore_is_no_reason() -> None:
    """The best move attacks the queen, and Black gives a check first."""
    lesson = lesson_of("x5gszz4i")
    target = attacked(after(lesson.root, (lesson.best,)), lesson.best.to_square)[0]
    assert lesson.best_line[1].from_square != target[1]
    assert lesson.why is None and lesson.threat is None


def test_a_lost_piece_has_to_be_lost_whatever_the_player_answers() -> None:
    """The pawn attacks the knight. One answer saves it, so the lesson claims no knight."""
    root = chess.Board("4k3/8/8/3p4/4N3/8/8/4K3 w - - 0 1")
    ways = [
        tuple(_move(uci) for uci in line)
        for line in (("e1d1", "e8e7", "d1c1", "d5e4", "c1b1"), ("e1d1", "e8e7", "e4c3", "d5d4"))
    ]
    best, reply = Line((_move("e4c3"), _move("d5d4")), cp=300), Line(ways[0][1:], cp=0)
    assert kind_of(root, ways[0][0], best, reply, escapes=ways[:1]) == "tactical"
    assert kind_of(root, ways[0][0], best, reply, escapes=ways) == "positional"


def test_a_trade_that_a_beginner_cannot_judge_is_not_listed() -> None:
    """A rook and two pawns for two pieces: who is ahead?"""
    root = chess.Board("r3k3/pp6/8/8/8/8/8/2B1K1N1 w - - 0 1")
    pieces = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert won(root, pieces, chess.WHITE) == "the better side of a trade"
    rook = chess.Board("4k3/pp6/8/8/8/8/8/2B1K3 w - - 0 1")
    assert won(root, rook, chess.WHITE) == "a rook for a knight"


def test_a_guard_counts_only_if_the_square_needed_it() -> None:
    """The knight guarded the bishop on c6 with three others, and d5 as the one that mattered."""
    lesson = lesson_of("qkx0z0b7")
    assert lesson.undone and chess.square_name(lesson.undone.about) == "d5"
    assert "c6" not in tell(lesson).happened.text


def test_an_attack_that_was_there_before_is_no_reason() -> None:
    """The bishop attacked the rook on a8 from b7 already, and the other one the one on g4."""
    for game in ("3qbhhefc", "4p5b62c2"):
        assert lesson_of(game).answer is None


def test_a_piece_that_is_taken_next_has_not_escaped() -> None:
    root = chess.Board("4k3/8/3b4/8/8/6B1/8/4K3 w - - 0 1")
    takes, waits = _move("g3d6"), _move("e1f2")
    assert escapes(root, (waits, _move("d6b4")), (takes,)) == (chess.BISHOP, chess.D6)
    assert escapes(root, (waits, _move("d6g3"), _move("f2g3")), (takes,)) is None


def test_a_line_is_read_to_the_end_of_an_exchange() -> None:
    """The tenth half-move takes a rook. It counts once the next move is known to take nothing."""
    root = chess.Board("r3k3/8/8/8/8/8/8/R3K3 w Qq - 0 1")
    quiet = ("e1e2", "e8e7", "e2e3", "e7e6", "e3e4", "e6d6", "e4f4", "d6c6", "f4g4")
    line = tuple(_move(uci) for uci in (*quiet, "a8a1"))
    assert settled(root, line) == 10
    assert gain(root, line, chess.WHITE) == 0  # nobody knows how it goes on
    assert gain(root, (*line, _move("g4g5")), chess.WHITE) == -5
    knight = chess.Board("r3k3/8/8/8/8/1N6/8/R3K3 w Qq - 0 1")
    back = (*line, _move("b3a1"), _move("c6c5"))
    assert settled(knight, back) == 11
    assert gain(knight, back, chess.WHITE) == 0  # a rook for a rook


def test_a_pawn_at_the_end_of_a_line_is_no_proof() -> None:
    root = chess.Board("r3k3/8/8/8/8/8/P7/4K3 w q - 0 1")
    quiet = ("e1e2", "e8e7", "e2e3", "e7e6", "e3e4", "e6d6", "e4f4", "d6c6", "f4g4", "a8a2")
    line = tuple(_move(uci) for uci in (*quiet, "g4g5"))
    assert gain(root, line, chess.WHITE) == 0


def test_a_loss_is_not_told_bigger_than_it_is() -> None:
    """The rook is lost for a bishop, whatever the first exchange looks like."""
    told = tell(lesson_of("fguqzzkh")).text
    assert "win a rook and a pawn for a bishop" in told


def test_a_line_that_stops_at_a_capture_is_not_complete() -> None:
    root = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    waits = ["e1e2", "e8e7", "e2e1", "e7e8"] * 2
    ends = [_move(uci) for uci in (*waits, "e1e2", "d5e4")]
    assert not _complete(root, ends)
    assert _complete(root, [*ends, _move("e2e3")])
    assert not _complete(root, ends[:9])


def test_the_right_piece_has_to_take_the_same_piece() -> None:
    """The knight goes to the empty square that the pawn takes in passing."""
    root = chess.Board("4k3/8/8/3pP3/2N5/8/8/4K3 w - d6 0 1")
    assert not other_piece(root, _move("e5d6"), (_move("c4d6"),))
    root = chess.Board("4k3/8/3p4/4P3/2N5/8/8/4K3 w - - 0 1")
    assert other_piece(root, _move("e5d6"), (_move("c4d6"),))


def test_a_new_queen_is_not_called_an_unsafe_pawn() -> None:
    root = chess.Board("r5k1/3P4/8/8/8/6P1/3B1PKP/8 w - - 0 1")
    assert not walks_into(root, _move("d7d8q"), _move("a8d8"))
    assert walks_into(root, _move("d2a5"), _move("a8a5"))


def test_the_same_move_later_counts_only_as_the_next_one() -> None:
    """The best move moves the piece away, and another one takes in the end."""
    root = chess.Board("3rk3/3p4/8/8/3R4/8/3Q4/4K3 w - - 0 1")
    line = tuple(_move(uci) for uci in ("d4b4", "d8c8", "d2d4", "c8b8", "d4d7"))
    assert not played_next(root, line, _move("d4d7"))
    line = tuple(_move(uci) for uci in ("d2d3", "d8c8", "d4d7"))
    assert played_next(root, line, _move("d4d7"))
