import chess
import chess.pgn
from hypothesis import given

from spot64.chess.games.ingestion import _get_canonical_id, ingest_fen, ingest_pgn
from tests.property.profiles import property_settings
from tests.property.strategies import legal_board


@property_settings()
@given(legal_board(max_plies=40))
def test_ingest_fen_invariant(board: chess.Board):
    fen = board.fen()
    pos = ingest_fen(fen)

    # Invariant: Ingestion must not alter or lose FEN data
    assert pos.fen == fen
    assert pos.half_move_clock == board.halfmove_clock
    assert pos.full_move_number == board.fullmove_number
    assert pos.side_to_move == ("w" if board.turn == chess.WHITE else "b")
    assert pos.canonical_id == _get_canonical_id(board)

    # If the board has no moves from the initial position, test it as a standard game
    # Otherwise, we create a PGN with a Setup FEN and moves

    game_node = chess.pgn.Game.from_board(board)
    game_node.headers["Event"] = "Hypothesis Test"

    pgn_string = str(game_node)

    game, positions = ingest_pgn(pgn_string)

    # Invariant: The parsed moves must exactly match the board's move stack (from the starting FEN)
    if board.move_stack:
        assert len(game.moves) == len(board.move_stack)
        assert len(positions) == len(board.move_stack) + 1

        # Check that re-applying the parsed moves recreates the same board state
        test_board = chess.Board(positions[0].fen)
        for move_uci in game.moves:
            test_board.push(chess.Move.from_uci(move_uci))

        assert test_board.fen() == board.fen()
