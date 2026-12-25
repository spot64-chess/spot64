"""Stage immutable per-occurrence fast-pass provenance without holding a write lock."""

from collections.abc import Callable, Sequence
from uuid import UUID

from pydantic import BaseModel

from spot64.chess.analysis.models import EngineAnalysis, GameMoveReview
from spot64.chess.boards import board_from
from spot64.chess.games.ingestion import ingest_fen
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.chess.variants import variant_of
from spot64.learning.tolerance import ReviewBand, review_band, review_loss, review_probability

REVIEW_NODES = 10_000


class LiveMoveVerdict(BaseModel, frozen=True):
    ply: int
    band: ReviewBand
    white_probability: float | None


def live_move_scorer(
    initial_fen: str | None,
    moves: Sequence[str],
    publish: Callable[[list[LiveMoveVerdict], float | None], None],
) -> Callable[[int, EngineAnalysis], None]:
    """Report a verdict as soon as both sides of the move have a score."""
    board = board_from(initial_fen)
    starts_white = board.turn
    cursor = 0
    scored: dict[int, float | None] = {}
    initial_white_probability: float | None = None

    def white(index: int) -> float | None:
        probability = scored[index]
        if probability is None or (index % 2 == 0) == starts_white:
            return probability
        return 1.0 - probability

    def evaluated(index: int, analysis: EngineAnalysis) -> None:
        nonlocal cursor, initial_white_probability
        # Scores may return out of order. Keep one board with its full
        # history so automatic draws match the final review.
        while cursor > index:
            board.pop()
            cursor -= 1
        while cursor < index:
            board.push_uci(moves[cursor])
            cursor += 1
        scored[index], _ = review_probability(
            board, analysis.raw_result[0] if analysis.raw_result else {}
        )
        if index == 0:
            initial_white_probability = white(0)
        verdicts = [
            LiveMoveVerdict(
                ply=ply,
                band=review_band(review_loss(scored[ply - 1], scored[ply])),
                white_probability=white(ply),
            )
            for ply in (index, index + 1)
            if ply - 1 in scored and ply in scored
        ]
        if verdicts:
            publish(verdicts, initial_white_probability)

    return evaluated


def stage_position_analysis(
    game: Game,
    fen: str,
    analysis: EngineAnalysis,
    positions_by_fen: dict[str, Position],
    analyses: dict[UUID, EngineAnalysis],
) -> Position:
    position = positions_by_fen.get(fen)
    if position is None:
        position = ingest_fen(fen, game.id)
    if position.game_id != game.id or position.fen != fen:
        raise ValueError("The position does not match this game and FEN")
    analysis.link_position(position, variant_of(game.headers))
    positions_by_fen[fen] = position
    analyses[analysis.id] = analysis
    return position


def stage_game_review(
    game: Game,
    evaluations: list[EngineAnalysis],
    positions_by_fen: dict[str, Position],
    analyses: dict[UUID, EngineAnalysis],
    existing_plies: set[int],
) -> list[GameMoveReview]:
    if len(evaluations) != len(game.moves) + 1:
        raise ValueError("Fast pass must evaluate every reached position")
    if all(ply in existing_plies for ply in range(1, len(game.moves) + 1)):
        return []
    board = board_from(game.headers.get("FEN"))
    positions = []
    probabilities = []
    terminals = []
    sans = []
    movers = []
    for index, analysis in enumerate(evaluations):
        positions.append(
            stage_position_analysis(game, board.fen(), analysis, positions_by_fen, analyses)
        )
        probability, terminal = review_probability(
            board, analysis.raw_result[0] if analysis.raw_result else {}
        )
        probabilities.append(probability)
        terminals.append(terminal)
        if index < len(game.moves):
            move = board.parse_uci(game.moves[index])
            sans.append(board.san(move))
            movers.append("white" if board.turn else "black")
            board.push(move)
    return [
        GameMoveReview(
            game_id=game.id,
            ply=index + 1,
            source_position_id=positions[index].id,
            reached_position_id=positions[index + 1].id,
            before_analysis_id=evaluations[index].id,
            after_analysis_id=evaluations[index + 1].id,
            move_uci=move,
            san=sans[index],
            mover=movers[index],
            before_probability=probabilities[index],
            after_probability=probabilities[index + 1],
            before_terminal=terminals[index],
            after_terminal=terminals[index + 1],
        )
        for index, move in enumerate(game.moves)
        if index + 1 not in existing_plies
    ]
