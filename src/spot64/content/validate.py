import argparse
import sys
from pathlib import Path

import chess

from spot64.content.famous_games.curated import FAMOUS_GAMES
from spot64.content.famous_games.models import FamousGameDefinition
from spot64.providers.engine.tablebase import (
    BUNDLED_DIRECTORY,
    NoExactResult,
    open_tables,
    other_side,
)

CONTENT_KEYS = (
    "id",
    "fen",
    "solution",
    "provenance",
    "licence",
    "skill_mapping",
    "difficulty_estimate",
)


def validate_puzzle_metadata(puzzle: dict[str, object], index: int, label: str) -> str | None:
    for key in CONTENT_KEYS:
        if key not in puzzle:
            return f"{label} {index} missing required key '{key}'"

    for key in ("id", "provenance", "licence"):
        value = puzzle[key]
        if not isinstance(value, str) or not value.strip():
            return f"{label} {index} has an invalid {key}"

    skill_mapping = puzzle["skill_mapping"]
    if not isinstance(skill_mapping, dict) or not skill_mapping:
        return f"{label} {index} has an empty skill_mapping"
    if not all(
        isinstance(skill, str)
        and skill
        and isinstance(weight, int | float)
        and not isinstance(weight, bool)
        and weight > 0
        for skill, weight in skill_mapping.items()
    ):
        return f"{label} {index} has an invalid skill_mapping"

    difficulty = puzzle["difficulty_estimate"]
    if not isinstance(difficulty, int | float) or isinstance(difficulty, bool) or difficulty <= 0:
        return f"{label} {index} has an invalid difficulty_estimate"

    return None


def validate_solution_line(fen: object, solution: object) -> str | None:
    if not isinstance(fen, str):
        return "FEN must be a string"
    if (
        not isinstance(solution, list)
        or not solution
        or not all(isinstance(move, str) for move in solution)
    ):
        return "solution must be a non-empty list of UCI moves"

    try:
        board = chess.Board(fen)
    except ValueError as error:
        return f"invalid FEN: {error}"

    if not board.is_valid():
        return "invalid chess position"

    for ply, uci in enumerate(solution, start=1):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as error:
            return f"invalid UCI move at ply {ply}: {error}"
        if move not in board.legal_moves:
            return f"illegal UCI move at ply {ply}: {uci}"
        board.push(move)

    return None


def validate_tablebase_solution(
    fen: object,
    solution: object,
    tablebase_directory: Path = BUNDLED_DIRECTORY,
) -> str | None:
    error = validate_solution_line(fen, solution)
    if error is not None:
        return error

    assert isinstance(fen, str)
    assert isinstance(solution, list)
    moves = tuple(move for move in solution if isinstance(move, str))
    assert len(moves) == len(solution)

    board = chess.Board(fen)
    tables = open_tables([tablebase_directory])
    try:
        root = tables.probe(board)
        for uci in moves:
            board.push_uci(uci)
        final = tables.probe(board)
    finally:
        tables.close()
    if len(moves) % 2 == 1:
        final = other_side(final)
    if isinstance(root, NoExactResult):
        return f"no exact tablebase result at the solution's start: {root.reason}"
    if isinstance(final, NoExactResult):
        return f"no exact tablebase result at the solution's end: {final.reason}"
    if final.outcome != root.outcome:
        return "solution changes the tablebase outcome"

    return None


def validate_endgames() -> bool:
    from spot64.content.endgames.curated import ENDGAME_PUZZLES

    if not ENDGAME_PUZZLES:
        print("Error: ENDGAME_PUZZLES is empty")
        return False

    for index, puzzle in enumerate(ENDGAME_PUZZLES):
        error = validate_puzzle_metadata(puzzle, index, "endgame puzzle")
        if error is None:
            error = validate_tablebase_solution(puzzle["fen"], puzzle["solution"])
        if error is not None:
            print(f"Error: endgame {puzzle['id']}: {error}")
            return False

    print(f"Successfully validated {len(ENDGAME_PUZZLES)} endgame puzzles.")
    return True


def validate_tactics() -> bool:
    from spot64.content.tactics.curated import TACTICS_PUZZLES

    if not TACTICS_PUZZLES:
        print("Error: TACTICS_PUZZLES is empty")
        return False

    for index, puzzle in enumerate(TACTICS_PUZZLES):
        error = validate_puzzle_metadata(puzzle, index, "tactics puzzle")
        if error is None:
            error = validate_solution_line(puzzle["fen"], puzzle["solution"])
        if error is not None:
            print(f"Error: {error}")
            return False

    print(f"Successfully validated {len(TACTICS_PUZZLES)} tactics puzzles.")
    return True


def validate_famous_game(game: FamousGameDefinition, index: int) -> str | None:
    if len(game.payload.moves) < 24:
        return f"game {index} has fewer than 24 score plies"

    board = chess.Board()
    for ply, san in enumerate(game.payload.moves):
        try:
            board.push_san(san)
        except ValueError as error:
            return f"game {index} has invalid SAN at ply {ply}: {error}"

    for decision in game.payload.decisions:
        if decision.ply >= len(game.payload.moves):
            return f"game {index} decision {decision.id} exceeds the score"

        decision_board = chess.Board()
        try:
            for san in game.payload.moves[: decision.ply]:
                decision_board.push_san(san)
        except ValueError as error:
            return f"game {index} decision {decision.id} cannot replay score: {error}"

        if decision_board.fen() != decision.fen:
            return f"game {index} decision {decision.id} FEN does not match score"

        legal_sans = {decision_board.san(move) for move in decision_board.legal_moves}
        if game.payload.moves[decision.ply] != decision.played_move:
            return f"game {index} decision {decision.id} played move does not match score"
        if decision.played_move not in legal_sans:
            return f"game {index} decision {decision.id} played move is illegal"
        if any(move not in legal_sans for move in decision.accepted_moves):
            return f"game {index} decision {decision.id} has an illegal accepted move"
        if any(alternative.san not in legal_sans for alternative in decision.verified_alternatives):
            return f"game {index} decision {decision.id} has an illegal alternative"

    return None


def validate_famous_games() -> bool:
    if len(FAMOUS_GAMES) != 5:
        print(f"[famous_games] ERROR: expected 5 games, found {len(FAMOUS_GAMES)}")
        return False

    errors = [
        error
        for index, game in enumerate(FAMOUS_GAMES)
        if (error := validate_famous_game(game, index)) is not None
    ]
    if errors:
        for error in errors:
            print(f"[famous_games] ERROR: {error}")
        return False

    print(f"Successfully validated {len(FAMOUS_GAMES)} famous games.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate curated content sets")
    parser.add_argument(
        "--domain",
        default="all",
        choices=["tactics", "endgames", "famous_games", "all"],
        help="Domain to validate (default: all)",
    )
    args = parser.parse_args()

    success = True
    if args.domain in ["tactics", "all"] and not validate_tactics():
        success = False
    if args.domain in ["endgames", "all"] and not validate_endgames():
        success = False
    if args.domain in ["famous_games", "all"] and not validate_famous_games():
        success = False
    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
