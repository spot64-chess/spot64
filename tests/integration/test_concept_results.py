import sqlite3
from datetime import timedelta

import chess
import pytest
from chess_lesson_spec import LessonSpec
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.api.models import Player
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import GameMoveReview, PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.content.models import (
    ContentAttempt,
    ContentItem,
    LessonAttempt,
    StudySession,
    UncountedContentAttempt,
)
from spot64.content.puzzle_runs import PuzzleRun
from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.concept_results import ConceptResult, ConceptResultsReport
from spot64.learning.evidence.models import Evidence
from spot64.learning.profiling.models import SkillState
from spot64.learning.progress import RESET_AT_KEY
from tests.integration.test_credit_lifecycle import _seed_credit_records
from tests.integration.test_pattern_recurrence import (
    CODE,
    FEN,
    TRAINING,
    auth_player,
    seed_online_game,
    seed_puzzle,
)

OWNER = "recurrence-owner"
PATH = f"/v1/players/{OWNER}/concepts"


def _results(client: TestClient, auth: dict[str, str]) -> dict[str, ConceptResult]:
    response = client.get(PATH, headers=auth)
    assert response.status_code == 200, response.text
    return {row.id: row for row in ConceptResultsReport.model_validate(response.json()).concepts}


def _reset(session: Session) -> None:
    player = session.get(Player, OWNER)
    assert player is not None
    player.preferences = {**player.preferences, RESET_AT_KEY: TRAINING.isoformat()}
    session.add(player)


def _puzzle_finish(
    session: Session,
    item: ContentItem,
    *,
    days: int = 0,
    wrong: int = 0,
    hints: bool = False,
    study_owner: str = OWNER,
    uncounted: bool = False,
    invalid: bool = False,
) -> None:
    when = TRAINING + timedelta(days=days)
    study = StudySession(player_id=study_owner, domain="puzzles", started_at=when)
    spec = LessonSpec.model_validate(item.payload["lesson"])
    board = chess.Board(spec.source.fen)
    solved = wrong < spec.interaction.maximum_attempts
    played = spec.interaction.solution if solved else []
    for uci in played:
        board.push_uci(uci)
    session.add(study)
    run = PuzzleRun(
        player_id=OWNER,
        item_id=item.id,
        session_id=study.id,
        state="solved" if solved else "failed",
        fen=board.fen(),
        cursor=len(played),
        started_at=when,
        completed_at=when,
        played_moves=played,
        wrong_attempts=wrong,
        hint_steps={"0": 1} if hints else {},
        revision=(len(played) + 1) // 2 + wrong + int(hints),
    )
    session.add(run)
    session.add(
        ContentAttempt(
            id=run.id,
            session_id=study.id,
            item_id=item.id,
            player_id=OWNER,
            started_at=when,
            completed_at=when,
            success=solved,
            hint_assisted=hints and not invalid,
            response_payload={"run_id": run.id, "wrong_attempts": wrong},
        )
    )
    if uncounted:
        session.flush()
        session.add(UncountedContentAttempt(attempt_id=run.id, player_id=OWNER))


def test_first_finished_puzzles_count_by_idea_and_part(
    client: TestClient, db_session: Session
) -> None:
    auth = auth_player(client)
    _reset(db_session)
    puzzles = [seed_puzzle(db_session) for _ in range(9)]
    for puzzle in puzzles:
        puzzle.payload = {
            **puzzle.payload,
            "themes": [
                "fork",
                "anastasiaMate",
                "arabianMate",
                "mateIn2",
                "advancedPawn",
                "unknown",
            ],
        }
        db_session.add(puzzle)
    puzzles[0].payload = {**puzzles[0].payload, "themes": [*puzzles[0].payload["themes"], "mate"]}
    _puzzle_finish(db_session, puzzles[0], wrong=3)
    _puzzle_finish(db_session, puzzles[1], days=90, hints=True)
    _puzzle_finish(db_session, puzzles[2], days=90, wrong=1)
    _puzzle_finish(db_session, puzzles[3], days=90)
    db_session.commit()
    four = _results(client, auth)["fork"].practice[0]
    assert (four.counted, four.solved, four.share, four.interval_95) == (4, 1, None, None)

    _puzzle_finish(db_session, puzzles[4], days=90)
    _puzzle_finish(db_session, puzzles[5], days=-1)
    _puzzle_finish(db_session, puzzles[6], uncounted=True)
    _puzzle_finish(db_session, puzzles[7], study_owner="someone-else")
    _puzzle_finish(db_session, puzzles[8], hints=True, invalid=True)
    db_session.commit()
    results = _results(client, auth)
    (exact,) = results["fork"].practice
    assert (exact.type, exact.note, exact.source, exact.counted, exact.solved) == (
        "exact",
        None,
        "puzzles",
        5,
        2,
    )
    assert exact.share == pytest.approx(0.458, abs=0.001)
    assert exact.interval_95 == pytest.approx((0.141, 0.813), abs=0.001)
    (partial,) = results["mating_patterns"].practice
    assert (partial.type, partial.note, partial.counted) == (
        "partial",
        "One named mating pattern.",
        5,
    )
    mate_lines = {line.type: line.counted for line in results["checkmate"].practice}
    assert mate_lines == {"exact": 1, "partial": 4}
    for idea, other in (("passed_pawn", "Pawn promotion"), ("pawn_promotion", "Passed pawn")):
        (shared,) = results[idea].practice
        assert (
            shared.type,
            shared.shared_with,
            shared.counted,
            shared.solved,
            shared.share,
            shared.interval_95,
        ) == (
            "one_to_many",
            (other,),
            5,
            None,
            None,
            None,
        )
    _puzzle_finish(db_session, puzzles[0], days=91)
    _puzzle_finish(db_session, puzzles[1], days=92)
    db_session.commit()
    assert _results(client, auth) == results


def _lesson(session: Session, game: Game) -> PersistedLessonOpportunity:
    review = session.exec(
        select(GameMoveReview).where(GameMoveReview.game_id == game.id, GameMoveReview.ply == 1)
    ).one()
    proof = session.exec(
        select(Evidence).where(
            Evidence.kind == "missed_opportunity",
            Evidence.position_id == str(review.reached_position_id),
        )
    ).first()
    assert proof is not None
    lesson = PersistedLessonOpportunity(
        player_id=OWNER,
        game_id=game.id,
        source_position_id=review.source_position_id,
        verification_status="verified",
        verification_analysis_id=review.before_analysis_id,
        lesson_spec={
            "schema_version": "0.2.0",
            "lesson_id": "fixture-lesson",
            "source": {"kind": "custom", "fen": game.headers["FEN"]},
            "diagnosis": {"primary": CODE, "confidence": 1, "evidence_refs": [proof.evidence_id]},
            "objective": {"type": "find_best_move", "instruction": "Capture the queen."},
            "interaction": {
                "input": "click",
                "maximum_attempts": 3,
                "accepted_moves": [{"san": "Rxa2"}],
            },
            "verification": {"status": "verified", "engine": "synthetic"},
        },
    )
    session.add(lesson)
    return lesson


def _lesson_answer(
    session: Session,
    lesson: PersistedLessonOpportunity,
    *,
    minute: int,
    correct: bool = True,
    hints: int = 0,
    grade: str = "verified",
    move: str | None = None,
) -> None:
    when = TRAINING + timedelta(minutes=minute)
    study = StudySession(player_id=OWNER, domain="daily_training", started_at=when)
    session.add_all(
        [
            study,
            LessonAttempt(
                session_id=study.id,
                player_id=OWNER,
                opportunity_id=lesson.id,
                lesson_id=str(lesson.id),
                source_kind="persisted_opportunity",
                grading_status=grade,
                profile_update_result="applied",
                completed_at=when,
                elapsed_ms=1000,
                hints_used=hints,
                success=correct,
                submitted_move=move or ("a1a2" if correct else "g1f3"),
            ),
        ]
    )


def test_lesson_retries_and_other_players_do_not_change_first_tries(
    client: TestClient,
    db_session: Session,
) -> None:
    auth = auth_player(client)
    _reset(db_session)
    lessons = []
    for square in (chess.H2, chess.H3, chess.H4, chess.H5, chess.H6, chess.H7, chess.G2):
        board = chess.Board(FEN)
        board.set_piece_at(square, chess.Piece(chess.PAWN, chess.WHITE))
        game = seed_online_game(db_session, OWNER, TRAINING, moves=1, fen=board.fen())
        lessons.append(_lesson(db_session, game))
    _lesson_answer(db_session, lessons[0], minute=-1)
    _lesson_answer(db_session, lessons[0], minute=0, grade="ungraded")
    _lesson_answer(db_session, lessons[0], minute=1, move="g1f3")  # Contradicts the saved answer.
    _lesson_answer(db_session, lessons[0], minute=2, correct=False)
    _lesson_answer(db_session, lessons[1], minute=2, hints=1)
    for lesson in lessons[2:5]:
        _lesson_answer(db_session, lesson, minute=2)
    foreign = db_session.get(Game, lessons[5].game_id)
    assert foreign is not None
    foreign.owner_player_id = "someone-else"
    _lesson_answer(db_session, lessons[5], minute=2)
    forged = LessonSpec.model_validate(lessons[6].lesson_spec)
    forged.interaction.accepted_moves[0].san = "Nf3"
    lessons[6].lesson_spec = forged.model_dump(mode="json")
    _lesson_answer(db_session, lessons[6], minute=2, move="g1f3")
    # The same position can independently be met in a new puzzle.
    item = seed_puzzle(db_session)
    payload_spec = LessonSpec.model_validate(item.payload["lesson"])
    payload_spec.source.fen = lessons[0].lesson_spec["source"]["fen"]
    payload_spec.interaction.solution = ["a1a2"]
    item.payload = {**item.payload, "lesson": payload_spec.model_dump(mode="json")}
    db_session.add(item)
    _puzzle_finish(db_session, item)
    db_session.commit()
    results = _results(client, auth)
    lesson, puzzle = results["hanging_piece"].practice
    assert (lesson.type, lesson.note, lesson.counted, lesson.solved) == (
        "partial",
        "Taking the opponent's piece only.",
        5,
        3,
    )
    assert lesson.share == pytest.approx(0.6)
    assert (puzzle.source, puzzle.counted, puzzle.solved, puzzle.share) == ("puzzles", 1, 1, None)
    _lesson_answer(db_session, lessons[0], minute=3)
    duplicate = seed_online_game(db_session, OWNER, TRAINING, moves=1, fen=payload_spec.source.fen)
    _lesson_answer(db_session, _lesson(db_session, duplicate), minute=3)
    db_session.commit()
    assert _results(client, auth) == results

    db_session.add(SkillState(player_id=OWNER, concept_code=CODE, retired_at=TRAINING))
    db_session.commit()
    assert _results(client, auth)["hanging_piece"].practice == [puzzle]


def test_credit_links_are_verified_owned_and_newest_first(
    client: TestClient, db_session: Session
) -> None:
    auth = auth_player(client)
    _reset(db_session)
    credits = []
    for minute in range(14):
        game = _seed_credit_records(db_session, OWNER)
        game.white = "Fixture White"
        credit = db_session.exec(
            select(PositiveMoveCredit).where(PositiveMoveCredit.game_id == game.id)
        ).one()
        credit.credited_at = TRAINING + timedelta(minutes=minute)
        credits.append(credit)
    old, incorrect, foreign = credits[:3]
    old.credited_at = TRAINING - timedelta(days=1)
    incorrect.proof = {**incorrect.proof, "move_uci": "g4g5"}
    foreign_game = db_session.get(Game, foreign.game_id)
    assert foreign_game is not None
    foreign_game.owner_player_id = "someone-else"
    db_session.commit()
    result = _results(client, auth)["forcing_moves"]
    (checks,) = result.credits
    assert (checks.type, checks.note, checks.count) == (
        "partial",
        "Checks only, and only a check that wins material or mates.",
        11,
    )
    assert [move.game_id for move in checks.latest] == [
        str(credit.game_id) for credit in reversed(credits[-10:])
    ]
    latest, *_ = checks.latest
    assert (latest.ply, latest.move_number, latest.colour, latest.san, latest.opponent) == (
        4,
        2,
        "black",
        "Qh4#",
        "Fixture White",
    )


def test_a_library_larger_than_the_bind_budget_is_read_without_writes(
    client: TestClient,
    db_session: Session,
) -> None:
    auth = auth_player(client)
    for _ in range(20):
        puzzle = seed_puzzle(db_session)
        _puzzle_finish(db_session, puzzle)
    db_session.commit()
    connection = db_session.connection().connection.driver_connection
    assert isinstance(connection, sqlite3.Connection)
    previous = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 16)
    connection.execute("PRAGMA query_only = ON")
    try:
        (line,) = _results(client, auth)["hanging_piece"].practice
        assert (line.counted, line.solved, line.share) == (20, 20, 1.0)
    finally:
        connection.execute("PRAGMA query_only = OFF")
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous)


def test_an_empty_report_names_ideas_and_does_not_share_them_with_others(
    client: TestClient,
) -> None:
    auth = auth_player(client)
    assert client.get(PATH).status_code == 401
    other = client.post("/v1/players", json={"id": "foreign-owner"}).json()["access_token"]
    assert client.get(PATH, headers={"Authorization": f"Bearer {other}"}).status_code == 403
    results = _results(client, auth)
    assert list(results) == [idea.id for idea in load_concept_graph().concepts]
    assert results["fork"].name == "Fork"
    assert not any(result.practice or result.credits for result in results.values())
    (link,) = results["castling"].diagnoses
    assert (link.type, link.shared_with, link.eligible) == ("one_to_many", ("King safety",), False)
