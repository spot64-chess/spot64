"""Chess concept library: one positive and one negative position per concept."""

from __future__ import annotations

import re

import chess
import pytest

from spot64.explanations.concepts import (
    ConceptFact,
    compensation,
    initiative,
    intent_concepts,
    makes_threat,
    move_concepts,
    position_concepts,
    prophylaxis,
    sacrifice,
    static_exchange,
)

# (concept, FEN, square the fact names) — every FEN is a legal position.
POSITION_POSITIVE = [
    ("hanging_piece", "4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1", "d5"),
    ("trapped_piece", "r5k1/B1p5/1p6/8/8/8/8/6K1 w - - 0 1", "a7"),
    ("back_rank_weakness", "6k1/5ppp/8/8/8/8/8/4R1K1 w - - 0 1", "g8"),
    ("overloading", "k7/3q4/8/1n6/8/7b/8/1R4KR w - - 0 1", "d7"),
    # A king can be overloaded, and a rook trade that wins a pawn counts.
    ("overloading", "3rk3/5p2/8/8/2B5/8/8/3RK3 w - - 0 1", "e8"),
    # The knight on f4 is pinned, so only the queen guards h3.
    ("overloading", "5k2/3q4/8/1n6/5n2/7b/8/KR3R1R w - - 0 1", "d7"),
    # The pawn on d7 is pinned and cannot take back.
    ("hanging_piece", "3k4/3p4/4b3/8/8/4Q3/8/3RK3 w - - 0 1", "e6"),
    ("passed_pawn", "4k3/8/8/3P4/8/8/8/4K3 w - - 0 1", "d5"),
    # The rear tripled pawn is passed too: only enemy pawns count.
    ("passed_pawn", "7k/8/2n5/2P5/2P5/2P5/8/7K w - - 0 1", "c3"),
    ("isolated_pawn", "4k3/8/8/8/3P4/8/PP6/4K3 w - - 0 1", "d4"),
    ("doubled_pawns", "4k3/8/8/8/8/2P5/2P5/4K3 w - - 0 1", "c3"),
    ("backward_pawn", "4k3/8/8/2p5/2P1P3/3P4/8/4K3 w - - 0 1", "d3"),
    ("blockade", "4k3/8/3n4/3P4/8/8/8/4K3 w - - 0 1", "d6"),
    ("outpost", "4k3/8/8/3N4/4P3/8/8/4K3 w - - 0 1", "d5"),
    ("weak_square", "4k3/8/8/8/4P3/8/8/4K3 w - - 0 1", "d5"),
    ("bad_bishop", "4k3/8/4p3/3pP3/3P4/8/8/2B1K3 w - - 0 1", "c1"),
    ("open_file", "6k1/pppp1ppp/8/8/8/8/PPPP1PPP/4RK2 w - - 0 1", "e1"),
    ("half_open_file", "4k3/pppppppp/8/8/8/8/PPPP1PPP/4RK2 w - - 0 1", "e1"),
    (
        "space",
        "r1bqkb1r/pp1n1ppp/2n1p3/2ppP3/3P1P2/2P2N2/PP4PP/RNBQKB1R b KQkq - 0 1",
        "e5",
    ),
]

POSITION_NEGATIVE = [
    ("hanging_piece", "4k3/8/4p3/3n4/8/8/8/3RK3 w - - 0 1"),  # defended, rook attacks
    # The knight on e7 is pinned and cannot take the queen.
    ("hanging_piece", "4k3/4n3/8/5Q2/8/8/8/4R2K b - - 0 1"),
    ("trapped_piece", "r6k/8/8/8/8/B7/8/K7 w - - 0 1"),  # pinned: the pin is the fact
    ("back_rank_weakness", "6k1/5ppp/8/8/8/8/8/6K1 w - - 0 1"),  # no mate there now
    ("half_open_file", "4k3/pppppppp/8/8/8/8/PPP1PPPP/4K3 w - - 0 1"),  # no rook on it
    ("trapped_piece", "r5k1/B7/8/8/8/8/8/6K1 w - - 0 1"),  # the bishop can escape
    ("back_rank_weakness", "6k1/5pp1/7p/8/8/8/8/4R1K1 w - - 0 1"),  # h7 is free
    ("overloading", "k7/3q4/8/1n6/6p1/7b/8/1R4KR w - - 0 1"),  # two defenders
    ("overloading", "k7/3q4/8/1n6/8/7b/1R5R/1Q4KR w - - 0 1"),  # the recapture loses the queen
    # A queen trade that wins only a pawn is no overload.
    ("overloading", "r1bqk2r/p4ppp/8/4p3/1nB5/8/PPP2PPP/R2QK2R w KQkq - 0 12"),
    ("passed_pawn", "4k3/2p5/8/3P4/8/8/8/4K3 w - - 0 1"),
    ("isolated_pawn", "4k3/8/8/8/3P4/4P3/8/4K3 w - - 0 1"),
    ("doubled_pawns", "4k3/8/8/8/8/3P4/2P5/4K3 w - - 0 1"),
    ("backward_pawn", "4k3/8/8/8/2P1P3/3P4/8/4K3 w - - 0 1"),  # no pawn controls d4
    ("backward_pawn", "7k/8/3p4/3P4/8/8/8/7K w - - 0 1"),  # isolated, so not backward
    # Bg7, Nf6 and f6 save the rook; dxc6 saves the queen.
    ("trapped_piece", "rnbqkbnr/pppppp1p/6p1/8/8/1P6/PBPPPPPP/RN1QKBNR b KQkq - 1 2"),
    ("trapped_piece", "r1bqkbnr/pppppp2/2N4p/6p1/4P3/8/PPPP1PPP/RNBQKB1R b KQkq - 0 4"),
    ("blockade", "4k3/8/4n3/3P4/8/8/8/4K3 w - - 0 1"),
    ("outpost", "4k3/2p5/8/3N4/4P3/8/8/4K3 w - - 0 1"),  # c7-c6 can drive it away
    ("weak_square", "4k3/2p1pp2/8/8/4P3/8/8/4K3 w - - 0 1"),
    ("bad_bishop", "4k3/8/4p3/3pP3/3P4/8/8/3BK3 w - - 0 1"),  # light bishop
    ("open_file", chess.STARTING_FEN),
    ("half_open_file", "4k3/pppppppp/8/8/8/8/PPPPPPPP/3RK3 w - - 0 1"),
    ("space", chess.STARTING_FEN),
]

SKEWER_STAYS = "8/k4n2/3p1p2/3r3n/8/3P3P/2B2PP1/7K w - - 0 1"
SKEWER_GUARDED = "2kr3r/p1p1b2p/2p1p3/P3Pp2/1P3R2/2P3P1/2bN3P/R1B3K1 b - - 0 23"

# (concept, FEN, move, square the fact names)
MOVE_POSITIVE = [
    ("fork", "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7", "a8"),
    ("skewer", "8/6r1/8/4k3/8/8/8/2B1K3 w - - 0 1", "c1b2", "g7"),
    # The check Bb7+ only delays the fork.
    ("fork", "r1b1r3/6k1/8/1N6/8/P3P3/7P/7K w - - 0 1", "b5c7", "e8"),
    # The check Ng3+ only delays the skewer.
    # The front rook may stay: then it is the piece taken.
    ("skewer", SKEWER_STAYS, "c2b3", "f7"),
    # The knight uncovers the rook: a discovered skewer.
    ("skewer", "4r3/8/8/4k3/8/8/4N3/4R1K1 w - - 0 1", "e2c1", "e8"),
    # Bb7+ Kg1 Nf3+: two checks in a row only delay the fork.
    ("fork", "r1b1r3/6k1/8/1N6/7n/P3P3/7P/7K w - - 0 1", "b5c7", "e8"),
    ("discovered_attack", "4q1k1/8/8/8/8/8/4N3/4R1K1 w - - 0 1", "e2c3", "e8"),
    ("discovered_check", "4k3/8/8/8/8/8/4N3/4R1K1 w - - 0 1", "e2c3", "e8"),
]

MOVE_NEGATIVE = [
    ("fork", "r2qk3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7"),  # Qxc7
    ("skewer", "7k/6q1/8/4n3/8/8/8/2B1K3 w - - 0 1", "c1b2"),  # a pin, not a skewer
    ("fork", "r1b1r3/6k1/8/1N6/8/P7/7P/7K w - - 0 1", "b5c7"),  # Re1+ saves the rook
    ("skewer", "8/k4n2/3p1p2/3r3n/8/7P/2B2PP1/7K w - - 0 1", "c2b3"),  # Rd1+ saves the rook
    ("skewer", "4r3/8/8/4kb2/8/8/4N3/4R1K1 w - - 0 1", "e2c1"),  # Be4 blocks the rook
    # Rxc2 wins at least as much as the skewer.
    ("skewer", "2kr3r/p1p1b2p/4p3/P1p1Pp2/1P3R2/2P3P1/R1bN3P/2B3K1 b - - 1 24", "e7g5"),
    ("skewer", "2r3k1/p2q1pbp/1p2pnp1/nB1p4/3P4/1Pr1P2P/P1QB1PP1/2R2RK1 w - - 0 1", "d2e1"),
    # Mate: the king in front never moves.
    ("skewer", "1k1r4/ppp2Q2/3p4/3P4/4P3/P7/2q2Pr1/3RK3 b - - 0 28", "g2g1"),
    # The piece behind is guarded, so taking it wins nothing.
    ("skewer", SKEWER_GUARDED, "e7g5"),
    ("skewer", "8/k4n2/8/3r3n/8/3P3P/2B2PP1/7K w - - 0 1", "c2b3"),  # Rd7 guards the knight
    ("skewer", "7b/6r1/8/4k3/8/8/2Q5/7K w - - 0 1", "c2b2"),  # Bxg7 takes the queen back
    # Mate: no piece is lost.
    ("fork", "5r1k/8/6QK/8/8/8/8/8 w - - 0 1", "g6g7"),
    ("discovered_attack", "6k1/4p3/8/8/8/8/4N3/4R1K1 w - - 0 1", "e2c3"),  # a pawn target
    # A third check in a row breaks the fork.
    ("fork", "r1b1r3/6k1/8/1N6/8/P3P1Nr/7P/7K w - - 0 1", "b5c7"),
    ("discovered_attack", "4q1k1/8/8/8/8/8/4N3/4R1K1 w - - 0 1", "g1h1"),
    ("discovered_check", "4k3/8/8/8/8/8/4N3/4R1K1 w - - 0 1", "g1h1"),
]

GREEK_GIFT = "r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/2PB1N2/PP3PPP/RNBQK2R w KQ - 0 1"
GREEK_MOVE = chess.Move.from_uci("d3h7")
GREEK_LINE = ["g8h7", "f3g5", "h7g8", "d1h5"]  # Bxh7+ Kxh7 Ng5+ Kg8 Qh5
QUIET_SAC = "4k3/8/8/3p4/8/8/2B5/4K3 w - - 0 1"  # Be4 dxe4 gives a bishop for nothing
QUIET_MOVE = chess.Move.from_uci("c2e4")
DEFEND = "rnbqkb1r/pppppppp/5n2/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 1 2"


def _names(facts: list[ConceptFact], concept: str) -> list[ConceptFact]:
    return [f for f in facts if f.concept == concept]


@pytest.mark.parametrize(("concept", "fen", "square"), POSITION_POSITIVE)
def test_position_concept_found(concept: str, fen: str, square: str) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    found = _names(position_concepts(board), concept)
    assert any(chess.parse_square(square) in f.squares for f in found), found
    assert all(square in f.text for f in found if chess.parse_square(square) in f.squares)


@pytest.mark.parametrize(("concept", "fen"), POSITION_NEGATIVE)
def test_position_concept_absent(concept: str, fen: str) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    assert _names(position_concepts(board), concept) == []


@pytest.mark.parametrize(("concept", "fen", "uci", "square"), MOVE_POSITIVE)
def test_move_concept_found(concept: str, fen: str, uci: str, square: str) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    found = _names(move_concepts(board, chess.Move.from_uci(uci)), concept)
    assert len(found) == 1
    assert chess.parse_square(square) in found[0].squares
    assert square in found[0].text


@pytest.mark.parametrize(("concept", "fen", "uci"), MOVE_NEGATIVE)
def test_move_concept_absent(concept: str, fen: str, uci: str) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    assert _names(move_concepts(board, chess.Move.from_uci(uci)), concept) == []


def test_fact_texts() -> None:
    board = chess.Board(POSITION_POSITIVE[3][1])
    assert _names(position_concepts(board), "overloading")[0].text == (
        "the black queen on d7 is overloaded: it alone guards the black knight on b5 and "
        "the black bishop on h3, and after Rxb5 Qxb5 the black bishop on h3 is left unguarded."
    )
    fork = move_concepts(chess.Board(MOVE_POSITIVE[0][1]), chess.Move.from_uci("b5c7"))
    assert fork[0].text == (
        "Nc7+ is a fork: the white knight on c7 attacks the black rook on a8 and the black "
        "king on e8, and one of them is lost."
    )
    opened = _names(
        move_concepts(chess.Board(MOVE_POSITIVE[4][1]), chess.Move.from_uci("e2c1")), "skewer"
    )
    assert opened[0].text == (
        "Nc1+ opens a skewer: the white rook on e1 attacks the black king on e5, and when the "
        "king moves, the white rook on e1 takes the black rook on e8."
    )
    stays = _names(move_concepts(chess.Board(SKEWER_STAYS), chess.Move.from_uci("c2b3")), "skewer")
    assert stays[0].text == (
        "Bb3 skewers the black rook on d5: if the rook moves, the white bishop on b3 takes the "
        "black knight on f7; if it stays, the bishop takes the rook."
    )
    blockade_fen = next(fen for concept, fen, _ in POSITION_POSITIVE if concept == "blockade")
    blockade = _names(position_concepts(chess.Board(blockade_fen)), "blockade")
    assert blockade[0].text == "the black knight on d6 blockades the passed pawn on d5."


# (FEN, concept, text): the sentence claims no more than the rule proves.
EXACT_TEXTS = [
    (
        "3k4/3p4/4b3/8/8/4Q3/8/3RK3 w - - 0 1",
        "hanging_piece",
        "the black bishop on e6 is hanging: the white queen on e3 attacks it and no piece can "
        "take back.",
    ),
    (
        "4k3/8/2p1p3/8/2PpP3/3P4/8/4K3 w - - 0 1",
        "backward_pawn",
        "the white pawn on d3 is backward: no white pawn on a file next to it stands beside or "
        "behind it, and the black pawn on d4 blocks it.",
    ),
    (
        "4k3/8/8/2p5/2P1P3/3P4/8/4K3 w - - 0 1",
        "backward_pawn",
        "the white pawn on d3 is backward: no white pawn on a file next to it stands beside or "
        "behind it, and the black pawn on c5 attacks d4, the square in front of it.",
    ),
    (
        "7k/1rp5/2P5/3N4/4P3/8/8/7K w - - 0 1",
        "outpost",
        "the white knight on d5 stands on an outpost: the white pawn on e4 guards it, and as "
        "the pawns stand now, the black pawn on c7 is held back from attacking it.",
    ),
    (
        "7k/1rp5/2P5/8/4P3/8/8/7K w - - 0 1",
        "weak_square",
        "d5 is a weak square for Black: the white pawn on e4 guards it, and as the pawns stand "
        "now, the black pawn on c7 is held back from attacking it.",
    ),
    (
        "4k3/8/8/8/4P3/8/8/4K3 w - - 0 1",
        "weak_square",
        "d5 is a weak square for Black: the white pawn on e4 guards it, and as the pawns stand "
        "now, no black pawn can attack it.",
    ),
    (
        "4k3/8/4p2B/3pP3/3P4/8/8/4K3 w - - 0 1",
        "bad_bishop",
        "the white bishop on h6 is a bad bishop: most white pawns stand on squares of its "
        "colour, and the white pawns on d4 and e5 are fixed there by enemy pawns.",
    ),
]


@pytest.mark.parametrize(("fen", "concept", "text"), EXACT_TEXTS)
def test_text_states_what_the_rule_proves(fen: str, concept: str, text: str) -> None:
    board = chess.Board(fen)
    assert board.is_valid()
    assert text in [f.text for f in _names(position_concepts(board), concept)]


def test_squares_are_the_squares_the_text_names() -> None:
    board = chess.Board("7k/1rp5/2P5/3N4/4P3/8/8/7K w - - 0 1")
    outpost = _names(position_concepts(board), "outpost")[0]
    assert outpost.squares == (chess.D5, chess.E4, chess.C7)


def test_en_passant_stops_a_passed_pawn() -> None:
    passed = "the white pawn on a4 is a passed pawn."
    fen = "7k/8/8/8/Pp6/8/8/7K b - {} 0 1"
    assert passed not in [f.text for f in position_concepts(chess.Board(fen.format("a3")))]
    assert passed in [f.text for f in position_concepts(chess.Board(fen.format("-")))]


@pytest.mark.parametrize(
    ("fen", "uci"),
    [
        # Nxe4 wins the knight: ...dxe4 is illegal once Nd6 leaves the bishop's line to e7.
        ("8/4k3/3N4/2Bp2n1/8/8/4K1B1/8 b - - 0 1", "g5e4"),
        # The same position with colours mirrored.
        ("8/4k1b1/8/8/2bP2N1/3n4/4K3/8 w - - 0 1", "g4e5"),
    ],
)
def test_static_exchange_tries_each_equally_cheap_recapture(fen: str, uci: str) -> None:
    # #336: the knight and bishop recaptures cost the same; move order once picked
    # the bishop for one colour, and Bxe4 dxe4 Nxe4 wins only a pawn.
    assert static_exchange(chess.Board(fen), chess.Move.from_uci(uci)) == -3


def test_static_exchange() -> None:
    board = chess.Board("4k3/8/4p3/3n4/8/8/8/3RK3 w - - 0 1")
    assert static_exchange(board, chess.Move.from_uci("d1d5")) == 3 - 5
    board = chess.Board("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1")
    assert static_exchange(board, chess.Move.from_uci("d1d5")) == 3


def test_sacrifice_found() -> None:
    board = chess.Board(GREEK_GIFT)
    fact = sacrifice(board, GREEK_MOVE, GREEK_LINE, move_score_cp=150, best_score_cp=170)
    assert fact is not None
    assert fact.text == (
        "Bxh7+ is a sacrifice: after the engine's line White has given up a bishop for a "
        "pawn, and the move is still close to the best."
    )


def test_sacrifice_absent_when_score_drops() -> None:
    board = chess.Board(GREEK_GIFT)
    assert sacrifice(board, GREEK_MOVE, GREEK_LINE, move_score_cp=90, best_score_cp=170) is None


def test_sacrifice_absent_without_material() -> None:
    board = chess.Board(GREEK_GIFT)
    quiet = chess.Move.from_uci("h2h3")
    assert sacrifice(board, quiet, ["a7a6"], move_score_cp=0, best_score_cp=0) is None


def test_compensation_names_the_gain() -> None:
    facts = compensation(chess.Board(GREEK_GIFT), GREEK_MOVE, GREEK_LINE)
    assert [f.text for f in facts] == [
        "In return White attacks the black king, giving check with Bxh7+ and Ng5+."
    ]


def test_sacrifice_lists_captured_pieces_not_the_promoted_pawn() -> None:
    board = chess.Board("7k/P7/8/8/8/6b1/8/5R1K w - - 0 1")
    move = chess.Move.from_uci("a7a8n")
    fact = sacrifice(board, move, ["h8g7", "f1f2", "g3f2"], move_score_cp=0, best_score_cp=0)
    assert fact is not None
    assert "has given up a rook for a promotion to a knight, and" in fact.text


def test_sacrifice_absent_when_only_the_opponent_promotes() -> None:
    board = chess.Board("7k/8/8/8/8/8/p7/7K w - - 0 1")
    move = chess.Move.from_uci("h1g2")
    assert sacrifice(board, move, ["a2a1q"], move_score_cp=0, best_score_cp=0) is None


def test_sacrifice_absent_when_the_loss_was_already_there() -> None:
    # The knight on f7 forks the queen and the rook; Qe8 only limits the loss.
    board = chess.Board("r1bq1k1r/pppp1Npp/2n2n2/4p3/1bB1P3/5Q2/PPPP1PPP/RNB1K2R b KQ - 6 8")
    line = ["f7h8", "d7d5", "e4d5", "c6d4", "f3d1", "c8f5"]
    move = chess.Move.from_uci("d8e8")
    assert sacrifice(board, move, line, move_score_cp=-300, best_score_cp=-300) is None


def test_sacrifice_absent_for_a_move_out_of_check() -> None:
    board = chess.Board("5q2/6kp/p3Q3/6R1/1Pp5/5P2/1P4PP/5RK1 b - - 0 29")
    move = chess.Move.from_uci("g7h8")
    line = ["e6e5", "f8g7", "e5g7"]
    assert sacrifice(board, move, line, move_score_cp=-900, best_score_cp=-900) is None


def test_compensation_skips_a_pawn_that_was_already_passed() -> None:
    board = chess.Board("7k/8/8/3p4/P7/8/2B5/7K w - - 0 1")
    assert compensation(board, QUIET_MOVE, ["d5e4", "a4a5"]) == []


def test_compensation_names_a_new_passed_pawn_after_it_moves() -> None:
    board = chess.Board("7k/1p6/8/P7/8/8/6B1/7K w - - 0 1")
    facts = compensation(board, chess.Move.from_uci("g2b7"), ["h8g8", "a5a6"])
    assert [f.text for f in facts] == ["In return White gets a passed pawn on a6."]


def test_compensation_absent_for_a_plain_loss() -> None:
    board = chess.Board(QUIET_SAC)
    assert sacrifice(board, QUIET_MOVE, ["d5e4"], move_score_cp=0, best_score_cp=0) is not None
    assert compensation(board, QUIET_MOVE, ["d5e4"]) == []


def test_compensation_only_after_a_sacrifice() -> None:
    board = chess.Board(GREEK_GIFT)
    facts = intent_concepts(board, GREEK_MOVE, GREEK_LINE, move_score_cp=0, best_score_cp=170)
    assert [f.concept for f in facts] == ["initiative"]


def test_initiative_found() -> None:
    fact = initiative(chess.Board(GREEK_GIFT), GREEK_MOVE, GREEK_LINE)
    assert fact is not None
    assert fact.text == (
        "White has the initiative: Bxh7+, Ng5+ and Qh5 each force Black to answer."
    )


def test_initiative_absent_for_quiet_moves() -> None:
    board = chess.Board(GREEK_GIFT)
    assert initiative(board, chess.Move.from_uci("h2h3"), ["a7a6", "a2a3", "b7b6"]) is None


def test_initiative_skips_a_move_out_of_check() -> None:
    board = chess.Board("5rk1/1p3p1p/p1n1pPp1/3p4/8/2q5/P5PP/4RRK1 w - - 0 26")
    line = ["c3b2", "c1b1", "b2d4", "g1h1", "f8b8"]
    assert initiative(board, chess.Move.from_uci("e1c1"), line) is None


def test_initiative_skips_a_plain_recapture() -> None:
    board = chess.Board("r3k2r/pp1qb1pp/2n2p2/3np3/3pN3/1P1P1N2/PBP2PPP/R2Q1RK1 w kq - 3 13")
    line = ["d4c3", "e4c3", "d5c3", "b2c3", "e8c8", "f3e1"]
    assert initiative(board, chess.Move.from_uci("c2c4"), line) is None


def test_an_old_mate_threat_is_not_a_new_threat() -> None:
    board = chess.Board("7k/p7/5KQ1/8/8/8/7P/8 w - - 0 1")  # Qg7 mates already
    move = chess.Move.from_uci("h2h3")
    assert not makes_threat(board, move)
    assert initiative(board, move, ["a7a6", "h3h4", "a6a5", "h4h5"]) is None


def test_a_new_mate_threat_is_a_threat() -> None:
    board = chess.Board("7k/8/5K2/8/8/8/8/1Q6 w - - 0 1")
    assert makes_threat(board, chess.Move.from_uci("b1b7")) is True  # Qg7 mates next


def test_prophylaxis_found() -> None:
    fact = prophylaxis(chess.Board(DEFEND), chess.Move.from_uci("d2d3"), ["f6e4"], ["e7e5"])
    assert fact is not None
    assert fact.text == (
        "d3 is prophylaxis: it stops Black's Nxe4, which would have won the white pawn on e4."
    )


def test_prophylaxis_absent_when_the_threat_still_works() -> None:
    move = chess.Move.from_uci("h2h3")
    assert prophylaxis(chess.Board(DEFEND), move, ["f6e4"], ["f6e4"]) is None


def test_prophylaxis_absent_when_the_engine_only_prefers_another_reply() -> None:
    # Nxe4 still wins the pawn after h3.
    move = chess.Move.from_uci("h2h3")
    assert prophylaxis(chess.Board(DEFEND), move, ["f6e4"], ["e7e5"]) is None


def test_prophylaxis_absent_for_a_threatening_move() -> None:
    # e5 also defends nothing new, and it attacks the knight on f6: a threat, not a quiet move.
    board = chess.Board(DEFEND)
    assert prophylaxis(board, chess.Move.from_uci("e4e5"), ["f6e4"], ["f6d5"]) is None


def test_prophylaxis_absent_when_the_attacked_piece_moves_away() -> None:
    board = chess.Board("1r4k1/1Q6/8/8/8/8/8/6K1 w - - 0 1")
    assert prophylaxis(board, chess.Move.from_uci("b7a6"), ["b8b7"], ["g8g7"]) is None


def test_intent_concepts_all_three() -> None:
    board = chess.Board(GREEK_GIFT)
    facts = intent_concepts(board, GREEK_MOVE, GREEK_LINE, move_score_cp=150, best_score_cp=170)
    assert [f.concept for f in facts] == ["sacrifice", "compensation", "initiative"]


def test_illegal_move_is_refused() -> None:
    with pytest.raises(ValueError):
        move_concepts(chess.Board(), chess.Move.from_uci("e2e5"))


_NUMBER = re.compile(r"(?<![a-h])\d")


def test_text_has_no_numbers_or_bare_compensation() -> None:
    texts = [f.text for _, fen, _ in POSITION_POSITIVE for f in position_concepts(chess.Board(fen))]
    for _, fen, uci, _ in MOVE_POSITIVE:
        texts += [f.text for f in move_concepts(chess.Board(fen), chess.Move.from_uci(uci))]
    board = chess.Board(GREEK_GIFT)
    texts += [
        f.text
        for f in intent_concepts(
            board, GREEK_MOVE, GREEK_LINE, move_score_cp=150, best_score_cp=170
        )
    ]
    assert texts
    for text in texts:
        assert not _NUMBER.search(text), text
        assert "compensation" not in text.lower(), text
