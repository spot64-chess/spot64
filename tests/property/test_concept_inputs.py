"""Board-level concept properties, with one pytest ID per property and finder."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

import chess
import pytest
from hypothesis import assume, given, note
from hypothesis import strategies as st
from hypothesis.strategies import DataObject

from spot64.explanations import concepts
from spot64.explanations.concepts import ConceptFact
from spot64.explanations.weak_squares import WeakSquare, find_weak_square
from spot64.learning.evidence.composer import PIECE_VALUES, line_material_gain
from spot64.learning.exercises.transfer import mirror_move
from tests.property.profiles import property_settings
from tests.property.strategies import concept_board, concept_edge_line

_COLOUR_FINDERS = {
    finder.__name__: finder
    for finder in (
        concepts.hanging_pieces,
        concepts.trapped_pieces,
        concepts.back_rank_weakness,
        concepts.overloaded_pieces,
        concepts.pawn_concepts,
        concepts.blockades,
        concepts.outposts_and_weak_squares,
        concepts.bad_bishops,
    )
}
_BOARD_FINDERS = {
    finder.__name__: finder
    for finder in (concepts.file_concepts, concepts.space_advantage, concepts.position_concepts)
}
_MOVE_FINDERS = {
    finder.__name__: finder
    for finder in (
        concepts.fork,
        concepts.skewer,
        concepts.discovered_attacks,
        concepts.move_concepts,
    )
}
_PIECE_NAMES = "|".join(chess.piece_name(piece) for piece in chess.PIECE_TYPES)
_SQUARE = r"[a-h][1-8]"
_SQUARE_LIST = rf"{_SQUARE}(?:(?:, | and ){_SQUARE})*"
# The singular form is concepts.piece_phrase; pawn lists are used to name guards and blockers.
_PIECE_ON = re.compile(rf"\bthe (white|black) ({_PIECE_NAMES}|pawns) on ({_SQUARE_LIST})\b", re.I)
_SIDE_PAWNS = re.compile(
    rf"\b(White|Black) has (?:doubled pawns on|more space: its pawns on) ({_SQUARE_LIST})\b"
)
_BLOCKADE = re.compile(rf"\bthe passed pawn on ({_SQUARE})\b")
_WEAK_FOR = re.compile(rf"({_SQUARE}) is a weak square for (White|Black): ")
_HALF_OPEN = re.compile(r"half-open ([a-h])-file: only (White|Black) has a pawn on it\.$")
_THREAT = re.compile(rf"(?:checks|attacks) the ({_PIECE_NAMES}) on ({_SQUARE})")
_SQUARE_TOKEN = re.compile(_SQUARE)
_COLOURS = (chess.WHITE, chess.BLACK)
# These facts choose one witness, not all of them. Legal move order and the
# overload target scan use absolute squares, so a tied witness need not mirror.
_WITNESS_CONCEPTS = {"hanging_piece", "back_rank_weakness", "overloading"}

Family = Literal["concept_totality", "concept_grounding", "concept_mirror"]
Result = tuple[list[ConceptFact], ...] | WeakSquare | bool | int | None
_FACT_FINDERS = sorted(_BOARD_FINDERS.keys() | _COLOUR_FINDERS.keys() | _MOVE_FINDERS.keys())
_ALL_FINDERS = [*_FACT_FINDERS, "find_weak_square", "is_passed", "static_exchange"]


@dataclass(frozen=True)
class ConceptInput:
    board: chess.Board
    move: chess.Move | None = None
    square: chess.Square | None = None
    line: tuple[str, ...] = ()
    cp_white: int = 50

    def run(self, finder: str) -> Result:
        if finder in _COLOUR_FINDERS:
            return tuple(_COLOUR_FINDERS[finder](self.board, colour) for colour in _COLOURS)
        if finder in _BOARD_FINDERS:
            return (_BOARD_FINDERS[finder](self.board),)
        if finder == "find_weak_square":
            return find_weak_square(self.board.fen(), self.line, 25, self.cp_white)
        if finder == "is_passed":
            assert self.square is not None
            return concepts.is_passed(self.board, self.square)
        assert self.move is not None
        if finder == "static_exchange":
            return concepts.static_exchange(self.board, self.move)
        return (_MOVE_FINDERS[finder](self.board, self.move),)

    def mirror(self) -> ConceptInput:
        return ConceptInput(
            self.board.mirror(),
            mirror_move(self.move) if self.move is not None else None,
            chess.square_mirror(self.square) if self.square is not None else None,
            tuple(mirror_move(chess.Move.from_uci(uci)).uci() for uci in self.line),
            -self.cp_white,
        )

    def note_case(self, family: Family, finder: str) -> None:
        case: dict[str, object] = {
            "property": family,
            "name": "shrunk-example",
            "finder": finder,
            "fen": self.board.fen(en_passant="fen"),
        }
        if self.move is not None:
            case["move"] = self.move.uci()
        if self.square is not None:
            case["square"] = chess.square_name(self.square)
        if finder == "find_weak_square":
            case.update(line=self.line, cp_white=self.cp_white)
        note(json.dumps(case))


def check_concept_totality(case: ConceptInput, finder: str) -> Result:
    # Also catch an unbalanced push/pop: callers keep using the input board.
    before = case.board.copy()
    actual = case.run(finder)
    assert case.board == before
    assert case.board.ep_square == before.ep_square
    assert case.board.move_stack == before.move_stack
    return actual


def _assert_pieces(
    board: chess.Board, fact: ConceptFact, squares: str, kind: str, colour: chess.Color
) -> None:
    expected = chess.Piece(chess.PIECE_NAMES.index(kind), colour)
    for name in _SQUARE_TOKEN.findall(squares):
        square = chess.parse_square(name)
        assert square in fact.squares, fact.text
        assert board.piece_at(square) == expected, (fact.text, name, board.piece_at(square))


def _ground_fact(board: chess.Board, fact: ConceptFact) -> None:
    assert all(square in chess.SQUARES for square in fact.squares), fact.text
    for colour, name, squares in _PIECE_ON.findall(fact.text):
        _assert_pieces(
            board, fact, squares, name.lower().removesuffix("s"), colour.lower() == "white"
        )
    for colour, squares in _SIDE_PAWNS.findall(fact.text):
        _assert_pieces(board, fact, squares, "pawn", colour == "White")
    if fact.concept == "blockade":
        blocker, pawn = fact.squares
        blocker_colour = board.color_at(blocker)
        assert blocker_colour is not None
        target = _BLOCKADE.search(fact.text)
        assert target is not None and chess.parse_square(target[1]) == pawn
        _assert_pieces(board, fact, target[1], "pawn", not blocker_colour)
    elif fact.concept == "weak_square":
        claim = _WEAK_FOR.match(fact.text)
        assert claim is not None, fact.text
        square = chess.parse_square(claim[1])
        assert board.piece_at(square) is None, fact.text
        side = claim[2] == "White"
        guards = _PIECE_ON.match(fact.text, claim.end())
        assert guards is not None and guards[2] in ("pawn", "pawns"), fact.text
        pawn_guards = board.attackers(not side, square) & board.pieces(chess.PAWN, not side)
        for name in _SQUARE_TOKEN.findall(guards[3]):
            assert chess.parse_square(name) in pawn_guards, fact.text
    elif fact.concept == "half_open_file":
        claim = _HALF_OPEN.search(fact.text)
        assert claim is not None, fact.text
        file = chess.FILE_NAMES.index(claim[1])
        assert file == chess.square_file(fact.squares[0]), fact.text
        side = claim[2] == "White"
        pawns = board.pawns & chess.BB_FILES[file]
        assert pawns & board.occupied_co[side], fact.text
        assert not pawns & board.occupied_co[not side], fact.text
    elif fact.concept in _WITNESS_CONCEPTS:
        _ground_witness(board, fact)


def _ground_weak_square(case: ConceptInput, fact: WeakSquare) -> None:
    assert 1 <= len(fact.line) <= 12
    assert fact.line == case.line[: len(fact.line)]
    replay = case.board.copy(stack=False)
    for uci in fact.line[:-1]:
        replay.push_uci(uci)
    move = replay.parse_uci(fact.line[-1])
    side = replay.turn
    piece = replay.piece_at(move.from_square)
    assert piece is not None and piece.color == side == (case.cp_white > 0)
    assert fact.piece == chess.piece_name(piece.piece_type)
    assert fact.side == chess.COLOR_NAMES[side].capitalize()
    assert fact.defender == chess.COLOR_NAMES[not side].capitalize()
    assert (fact.origin, fact.square) == (
        chess.square_name(move.from_square),
        chess.square_name(move.to_square),
    )
    assert fact.move == replay.variation_san([move])
    assert fact.colour == (
        "light" if move.to_square in chess.SquareSet(chess.BB_LIGHT_SQUARES) else "dark"
    )
    previous_targets = replay.attacks(move.from_square)
    replay.push(move)
    assert replay.piece_at(move.to_square) == piece
    consequence = _THREAT.fullmatch(fact.consequence)
    assert consequence is not None, fact.consequence
    target = chess.parse_square(consequence[2])
    assert replay.piece_at(target) == chess.Piece(chess.PIECE_NAMES.index(consequence[1]), not side)
    if consequence[1] == "king":
        assert move.to_square in replay.checkers()
    else:
        assert target in replay.attacks(move.to_square) - previous_targets


def check_concept_grounding(case: ConceptInput, finder: str) -> Result:
    result = case.run(finder)
    if finder == "find_weak_square":
        if result is not None:
            assert isinstance(result, WeakSquare)
            _ground_weak_square(case, result)
    else:
        assert isinstance(result, tuple)
        described = case.board
        if case.move is not None:
            # SAN is from the root, but every named piece in these facts is after the move.
            described = case.board.copy(stack=False)
            described.push(case.move)
        for group in result:
            for fact in group:
                _ground_fact(described, fact)
    return result


def _fact_keys(
    facts: list[ConceptFact], *, mirror: bool, omit_witnesses: bool = False
) -> Counter[tuple[str, tuple[int, ...]]]:
    return Counter(
        (
            fact.concept,
            tuple(
                sorted(
                    chess.square_mirror(square) if mirror else square
                    for square in (
                        fact.squares[:1]
                        if omit_witnesses and fact.concept in _WITNESS_CONCEPTS
                        else fact.squares
                    )
                )
            ),
        )
        for fact in facts
    )


def _can_recapture(board: chess.Board, take: chess.Move) -> bool:
    board.push(take)
    try:
        return any(board.generate_legal_captures(to_mask=chess.BB_SQUARES[take.to_square]))
    finally:
        board.pop()


def _ground_witness(board: chess.Board, fact: ConceptFact) -> None:
    subject, witness, *_ = fact.squares
    side = board.color_at(subject)
    assert side is not None
    attack = board.copy(stack=False)
    if attack.turn == side:
        attack.turn, attack.ep_square = not side, None
    if fact.concept == "hanging_piece":
        takes = attack.generate_legal_captures(
            from_mask=chess.BB_SQUARES[witness], to_mask=chess.BB_SQUARES[subject]
        )
        if fact.text.endswith("is worth less."):
            assert any(takes), fact.text
            attacker, victim = board.piece_type_at(witness), board.piece_type_at(subject)
            assert attacker is not None and attacker != chess.KING and victim is not None
            assert PIECE_VALUES[attacker] < PIECE_VALUES[victim], fact.text
        else:
            reason = (
                "no piece can take back" if board.attackers(side, subject) else "nothing defends it"
            )
            assert fact.text.endswith(f"attacks it and {reason}."), fact.text
            assert any(not _can_recapture(attack, take) for take in takes), fact.text
    elif fact.concept == "back_rank_weakness":
        move = attack.parse_san(fact.text.split(" can mate with ")[1].removesuffix("."))
        assert move.from_square == witness, fact.text
        attack.push(move)
        assert attack.is_checkmate(), fact.text
    else:
        _ground_overload(attack, fact)


def _ground_overload(attack: chess.Board, fact: ConceptFact) -> None:
    defender, first, second, left_unguarded = (
        chess.parse_square(squares) for _, _, squares in _PIECE_ON.findall(fact.text)
    )
    _, _, replay = fact.text.partition(" and after ")
    take_san, recapture_san = replay.split()[:2]
    after = attack.copy(stack=False)
    take = after.parse_san(take_san)
    assert after.is_capture(take) and take.to_square == first, fact.text
    assert second == left_unguarded and second != take.to_square, fact.text
    after.push(take)
    recapture = after.push_san(recapture_san)
    assert recapture.from_square == defender and recapture.to_square == first, fact.text
    line = [take.uci(), recapture.uci()]
    for grab in after.generate_legal_captures(to_mask=chess.BB_SQUARES[second]):
        if not _can_recapture(after, grab):
            gain = line_material_gain(attack, [*line, grab.uci()])
            if gain is not None and gain >= concepts.LOSS:
                return
    pytest.fail(f"No winning free capture supports {fact.text}")


def _ground_alternative_witnesses(board: chess.Board, facts: list[ConceptFact]) -> None:
    for fact in facts:
        if fact.concept in _WITNESS_CONCEPTS:
            _ground_fact(board, fact)


def check_concept_mirror(case: ConceptInput, finder: str) -> Result:
    flipped = case.mirror()
    original, mirrored = case.run(finder), flipped.run(finder)
    if isinstance(original, tuple):
        assert isinstance(mirrored, tuple)
        # The two colour calls run in White, Black order on both boards.
        other = mirrored[::-1] if finder in _COLOUR_FINDERS else mirrored
        for source, target in zip(original, other, strict=True):
            if _fact_keys(source, mirror=True) == _fact_keys(target, mirror=False):
                continue
            assert _fact_keys(source, mirror=True, omit_witnesses=True) == _fact_keys(
                target, mirror=False, omit_witnesses=True
            ), (source, target)
            _ground_alternative_witnesses(case.board, source)
            _ground_alternative_witnesses(flipped.board, target)
    elif isinstance(original, WeakSquare):
        assert isinstance(mirrored, WeakSquare)
        assert mirrored.line == flipped.line[: len(original.line)]
        assert original.piece == mirrored.piece and original.side != mirrored.side
        assert chess.square_mirror(chess.parse_square(original.origin)) == chess.parse_square(
            mirrored.origin
        )
        assert chess.square_mirror(chess.parse_square(original.square)) == chess.parse_square(
            mirrored.square
        )
        # Multiple new heavier targets are allowed: the first square in bitboard
        # order need not mirror to the first on the other board.
        assert original.consequence.split()[0] == mirrored.consequence.split()[0]
        assert original.colour != mirrored.colour
        _ground_weak_square(case, original)
        _ground_weak_square(flipped, mirrored)
    else:
        assert original == mirrored
    return original


CONCEPT_CHECKS = {
    "concept_totality": check_concept_totality,
    "concept_grounding": check_concept_grounding,
    "concept_mirror": check_concept_mirror,
}


def _draw_move(board: chess.Board, data: DataObject) -> chess.Move:
    legal = list(board.legal_moves)
    captures = [move for move in legal if board.is_capture(move)]
    moves = st.sampled_from(legal)
    return data.draw(
        st.one_of(moves, st.sampled_from(captures)) if captures else moves, label="move"
    )


def _concept_input(finder: str, data: DataObject) -> ConceptInput:
    edge = data.draw(concept_edge_line(finder), label="tactical continuation")
    if edge is not None:
        fen, uci_line = edge
        board = chess.Board(fen)
        if finder == "find_weak_square":
            return ConceptInput(board, line=uci_line)
        return ConceptInput(board, move=board.parse_uci(uci_line[0]))

    board = data.draw(concept_board(), label="board")
    if finder in _MOVE_FINDERS or finder == "static_exchange":
        assume(bool(board.legal_moves))
        return ConceptInput(board, move=_draw_move(board, data))
    if finder == "is_passed":
        squares = st.sampled_from(chess.SQUARES)
        pawns = list(chess.SquareSet(board.pawns))
        square = data.draw(st.one_of(squares, st.sampled_from(pawns)) if pawns else squares)
        return ConceptInput(board, square=square)
    if finder == "find_weak_square":
        replay = board.copy(stack=False)
        line = []
        for _ in range(data.draw(st.integers(0, 14), label="plies")):
            if not replay.legal_moves:
                break
            move = _draw_move(replay, data)
            line.append(move.uci())
            replay.push(move)
        cp_white = data.draw(st.sampled_from((49, -49, 50, -50, 100, -100)), label="White cp")
        return ConceptInput(board, line=tuple(line), cp_white=cp_white)
    return ConceptInput(board)


@pytest.mark.parametrize(
    ("family", "finder"),
    [
        pytest.param(family, finder, id=f"{family}-{finder}")
        for family in CONCEPT_CHECKS
        for finder in (
            _FACT_FINDERS + ["find_weak_square"] if family == "concept_grounding" else _ALL_FINDERS
        )
    ],
)
# 30 CI / 300 explore per (property, finder); each move example samples one legal move.
@property_settings(max_examples_percent=30)
@given(data=st.data())
def test_concept_inputs(family: Family, finder: str, data: DataObject) -> None:
    case = _concept_input(finder, data)
    case.note_case(family, finder)
    CONCEPT_CHECKS[family](case, finder)
