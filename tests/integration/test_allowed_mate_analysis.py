from __future__ import annotations

import json
from itertools import combinations, islice, permutations, product
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import chess
import pytest
import pytest_asyncio
from chess_lesson_spec import ExplanationClaim, LessonSpec
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import spot64.chess.analysis.jobs as jobs
import spot64.learning.diagnosis.arbitration as arbitration
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
    StoredSentenceProofs,
    explanation_digest,
)
from spot64.chess.games.models import Game
from spot64.explanations.assembly import grounding_context_for, resolve_explanation
from spot64.explanations.citations import saved_lesson_citations
from spot64.explanations.validator import validate_generated_explanation
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.evidence.models import Evidence
from spot64.learning.plugins.registry import PluginRegistry
from spot64.learning.tolerance import review_band, review_loss
from spot64.providers.llm import GeneratedExplanation
from spot64.providers.llm.contracts import FrameChoiceRequest

CODE = "threat_processing.allowed_mate"


class RecordedMateAdapter:
    def __init__(self, position: int | str = 0) -> None:
        fixtures = Path(__file__).parents[1] / "fixtures"
        self.case: dict[str, Any] = (
            json.loads((fixtures / "allowed_mate.json").read_text())["positions"][position]
            if isinstance(position, int)
            else json.loads((fixtures / "widened_mate_source.json").read_text())
        )
        board = chess.Board(self.case["fen"])
        board.push_uci(self.case["move"])
        self.after_fen = board.fen()
        self.requests: list[tuple[str, int | None, int]] = []

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        self.requests.append((fen, nodes, multipv))
        if nodes == 10_000 and multipv == 1:
            raw = self.case["before"] if fen == self.case["fen"] else self.case["after"]
        elif nodes == 1_000_000 and multipv == 4:
            raw = (
                self.case["mate_source"]
                if fen == self.case["fen"]
                else self.case.get("focused_after", self.case["after"])
            )
        elif fen == self.case["fen"] and nodes == 1_000_000 and multipv == 8:
            raw = self.case["verification"]
        else:
            raise AssertionError(f"Unrecorded analysis request: {fen}, {nodes}, {multipv}")
        assert fen in {self.case["fen"], self.after_fen}
        return EngineAnalysis(config={"nodes": nodes, "multipv": multipv}, raw_result=raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("force_untrusted", [False, True])
async def test_source_proof_persisted_and_material_suppression(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, force_untrusted: bool
) -> None:
    adapter = RecordedMateAdapter()
    monkeypatch.setattr(jobs, "StockfishAdapter", lambda _: adapter)
    if force_untrusted:
        monkeypatch.setattr(arbitration, "TRUSTED_CODES", TRUSTED_CODES - {CODE})
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    game = Game(
        pgn="",
        headers={"FEN": adapter.case["fen"]},
        moves=[adapter.case["move"]],
        owner_color="white",
        owner_player_id="fixture-player",
    )
    db_session.add(game)
    db_session.commit()
    await jobs.run_analysis_for_game(game, db_session, registry)

    proof = next(
        item
        for item in db_session.exec(select(Evidence)).all()
        if item.payload.get("blunder_type") == "allowed_mate"
    )
    source = next(
        item
        for item in db_session.exec(select(EngineAnalysis)).all()
        if str(item.id) == proof.payload["mate_source_analysis_id"]
    )
    assert source.config["nodes"] == 1_000_000
    assert source.raw_result == adapter.case["mate_source"]
    assert adapter.requests.count((adapter.case["fen"], 1_000_000, 4)) == 1
    assert (adapter.case["fen"], 1_000_000, 2) not in adapter.requests
    reviews = db_session.exec(select(GameMoveReview).where(GameMoveReview.game_id == game.id)).all()
    assert len(reviews) == 1
    assert (
        review_band(review_loss(reviews[0].before_probability, reviews[0].after_probability))
        == "blunder"
    )
    lessons = db_session.exec(
        select(PersistedLessonOpportunity).where(PersistedLessonOpportunity.game_id == game.id)
    ).all()
    expected_visible = CODE in TRUSTED_CODES and not force_untrusted
    assert len(lessons) == int(expected_visible)
    if expected_visible:
        lesson = lessons[0].lesson_spec
        assert lesson["diagnosis"]["primary"] == CODE
        board = chess.Board(lesson["source"]["fen"])
        for uci in lesson["explanation"]["claims"][0]["line"]:
            board.push_uci(uci)
        assert board.is_checkmate()
        assert "The threat starts with" in lesson["explanation"]["text"]
        # The four-piece fixture is covered by the bundled endgame tables.
        assert lesson["objective"]["instruction"] == "Find a move that does not allow mate."
        assert lesson["interaction"]["accepted_moves"][0]["san"] == "Rxb3+"
        assert lessons[0].verification_analysis_id == source.id


type SavedMate = tuple[Game, PersistedLessonOpportunity, Evidence, str]


@pytest_asyncio.fixture
async def saved_mate(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> SavedMate:
    adapter = RecordedMateAdapter(getattr(request, "param", 0))
    monkeypatch.setattr(jobs, "StockfishAdapter", lambda _: adapter)
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    token = client.post("/v1/players", json={"id": "mate-player"}).json()["access_token"]
    game = Game(
        pgn="",
        headers={"FEN": adapter.case["fen"]},
        moves=[adapter.case["move"]],
        owner_color="white",
        owner_player_id="mate-player",
    )
    db_session.add(game)
    db_session.commit()
    await jobs.run_analysis_for_game(game, db_session, registry)
    db_session.expire_all()
    opportunity = db_session.exec(select(PersistedLessonOpportunity)).one()
    proof = db_session.get(Evidence, opportunity.lesson_spec["diagnosis"]["evidence_refs"][0])
    assert proof is not None
    # A historical V1 replay starts with Rh1, before the engine's reply PV.
    explanation = opportunity.lesson_spec["explanation"]
    claim = dict(
        text=explanation["text"],
        evidence_ref=proof.evidence_id,
        line=[adapter.case["move"], *proof.payload["mating_line"]],
        disclosure_level=3,
    )
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {**explanation, "claims": [claim]},
    }
    db_session.commit()
    return game, opportunity, proof, token


def _read_lesson_sentences(client: TestClient, game: Game, token: str) -> dict[str, Any]:
    response = client.get(
        f"/v1/games/{game.id}/learning-opportunities",
        params={"player_id": game.owner_player_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    lesson = body["lessons"][0]
    sentences = body["explanation_sentences"][lesson["lesson_id"]]
    assert " ".join(sentence["text"] for sentence in sentences) == lesson["explanation"]["text"]
    assert "explanation_sentences" not in lesson
    return body


def test_saved_template_evidence_uses_the_search_for_each_sentence(
    client: TestClient, saved_mate: SavedMate, monkeypatch: pytest.MonkeyPatch
) -> None:
    game, _, proof, token = saved_mate

    def unexpected_search(*_args: object, **_kw: object) -> None:
        pytest.fail("Reading a saved mate lesson must not launch an engine")

    monkeypatch.setattr(chess.engine, "popen_uci", unexpected_search)
    body = _read_lesson_sentences(client, game, token)
    lesson = body["lessons"][0]
    assert body["played_moves"][lesson["lesson_id"]] == game.moves[0]
    sentences = body["explanation_sentences"][lesson["lesson_id"]]
    expected = [*game.moves, *proof.payload["mating_line"]]
    assert [sentence["moves"] for sentence in sentences[:2]] == [expected, expected[:2]]
    assert sentences[2]["moves"] == ["b1b3"]
    assert [sentence["kind"] for sentence in sentences] == ["line", "line", "line"]
    assert all(sentence["origin_fen"] == game.headers["FEN"] for sentence in sentences)
    assert body["explanation_outcomes"][lesson["lesson_id"]]["kind"] == "not_attempted"
    review = client.get(f"/v1/games/{game.id}/review", headers={"Authorization": f"Bearer {token}"})
    assert review.status_code == 200
    assert review.json()["key_moments"][0]["explanation_sentences"] == sentences

    other_token = client.post("/v1/players", json={"id": "other-learner"}).json()["access_token"]
    for path in ("learning-opportunities", "review"):
        other = client.get(
            f"/v1/games/{game.id}/{path}",
            params={"player_id": "other-learner"},
            headers={"Authorization": f"Bearer {other_token}"},
        )
        assert other.status_code == 404
        assert "explanation_sentences" not in other.json()


@pytest.mark.parametrize("damage", ["truncated", "wrong root", "missing excerpt", "historical"])
def test_unverified_saved_sentence_keeps_its_words_but_no_link(
    client: TestClient, db_session: Session, saved_mate: SavedMate, damage: str
) -> None:
    game, opportunity, proof, token = saved_mate
    text = opportunity.lesson_spec["explanation"]["text"]
    if damage == "historical":
        opportunity.lesson_spec = {**opportunity.lesson_spec, "explanation": {"text": text}}
        opportunity.explanation_outcome = None
        opportunity.explanation_digest = None
    else:
        reply_id = UUID(proof.payload["reply_analysis_id"])
        reply = db_session.get(EngineAnalysis, reply_id)
        assert reply is not None
        if damage == "truncated":
            reply.raw_result = [{**reply.raw_result[0], "pv": []}]
        elif damage == "missing excerpt":
            payload = dict(proof.payload)
            del payload["reply_analysis_id"]
            proof.payload = payload
        else:
            # Identical moves and engine scores are not evidence from a different root.
            reply.position_id = opportunity.source_position_id
    db_session.commit()

    body = _read_lesson_sentences(client, game, token)
    lesson_id = str(opportunity.id)
    sentences = body["explanation_sentences"][lesson_id]
    assert {sentence["kind"] for sentence in sentences} == {"unavailable"}
    assert all(not sentence["moves"] and sentence["origin_fen"] is None for sentence in sentences)
    if damage == "historical":
        assert lesson_id not in body["explanation_outcomes"]


@pytest.mark.asyncio
async def test_local_frames_keep_separate_replays_when_searches_share_a_move(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    lesson = LessonSpec.model_validate(opportunity.lesson_spec)
    assert lesson.diagnosis is not None
    fen = lesson.source.fen
    board = chess.Board(fen)
    played = board.parse_uci(game.moves[0])
    best = board.parse_uci(proof.payload["fast_line"][0])
    played_text = f"You played {board.san(played)}."
    best_text = f"The engine preferred {board.san(best)}."
    mate_line = [played.uci(), *proof.payload["mating_line"]]

    class LocalChoice:
        model_identity = "ollama/local-frames"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            labels = {
                text: int(number)
                for row in request.messages[-1].content.splitlines()
                if (number := row.partition(". ")[0]).isdigit()
                if (text := row.partition(". ")[2])
            }
            lead = next(text for text in labels if "can force mate" in text)
            return {
                "frames": [labels[lead], labels[played_text], labels[best_text]],
                "opener": None,
            }

    stored: StoredSentenceProofs = []
    lesson.explanation, outcome = await resolve_explanation(
        lesson.diagnosis,
        [proof],
        fen,
        local_provider=LocalChoice(),
        environment={},
        sentence_proofs=stored,
    )
    assert outcome.kind == "accepted"
    opportunity.lesson_spec = lesson.model_dump(mode="json")
    opportunity.explanation_digest = explanation_digest(lesson.explanation)
    opportunity.explanation_outcome = outcome.kind
    opportunity.explanation_model = outcome.model
    opportunity.explanation_sentence_proofs = stored
    db_session.commit()

    body = _read_lesson_sentences(client, game, token)
    mate, actual, alternative = body["explanation_sentences"][str(opportunity.id)]
    assert mate["moves"] == mate_line
    assert (actual["text"], actual["moves"]) == (played_text, [played.uci()])
    assert (alternative["text"], alternative["moves"]) == (best_text, [best.uci()])
    # The mate lead rests on the mating line and the position before the move,
    # rebuilt from the saved searches although only the line was stored.
    assert [(p["text"], p["kind"], p["moves"]) for p in mate["premises"]] == [
        ("The mating line", "line", mate_line),
        ("The position before your move", "fact", []),
    ]
    assert all(p["origin_fen"] == fen and not p["premises"] for p in mate["premises"])
    assert actual["premises"] == [] and alternative["premises"] == []

    # The deeper mate-source search can share the move but cannot authenticate
    # the fast-pass move when the latter's original saved result is damaged.
    search = db_session.get(EngineAnalysis, UUID(proof.payload["fast_analysis_id"]))
    assert search is not None
    search.raw_result = []
    db_session.commit()
    body = _read_lesson_sentences(client, game, token)
    mate, actual, alternative = body["explanation_sentences"][str(opportunity.id)]
    assert mate["moves"] == mate_line and actual["moves"] == [played.uci()]
    assert alternative["kind"] == "unavailable" and not alternative["moves"]


def test_saved_model_proof_tracks_the_validated_sentence_not_its_san(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    lesson = LessonSpec.model_validate(opportunity.lesson_spec)
    assert lesson.diagnosis is not None and lesson.explanation is not None
    fen = lesson.source.fen
    context = grounding_context_for(lesson.diagnosis, [proof], fen)
    assert context.slots is not None
    complete_line = lesson.explanation.claims[0].line
    mate = next(
        slot
        for slot in context.slots.slots_for(proof.evidence_id).values()
        if slot.name.startswith("mate:") and slot.citation == complete_line
    )
    played = "{played}"
    template = f"The evaluation was {{eval_before}}. You played {played}. "
    template += f"After {played}, {{{mate.name}}}. Look again."
    validated: StoredSentenceProofs = []
    explanation = validate_generated_explanation(
        GeneratedExplanation(
            claims=(
                ExplanationClaim(text=template, evidence_ref=proof.evidence_id, disclosure_level=1),
            )
        ),
        context,
        sentence_proofs=validated,
    )
    explanation.deterministic_text = lesson.explanation.text
    lesson.explanation = explanation
    opportunity.lesson_spec = lesson.model_dump(mode="json")
    opportunity.explanation_digest = explanation_digest(explanation)
    opportunity.explanation_outcome = "accepted"
    opportunity.explanation_model = "ollama/fixture"
    opportunity.explanation_sentence_proofs = validated
    db_session.commit()

    body = _read_lesson_sentences(client, game, token)
    lesson_id = str(opportunity.id)
    sentences = body["explanation_sentences"][lesson_id]
    assert [sentence["kind"] for sentence in sentences] == ["fact", "line", "line", "advice"]
    assert [sentence["moves"] for sentence in sentences] == [
        [],
        list(complete_line[:1]),
        list(complete_line),
        [],
    ]
    assert body["explanation_outcomes"][lesson_id]["kind"] == "accepted"

    # A checked model claim saved before the per-sentence side output is not recoverable.
    opportunity.explanation_sentence_proofs = None
    db_session.commit()
    old = _read_lesson_sentences(client, game, token)["explanation_sentences"][lesson_id]
    assert [sentence["text"] for sentence in old] == [sentence["text"] for sentence in sentences]
    assert [sentence["kind"] for sentence in old] == ["unavailable"] * len(sentences)

    # Stale sentence offsets never get applied to edited wording, even if the same
    # game analysis and the original per-sentence proof are still present.
    edited = explanation.text.replace("Look again.", "Look once more.")
    explanation.text = edited
    explanation.claims[0] = explanation.claims[0].model_copy(update={"text": edited})
    opportunity.lesson_spec = lesson.model_dump(mode="json")
    opportunity.explanation_sentence_proofs = validated
    db_session.commit()
    changed = _read_lesson_sentences(client, game, token)["explanation_sentences"][lesson_id]
    assert changed[-1]["text"] == "Look once more."
    assert {sentence["kind"] for sentence in changed} == {"unavailable"}


def test_saved_lesson_replays_only_the_search_that_supplied_the_mate(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    board = chess.Board(game.headers["FEN"])
    sources = saved_lesson_citations(db_session, opportunity, proof, board)
    by_role = {s.analysis_field: s for s in sources.verified if s.rank == 0}
    fast, reply = by_role["fast_analysis_id"], by_role["reply_analysis_id"]
    assert (fast.root_fen, fast.pv, fast.score_cp) == (board.fen(), ("b1b3", "c3b3"), -5)
    assert (reply.root_fen, reply.pv, reply.score_mate) == (
        proof.payload["after_fen"],
        ("b3b2",),
        1,
    )
    assert by_role["focused_analysis_id"].analysis_id != reply.analysis_id
    assert by_role["mate_source_analysis_id"].root_fen == fast.root_fen
    assert by_role["mate_source_analysis_id"].analysis_id != fast.analysis_id
    assert by_role["mate_source_analysis_id"].score_cp == 0
    # Both searches start Rxb3+ Kxb3. A valid excerpt retains the fast
    # search's score; naming the deeper search cannot authenticate that score.
    for search_id, expected in (
        (fast.analysis_id, True),
        (by_role["mate_source_analysis_id"].analysis_id, False),
    ):
        excerpt = proof.model_copy(
            update={
                "payload": {**proof.payload, "fast_line": ["b1b3"], "fast_analysis_id": search_id}
            }
        )
        recovered = saved_lesson_citations(db_session, opportunity, excerpt, board)
        assert any(s.analysis_field == "fast_analysis_id" for s in recovered.verified) == expected

    moves = [*reply.lead_in, *reply.pv]
    explanation = opportunity.lesson_spec["explanation"]

    def read() -> dict[str, Any]:
        response = client.get(
            f"/v1/games/{game.id}/learning-opportunities",
            params={"player_id": "mate-player"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        return response.json()["lessons"][0]["explanation"]

    assert read()["claims"][0]["line"] == ["b1h1", "b3b2"]
    # Missing before_fen is recoverable from the owned source position.
    proof.payload = {k: v for k, v in proof.payload.items() if k != "before_fen"}
    db_session.commit()
    assert read()["claims"][0]["line"] == moves
    # The focused result still has the same PV and score. Only its ID changes.
    proof.payload = {
        **proof.payload,
        "reply_analysis_id": by_role["focused_analysis_id"].analysis_id,
    }
    db_session.commit()
    swapped = read()
    assert swapped["claims"][0]["line"] == []
    review = client.get(f"/v1/games/{game.id}/review", headers={"Authorization": f"Bearer {token}"})
    assert review.status_code == 200
    assert review.json()["key_moments"][0]["lesson"]["explanation"] == swapped
    # Missing and substituted IDs both leave the historical prose available.
    proof.payload = {k: v for k, v in proof.payload.items() if k != "reply_analysis_id"}
    db_session.commit()
    unknown = read()
    assert unknown["claims"][0]["line"] == []
    assert unknown["text"] == explanation["text"]
    retry = client.post(
        f"/v1/puzzles/mistakes/{opportunity.id}/start", headers={"Authorization": f"Bearer {token}"}
    )
    assert retry.status_code == 200
    assert retry.json()["moment"]["lesson"]["explanation"] == unknown
    assert opportunity.lesson_spec["explanation"]["claims"][0]["line"] == moves


def test_legacy_reply_and_review_backfill(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    headers = {"Authorization": f"Bearer {token}"}
    row = db_session.exec(select(GameMoveReview)).one()
    reply = db_session.get(EngineAnalysis, row.after_analysis_id)
    assert reply is not None
    original = reply.raw_result
    reply.raw_result = original[0]  # type: ignore[assignment]  # Historical single-object shape.
    db_session.commit()
    review = client.get(f"/v1/games/{game.id}/review", headers=headers)
    assert review.status_code == 200
    legacy = review.json()["key_moments"][0]["lesson"]["explanation"]
    assert legacy["text"] == opportunity.lesson_spec["explanation"]["text"]
    assert legacy["claims"][0]["line"] == []

    reply.raw_result = original
    db_session.delete(row)
    db_session.add(AnalysisJob(game_id=game.id, status="completed"))
    db_session.commit()
    rebuilt = client.post(f"/v1/games/{game.id}/review/backfill", headers=headers)
    assert rebuilt.status_code == 200
    assert db_session.exec(select(GameMoveReview)).one().after_analysis_id != reply.id
    for search_id, expected in ((str(reply.id), ["b1h1", "b3b2"]), (proof.engine_analysis_id, [])):
        proof.payload = {**proof.payload, "reply_analysis_id": search_id}
        db_session.commit()
        result = client.get(f"/v1/games/{game.id}/review", headers=headers)
        assert result.status_code == 200
        assert (
            result.json()["key_moments"][0]["lesson"]["explanation"]["claims"][0]["line"]
            == expected
        )


def test_missing_ids_or_excerpts_cannot_resolve_a_shared_prefix(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    explanation = opportunity.lesson_spec["explanation"]
    prefix = proof.payload["fast_line"][:2]
    assert prefix == proof.payload["mate_source_multipv"][0]["pv"][:2]
    claim = {**explanation["claims"][0], "line": prefix}
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {**explanation, "claims": [claim]},
    }
    original = proof.payload
    for payload in (
        original,
        {**original, "fast_analysis_id": original["mate_source_analysis_id"]},
        {k: v for k, v in original.items() if k != "fast_analysis_id"},
        {k: v for k, v in original.items() if k not in {"fast_analysis_id", "fast_line"}},
        {k: v for k, v in original.items() if k != "mate_source_multipv"},
        {
            k: v
            for k, v in original.items()
            if k not in {"mate_source_analysis_id", "mate_source_multipv"}
        },
        {
            **original,
            "mate_source_multipv": [{**original["mate_source_multipv"][0], "pv": prefix[:1]}],
        },
    ):
        proof.payload = payload
        db_session.commit()
        result = client.get(
            f"/v1/games/{game.id}/review", headers={"Authorization": f"Bearer {token}"}
        )
        assert result.status_code == 200
        returned = result.json()["key_moments"][0]["lesson"]["explanation"]
        assert returned["claims"][0]["line"] == []
        assert returned["text"] == explanation["text"]


def _four_game_lessons(
    client: TestClient, game: Game, opportunity: PersistedLessonOpportunity, token: str
) -> tuple[dict[str, Any], ...]:
    headers = {"Authorization": f"Bearer {token}"}
    player = {"player_id": "mate-player"}
    game_lessons = client.get(
        f"/v1/games/{game.id}/learning-opportunities", headers=headers, params=player
    )
    daily = client.get("/v1/learning/session", headers=headers, params=player)
    review = client.get(f"/v1/games/{game.id}/review", headers=headers)
    puzzle = client.post(f"/v1/puzzles/mistakes/{opportunity.id}/start", headers=headers)
    for response in (game_lessons, daily, review, puzzle):
        assert response.status_code == 200
    return (
        game_lessons.json()["lessons"][0],
        daily.json()["lessons"][0],
        review.json()["key_moments"][0]["lesson"],
        puzzle.json()["moment"]["lesson"],
    )


@pytest.mark.parametrize("saved_mate", [1], indirect=True, ids=["mate-in-two"])
@pytest.mark.parametrize("shape", ["ranked", "legacy", "unknown", "truncated"])
def test_deleting_evidence_cannot_add_a_legacy_replay(
    client: TestClient, db_session: Session, saved_mate: SavedMate, shape: str
) -> None:
    game, opportunity, proof, token = saved_mate
    companion = db_session.exec(
        select(Evidence).where(
            Evidence.kind == "engine_analysis",
            Evidence.engine_analysis_id == proof.engine_analysis_id,
        )
    ).one()
    recorded = companion.payload
    diagnostic = {**proof.payload, "proving_line": proof.payload["proving_line"][:-1]}
    assert 0 < len(diagnostic["proving_line"]) < len(diagnostic["mating_line"])
    fast = db_session.get(EngineAnalysis, UUID(diagnostic["fast_analysis_id"]))
    assert fast is not None
    shared = diagnostic["fast_line"][:2]
    assert shared == diagnostic["mate_source_multipv"][0]["pv"][:2]
    if shape == "truncated":
        fast.raw_result = [{"pv": [shared[0], "unreadable"]}]
    elif shape != "ranked":
        fast.raw_result = fast.raw_result[0] if shape == "legacy" else {}  # type: ignore[assignment]
    explanation = opportunity.lesson_spec["explanation"]
    known = explanation["claims"][0]
    objective = {"command": "animate_line", "moves": shared[:1], "description": "Accepted move"}
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {
            **explanation,
            "claims": [{**known, "line": shared}, known],
            "visualizations": [objective],
        },
    }
    fields = (
        "fast_line",
        "fast_analysis_id",
        "reply_analysis_id",
        "proving_line",
        "mating_line",
        "focused_line",
        "focused_multipv",
        "focused_analysis_id",
        "mate_source_multipv",
        "mate_source_analysis_id",
    )
    playable: dict[tuple[int, frozenset[str]], set[tuple[str, ...]]] = {}
    for removed in [(), *combinations(fields, 1), *combinations(fields, 2)]:
        proof.payload = {k: v for k, v in diagnostic.items() if k not in removed}
        companion.payload = {k: v for k, v in recorded.items() if k not in removed}
        db_session.commit()
        for reader, lesson in enumerate(_four_game_lessons(client, game, opportunity, token)):
            result = lesson["explanation"]
            assert result["text"] == explanation["text"]
            assert result["claims"][0]["line"] == [], removed
            lines = {tuple(c["line"]) for c in result["claims"] if c["line"]}
            deleted = frozenset(removed)
            for field in deleted:
                assert lines <= playable[reader, deleted - {field}], (reader, removed)
            playable[reader, deleted] = lines
            if not removed:
                assert result["claims"][1]["line"] == known["line"]
            assert [d["moves"] for d in result["visualizations"]] == [shared[:1]]


@pytest.mark.parametrize("saved_mate", [1], indirect=True, ids=["mate-in-two"])
def test_original_rows_supply_the_score_and_position(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    original = proof.payload
    board = chess.Board(game.headers["FEN"])
    search = db_session.get(EngineAnalysis, UUID(original["mate_source_analysis_id"]))
    assert search is not None
    rank = 1
    actual = search.raw_result[rank]
    score_field = "score_mate" if actual.get("score_mate") is not None else "score_cp"
    preferred = actual["pv"][:4]
    shared = original["fast_line"][:2]
    explanation = opportunity.lesson_spec["explanation"]
    played = explanation["claims"][0]
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {
            **explanation,
            "claims": [{**played, "line": shared}, {**played, "line": preferred}, played],
            "visualizations": [
                {"command": "animate_line", "moves": shared[:1], "description": "Accepted move"}
            ],
        },
    }
    for states in product(("correct", "conflicting", "absent"), repeat=3):
        entries = [dict(entry) for entry in original["mate_source_multipv"]]
        payload = {**original, "mate_source_multipv": entries}
        for state, field in zip(states, ("before_fen", "after_fen", score_field), strict=True):
            target = entries[rank] if field == score_field else payload
            if state == "conflicting":
                target[field] = (
                    actual[score_field] + 10 if field == score_field else chess.STARTING_FEN
                )
            elif state == "absent":
                target.pop(field)
        proof.payload = payload
        db_session.commit()
        saved = saved_lesson_citations(db_session, opportunity, proof, board)
        scores = [
            (s.root_fen, s.score_cp, s.score_mate)
            for s in saved.verified
            if s.analysis_field == "mate_source_analysis_id" and s.rank == rank
        ]
        agrees = states[2] != "conflicting"
        assert scores == (
            [(board.fen(), actual.get("score_cp"), actual.get("score_mate"))] if agrees else []
        )
        for lesson in _four_game_lessons(client, game, opportunity, token):
            result = lesson["explanation"]
            assert result["text"] == explanation["text"]
            assert [c["line"] for c in result["claims"]] == [
                [],
                preferred if agrees else [],
                played["line"],
            ], states
            assert [d["moves"] for d in result["visualizations"]] == [shared[:1]]


@pytest.mark.parametrize("saved_mate", [1], indirect=True, ids=["mate-in-two"])
def test_saved_multipv_excerpt_uses_the_original_candidate_rank(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    payload = proof.payload
    entries = payload["mate_source_multipv"]
    second = entries[1]
    moves = second["pv"][:4]
    explanation = opportunity.lesson_spec["explanation"]
    claim = {**explanation["claims"][0], "line": moves}
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {**explanation, "claims": [claim]},
    }
    for copied in (entries, entries[1:], [entries[0], *entries], [second]):
        proof.payload = {**payload, "mate_source_multipv": copied}
        db_session.commit()
        sources = saved_lesson_citations(
            db_session, opportunity, proof, chess.Board(game.headers["FEN"])
        )
        candidate = next(
            s
            for s in sources.verified
            if s.analysis_field == "mate_source_analysis_id" and s.pv[:4] == tuple(moves)
        )
        assert (candidate.rank, candidate.score_cp, candidate.score_mate) == (
            1,
            second.get("score_cp"),
            second.get("score_mate"),
        )
        for lesson in _four_game_lessons(client, game, opportunity, token):
            assert lesson["explanation"]["claims"][0]["line"] == moves


@pytest.mark.parametrize("saved_mate", [1], indirect=True, ids=["mate-in-two"])
def test_focused_rank_zero_excerpts_verify_independently(
    db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, _ = saved_mate
    board = chess.Board(game.headers["FEN"])
    payload = proof.payload
    top = payload["focused_multipv"][0]
    full = tuple(top["pv"])
    assert len(full) > 1
    for update in (
        {"focused_multipv": [{**top, "pv": list(full[:-1])}]},
        {"focused_line": list(full[:-1])},
        {"focused_multipv": []},
        {"focused_line": []},
    ):
        excerpt = proof.model_copy(update={"payload": {**payload, **update}})
        sources = saved_lesson_citations(db_session, opportunity, excerpt, board)
        assert any(
            s.analysis_id == proof.engine_analysis_id
            and s.analysis_field == "focused_analysis_id"
            and s.rank == 0
            and s.pv == full
            for s in sources.verified
        )


@pytest.mark.parametrize("saved_mate", [1], indirect=True, ids=["mate-in-two"])
def test_saved_excerpt_stops_at_first_unverified_ply(
    db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, _ = saved_mate
    board = chess.Board(game.headers["FEN"])
    original = proof.payload
    entry = original["mate_source_multipv"][1]
    prefix = entry["pv"][:2]
    for moves in (prefix, [*prefix, "invalid"], [*prefix, None]):
        proof.payload = {
            **original,
            "mate_source_multipv": [original["mate_source_multipv"][0], {**entry, "pv": moves}],
        }
        saved = saved_lesson_citations(db_session, opportunity, proof, board)
        assert saved.supports(board, proof, tuple(prefix))
        assert not saved.supports(board, proof, tuple(entry["pv"][:3]))


@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
def test_widened_objective_cannot_stand_in_for_the_mate_source(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    board = chess.Board(game.headers["FEN"])
    mate_source = db_session.get(EngineAnalysis, UUID(proof.payload["mate_source_analysis_id"]))
    assert mate_source is not None
    companion = db_session.exec(
        select(Evidence).where(
            Evidence.kind == "engine_analysis",
            Evidence.engine_analysis_id == proof.engine_analysis_id,
        )
    ).one()
    assert companion.payload["mate_source_analysis_id"] == str(mate_source.id)
    widened = db_session.get(EngineAnalysis, opportunity.verification_analysis_id)
    assert widened is not None and widened.config["multipv"] == 8
    payload = proof.payload
    moves = mate_source.raw_result[1]["pv"][:3]
    explanation = opportunity.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    objective = widened.raw_result[0]["pv"][:1]
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {
            **explanation,
            "claims": [{**reply, "line": moves}, reply],
            "visualizations": [
                {"command": "animate_line", "moves": objective, "description": "Accepted move"}
            ],
        },
    }
    duplicate = EngineAnalysis(
        position_id=mate_source.position_id,
        created_at=mate_source.created_at,
        config=mate_source.config,
        raw_result=mate_source.raw_result,
    )
    db_session.add(duplicate)
    for identity, playable in (
        (str(mate_source.id), True),
        (str(duplicate.id), False),
        (str(widened.id), False),
        (None, False),
    ):
        proof.payload = {**payload, "mate_source_analysis_id": identity}
        db_session.commit()
        saved = saved_lesson_citations(db_session, opportunity, proof, board)
        assert (
            any(
                s.analysis_id == str(mate_source.id)
                and s.rank == 1
                and s.score_cp == mate_source.raw_result[1].get("score_cp")
                and s.score_mate == mate_source.raw_result[1].get("score_mate")
                for s in saved.verified
            )
            == playable
        )
        for lesson in _four_game_lessons(client, game, opportunity, token):
            result = lesson["explanation"]
            assert [c["line"] for c in result["claims"]] == [
                moves if playable else [],
                reply["line"],
            ]
            assert [v["moves"] for v in result["visualizations"]] == [objective]
    proof.payload = payload
    original_companion = companion.payload
    companion.payload = {
        k: v for k, v in original_companion.items() if k != "mate_source_analysis_id"
    }
    for missing_row in (False, True):
        if missing_row:
            companion.payload = original_companion
            db_session.delete(mate_source)
            proof.payload = {**payload, "mate_source_analysis_id": str(duplicate.id)}
        db_session.commit()
        for lesson in _four_game_lessons(client, game, opportunity, token):
            result = lesson["explanation"]
            assert result["text"] == explanation["text"]
            assert [c["line"] for c in result["claims"]] == [[], reply["line"]]
            assert [v["moves"] for v in result["visualizations"]] == [objective]


@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
@pytest.mark.parametrize(
    "field,value,words",
    [
        ("score_mate", 9, "This candidate gives mate in 9."),
        ("score_mate", 30, "This candidate gives mate in thirty."),
        ("score_mate", 32, "This candidate gives mate in thirty-two."),
        ("score_cp", -75, "This candidate scores −0.75."),
    ],
)
def test_scored_claim_requires_the_score_of_its_original_candidate(
    client: TestClient,
    db_session: Session,
    saved_mate: SavedMate,
    field: str,
    value: int,
    words: str,
) -> None:
    game, lesson, proof, token = saved_mate
    search = db_session.get(EngineAnalysis, UUID(proof.payload["mate_source_analysis_id"]))
    assert search is not None
    lines = search.raw_result
    moves = lines[1]["pv"][:3]
    # An excerpt without a score can identify the candidate but cannot supply
    # or contradict the score being varied on the original search below.
    excerpts = list(proof.payload["mate_source_multipv"])
    excerpts[1] = {"pv": moves}
    proof.payload = {**proof.payload, "mate_source_multipv": excerpts}
    explanation = lesson.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    lesson.lesson_spec = {
        **lesson.lesson_spec,
        "explanation": {
            **explanation,
            "claims": [
                {**reply, "line": moves, "text": words},
                {**reply, "line": moves, "text": "Follow this variation."},
                reply,
            ],
        },
    }
    for score in (value, None, 2):
        candidate = {k: v for k, v in lines[1].items() if k not in ("score_cp", "score_mate")}
        if score is not None:
            candidate[field] = score
        search.raw_result = [lines[0], candidate, *lines[2:]]
        db_session.commit()
        for shown in _four_game_lessons(client, game, lesson, token):
            claims = shown["explanation"]["claims"]
            assert claims[0]["text"] == words
            assert [c["line"] for c in claims] == [
                moves if score == value else [],
                moves,
                reply["line"],
            ]


@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
def test_mate_score_names_the_side_from_the_original_root(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, lesson, proof, token = saved_mate
    explanation = lesson.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    moves = proof.payload["mate_source_multipv"][1]["pv"][:3]
    for line, count, winner in ((moves, 9, "White"), (reply["line"], 1, "Black")):
        other = "Black" if winner == "White" else "White"
        statements = (
            (f"{winner} has mate in {count}.", True),
            (f"{other} has mate in {count}.", False),
            (f"{winner} can mate in {count}.", True),
            (f"{other} can mate in {count}.", False),
            (f"{winner} can checkmate {other} in {count}.", True),
            (f"{other} can checkmate {winner} in {count}.", False),
            (f"{other} is mated in {count}.", True),
            (f"{winner} is mated in {count}.", False),
            (f"{other} is checkmated in {count}.", True),
            (f"{winner} is checkmated in {count}.", False),
            (f"{other} is checkmated after {count} moves.", True),
            (f"{winner} is checkmated after {count} moves.", False),
            (f"{other} will get checkmated in {count} moves.", True),
            (f"{winner} will get checkmated in {count} moves.", False),
            (f"{winner} is checkmated exactly {count} moves from now.", False),
            (f"{other} is checkmated exactly {count} moves from now.", False),
            (f"{other} is checkmated after {count} plies.", False),
            (f"You are checkmated after {count} moves.", winner == "Black"),
            (f"Your opponent is checkmated after {count} moves.", winner == "White"),
            ("You allow mate.", winner == "Black"),
            ("Your opponent allows mate.", winner == "White"),
            (f"{other} is checkmated.", winner == "Black"),
            (f"{winner} is checkmated.", False),
            (f"M±{count}", False),
            (f"−#{count}", winner == "Black"),
            (f"−M{count}", winner == "Black"),
            (f"+M{count}", winner == "White"),
            (f"−M+{count}", False),
            (f"{winner} mates in {count}/{count + 1} moves.", False),
            ("Follow the continuation on the board.", True),
            (f"{other} is checkmated by {winner} in {count}.", True),
            (f"{winner} is checkmated in {count} by {other}.", False),
            (f"There is mate in {count} for {winner}.", True),
            (f"There is mate in {count} for {other}.", False),
            (f"M–{count}", winner == "Black"),
            (f"M—{count}", winner == "Black"),
            (f"M+{count}", winner == "White"),
        )
        lesson.lesson_spec = {
            **lesson.lesson_spec,
            "explanation": {
                **explanation,
                "claims": [{**reply, "text": text, "line": line} for text, _ in statements],
            },
        }
        db_session.commit()
        for shown in _four_game_lessons(client, game, lesson, token):
            claims = shown["explanation"]["claims"]
            assert [(c["text"], c["line"]) for c in claims] == [
                (text, line if supported else []) for text, supported in statements
            ]


def test_hint_repair_cannot_rebind_the_original_mate_source(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, lesson, proof, token = saved_mate
    original = db_session.get(EngineAnalysis, lesson.verification_analysis_id)
    assert original is not None
    assert str(original.id) == proof.payload["mate_source_analysis_id"]
    other = EngineAnalysis(
        position_id=original.position_id, config=original.config, raw_result=original.raw_result
    )
    db_session.add(other)
    proof.payload = {**proof.payload, "mate_source_analysis_id": str(other.id)}
    explanation = lesson.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    moves = original.raw_result[1]["pv"][:3]
    lesson.lesson_spec = {
        **lesson.lesson_spec,
        "hints": [],
        "explanation": {**explanation, "claims": [{**reply, "line": moves}, reply]},
    }
    db_session.delete(original)
    db_session.commit()
    for shown in _four_game_lessons(client, game, lesson, token):
        assert [c["line"] for c in shown["explanation"]["claims"]] == [[], reply["line"]]
        assert shown["explanation"]["text"] == explanation["text"]
    db_session.refresh(lesson)
    assert lesson.verification_analysis_id == other.id


_REPLAY_SHARDS = 4


@pytest.mark.parametrize("shard", range(_REPLAY_SHARDS))
@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
def test_saved_replay_checks_the_displayed_summary_and_claim(
    client: TestClient, db_session: Session, saved_mate: SavedMate, shard: int
) -> None:
    game, lesson, proof, token = saved_mate
    explanation = lesson.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    candidate = proof.payload["mate_source_multipv"][1]["pv"][:3]
    neutral = "Follow this variation."
    recorded = ("Qc8", "Qc4", "Rc1")
    orders = [
        ("Play " + separator.join(moves) + ".", neutral, candidate, moves == recorded)
        for moves, separator in product(permutations(recorded), (", then ", " and "))
    ]
    annotated = [
        (f"The continuation is 1. Qc8+{mark} {second} 2. Rc1+.", candidate, second == "Qc4")
        for mark, second in product(
            ("!", "?", "!!", "??", "!?", "?!", " $1", "$14 $146"), ("Qc4", "e5")
        )
    ]
    commented = [
        (f"The continuation is 1. Qc8+ {comment} {second} 2. Rc1+.", candidate, second == "Qc4")
        for comment, second in product(
            (
                "{a forcing move}",
                "{compare e5} $1 {another note}",
                "{a note\non two lines}",
                "; a note about e5\n",
            ),
            ("Qc4", "e5"),
        )
    ]
    stated_results = [
        (f"{side} {predicate}.", line, side == "Black" and line == reply["line"])
        for side, predicate, line in product(
            ("White", "Black"),
            (
                "wins this game",
                "wins that game",
                "wins this hard-fought game",
                "has already won",
                "has won convincingly",
            ),
            (candidate, reply["line"]),
        )
    ]
    observations = [
        ("Play Qc8+, and c5 is now controlled.", candidate, True),
        ("Play Qc8+, and c5 falls under White's control.", candidate, True),
        ("Play Qc8+ and e5 and Rc1+.", candidate, False),
        ("Play Qc8+ and e5 to continue.", candidate, False),
        ("Play Qc8+ and e5 immediately, then Rc1+.", candidate, False),
        ("Play Qc8+ and Qc4 immediately, then Rc1+.", candidate, True),
        ("Play Qc8+ and Rc1+ immediately, then Qc4.", candidate, False),
        ("Play Qc8+, and c5 immediately becomes available.", candidate, True),
        ("Play Qc8+. Black immediately replies with e5. White plays Rc1+.", candidate, False),
        ("Play Qc8+. Black immediately replies with Qc4. White plays Rc1+.", candidate, True),
        ("Play Rc1+. Black immediately replies with Qc4. White plays Qc8+.", candidate, False),
        ("White plays Qc8+. White plays Rc1+.", candidate, True),
        ("White plays Qc8+ before White plays Rc1+.", candidate, True),
        ("White plays Qc8+ right before White plays Rc1+.", candidate, False),
        ("Before White plays Rc1+, White plays Qc8+.", candidate, True),
        ("Right before White plays Rc1+, White plays Qc8+.", candidate, False),
        ("Before White plays Rc1+, as expected, Black plays Qc4.", candidate, True),
        ("Before White plays Qc8+, as expected, Black plays Qc4.", candidate, False),
        ("After White plays Rc1+ (as expected), Black plays Qc4.", candidate, False),
        ("After White plays Qc8+ (as expected), Black plays Qc4.", candidate, True),
        ("Black plays Qc4 (a check) before White plays Rc1+.", candidate, False),
        ("White plays Qc8 (a check) before White plays Rc1+.", candidate, True),
        ("White plays Qc8 (a check). The final position is stalemate.", candidate, False),
        ("White plays Qc8+. Then the king is on c3. White plays Rc1+.", candidate, True),
        ("White plays Qc8+. White plays Rc2.", candidate, False),
        ("White plays Qc8+. Then Black plays Qc4.", candidate, True),
        ("Qc4 is first, Qc8+ is second.", candidate, False),
        ("Black plays Qc4 first. White plays Qc8+ second.", candidate, False),
        ("White plays Qc8+ first. Black plays Qc4 second.", candidate, True),
        ("Black plays Qc4 second. White plays Qc8+ first.", candidate, True),
        ("White plays Rc1+ last. Black plays Qc4 second.", candidate, True),
        ("Look at the square c4 first. White then plays Qc8+.", candidate, True),
        ("White plays c4 first. Black plays Qc4 second.", candidate, False),
        ("Black first plays Qc4. White plays Qc8+.", candidate, False),
        ("First, Black plays Qc4. White plays Qc8+.", candidate, False),
        ("First, c4 should be watched. White then plays Qc8+.", candidate, True),
        ("First, c4 to gain space. White plays Qc8+.", candidate, False),
        ("First, c4 in order to gain space. White plays Qc8+.", candidate, False),
        ("First, c4 for more space. White plays Qc8+.", candidate, False),
        ("First, c4 must be guarded to stop the queen. White plays Qc8+.", candidate, True),
        ("First, c4 and d4 are key squares. White then plays Qc8+.", candidate, True),
        ("First, c4 is covered by Black's queen. White then plays Qc8+.", candidate, True),
        ("First, c4 is attacked by Black's queen. White then plays Qc8+.", candidate, True),
        ("First, c4 is attacked and White then plays Qc8+.", candidate, True),
        ("First, c4 is attacked by Black's queen. White then plays Qd8.", candidate, False),
        ("First, c4 is then followed by Qc8+.", candidate, False),
        ("First, c4 goes first. White plays Qc8+.", candidate, False),
        ("First, c4 is a square the queen can move to. White then plays Qc8+.", candidate, True),
        ("First, c4 is a square the queen can move to. White then plays Qd8.", candidate, False),
        ("First, c4 is the square Black plays before White plays Qc8+.", candidate, False),
        ("First, c4 is available for the queen to play. White then plays Qc8+.", candidate, True),
        ("First, c4 is available for the queen to play. White then plays Qd8.", candidate, False),
        ("c4 is the square Black plays before White plays Qc8+.", candidate, False),
        ("c4 is available for the queen to play. White then plays Qc8+.", candidate, True),
        ("On the first move, Black plays Qc4. White plays Qc8+.", candidate, False),
        ("On the second move, Black plays Qc4. White plays Qc8+.", candidate, True),
        ("Black plays Qc4, only then does White play Qc8+.", candidate, False),
        ("White plays Qc8+, only then does Black play Qc4.", candidate, True),
        ("Black plays Qc4, at which point White plays Qc8+.", candidate, False),
        ("Black plays Qc4. At which point White plays Qc8+.", candidate, False),
        ("The queen starts on the eighth rank. White plays Qc8+.", candidate, True),
        ("Black plays Qc4. White afterwards plays Qc8+.", candidate, False),
        ("White plays Qc8+. Black afterwards plays Qc4.", candidate, True),
        ("Black plays Qc4. White plays Qc8+ afterwards.", candidate, False),
        ("White plays Qc8+. Black plays Qc4 afterwards.", candidate, True),
        ("Black plays Qc4 second. White plays Qc8+ next.", candidate, False),
        ("White plays Qc8+ first. Black plays Qc4 next.", candidate, True),
        ("White plays Qc8+ first. White plays Rc1+ next.", candidate, False),
        ("Black plays Qc4 second. White plays Qc8+ shortly thereafter.", candidate, False),
        ("Black carefully plays Qc8+.", candidate, False),
        ("White carefully plays Qc8+.", candidate, True),
        ("Black, with an unfamiliar turn of phrase, elects to play Qc8+.", candidate, False),
        ("Qc8+ was played by Black. Black replies with Qc4.", candidate, False),
        ("Qc8+ was played by White. Black replies with Qc4.", candidate, True),
        ("Qc8+ (played by Black).", candidate, False),
        ("Qc8+ (played by White).", candidate, True),
        ("White plays Qc8+ first. White immediately plays Rc1+.", candidate, False),
        ("White plays Qc8+ first. Black immediately plays Qc4.", candidate, True),
        ("White plays Qc8+ first. White plays Rc1+ (immediately afterwards).", candidate, False),
        ("Black plays Qc4. White plays Qc8+ as its second move.", candidate, False),
        ("At what I call the first turning point, Black plays Qc4.", candidate, False),
        ("First, c4 and d4 are played before White plays Qc8+.", candidate, False),
        ("First, c4 and d4 are the first two moves. White then plays Qc8+.", candidate, False),
        ("First, c4 is played to gain space. White then plays Qc8+.", candidate, False),
        ("First, c4, d4, and e4 are key squares. White then plays Qc8+.", candidate, True),
        ("First, c4 and then Qc4. White plays Qc8+.", candidate, False),
        ("First, c4 and d4 must be guarded to stop the queen. White plays Qc8+.", candidate, True),
        ("First, c4. White then plays Qc8+.", candidate, False),
        ("First, White plays Qc8+. Second, Black plays Qc4.", candidate, True),
        ("Black plays Qc4 after White plays Qc8+ and before White plays Rc1+.", candidate, True),
        ("Black plays Qc4 after White plays Qc8+ and after White plays Rc1+.", candidate, False),
        ("Black plays Qc4 before White plays Rc1+ and after White plays Qc8+.", candidate, True),
        ("After White plays Qc8+ and before White plays Rc1+, Black plays Qc4.", candidate, True),
        ("Before White plays Qc8+ and after White plays Rc1+, Black plays Qc4.", candidate, False),
        ("White first plays Qc8+. Black plays Qc4.", candidate, True),
        ("White first plays Qc8+ second.", candidate, False),
        ("Qc8+ is first, Qc4 is second.", candidate, True),
        ("Qc8+ is first, Rc1+ is third.", candidate, True),
        ("Rc1+ is third, Qc8+ is first.", candidate, True),
        ("e5 is first, Qc4 is second.", candidate, False),
        ("Qc4 is second, Qc8+ is first.", candidate, True),
        ("Rc1+ is the third move.", candidate, True),
        ("Rc1+ is the 2nd move.", candidate, False),
        (
            "Black plays Qc4 — Black’s best-known defense — before White plays Qc8+.",
            candidate,
            False,
        ),
        (
            "Black plays Qc4 — Black’s best-known defense — before White plays Rc1+.",
            candidate,
            True,
        ),
        ("Black plays Qc4 (as expected!) and then White plays Qc8+.", candidate, False),
        ("White plays Qc8+ (as expected!) and then Black plays Qc4.", candidate, True),
        ("Play Rc1+ (as expected!) and then Qc4.", candidate, False),
        ("Play Qc8+ (as expected!) and then Qc4.", candidate, True),
        ("Black plays Qc4 – the best-known defense – before White plays Qc8+.", candidate, False),
        ("Black plays Qc4 – the best-known defense – before White plays Rc1+.", candidate, True),
        ("White plays b1–c1.", candidate, True),
        ("White plays b1–c2.", candidate, False),
        ("Before White plays Rc1+ (a check), Black plays Qc4.", candidate, True),
        ("Before White plays Rc1+! (a check), Black plays Qc4.", candidate, True),
        ("Before White plays Qc8+ (as expected!), Black plays Qc4.", candidate, False),
        ("Before White plays Rc1+ (as expected!), Black plays Qc4.", candidate, True),
        ("Black plays Qb2 (a check).", reply["line"], True),
        ("White plays Rc1+ (giving check).", candidate, True),
        ("Black plays Qc4 (giving check).", candidate, False),
        ("Black plays Qb2 (giving check).", reply["line"], True),
        ("Black plays Qb2 $1 (a check).", reply["line"], True),
        ("White plays Rh1! (a check).", reply["line"], False),
        ("Before White plays Rc1+ $1 (a check), Black plays Qc4.", candidate, True),
        ("Before White plays Qc8+ (as expected?), Black plays Qc4.", candidate, False),
        ("Before White plays Rc1 (a check), Black plays Qc4.", candidate, True),
        ("Before White plays Rc1+, Black plays Qc4 (a check).", candidate, False),
        ("Before White plays Qc8+ (a check), Black plays Qc4.", candidate, False),
        ("White plays Qc8+. Then White, without hesitation, plays Qc4.", candidate, False),
        ("White plays Qc8+. Then Black, despite Rc2, plays Qc4.", candidate, False),
        ("White plays Qc8+. Then, without hesitation, e5.", candidate, False),
        ("White plays Qc8+. Then, without hesitation, Qc4.", candidate, True),
        (
            "White plays Qc8+. Then look at how White plays Rc1+ after Black's reply.",
            candidate,
            True,
        ),
        ("White plays Qc8+. Then, in this position, e5 is a weak square.", candidate, True),
        ("White plays Rc1+. Then Black plays Qc4.", candidate, False),
        ("White wins the exchange in this game.", candidate, True),
        ("Black wins a tempo in this game.", reply["line"], True),
        ("White still wins this hard-fought game after the check.", reply["line"], False),
        ("In the end, White has won this game comfortably.", reply["line"], False),
    ]
    continuations = [
        (f"White plays {first}. Black {action} Qc4.", candidate, first == "Qc8+")
        for action, first in product(
            (
                "continues with",
                "continued with",
                "can continue with",
                "answers with",
                "replies with",
                "immediately responds with",
            ),
            ("Qc8+", "Rc1+"),
        )
    ]
    for separator, timing in product((", ", " — ", ": "), ("next", "immediately", "at once")):
        for move, supported in (("White plays Rc1+", False), ("Black plays Qc4", True)):
            continuations.append(
                (f"White plays Qc8+. {move}{separator}{timing}.", candidate, supported)
            )
    continuations.append(("White plays Qc8+. White plays Rc1+, without a reply.", candidate, False))
    for first in (
        "White (without a reply) plays Rc1+",
        "White plays (without a reply) Rc1+",
        "White plays Rc1+, without a reply, and c5 becomes available",
        "(without a reply), White plays Rc1+",
    ):
        continuations.append((f"White plays Qc8+. {first}.", candidate, False))
    continuations.append(("Avoid playing Qc8+.", candidate, False))
    continuations.append(
        ("White plays Qc8+. White plays Rc1+ (without a reply).", candidate, False)
    )
    continuations.append(
        ("White plays Rc1+ to make space. Black continues with Qc4.", candidate, False)
    )
    for first, second in (("Qc8+", "Qc4"), ("Qc4", "Qc8+")):
        for predicate in (
            "comes before",
            "is played before",
            "precedes",
            "is followed by",
            "followed immediately by",
        ):
            continuations.append((f"{first} {predicate} {second}.", candidate, first == "Qc8+"))
        for predicate in ("comes after", "is played after", "follows", "is preceded by"):
            continuations.append((f"{first} {predicate} {second}.", candidate, first == "Qc4"))
    continuations.extend(
        (
            ("Qc4 does not come before Qc8+.", candidate, False),
            ("Qc8+ might precede Qc4.", candidate, False),
            ("Not before White plays Qc8+, Black plays Qc4.", candidate, False),
            ("Possibly after White plays Qc8+, Black plays Qc4.", candidate, False),
            ("Qc8+ comes before Rc1+.", candidate, True),
            ("Qc8+ is followed immediately by Rc1+.", candidate, False),
            ("e5 comes before Qc4.", candidate, False),
            ("Qc8+ precedes e5.", candidate, False),
        )
    )
    for relation, move in product(("before", "after"), ("Qc8+", "Rc1+")):
        aside = f"({relation} White plays {move})"
        supported = (relation == "after") == (move == "Qc8+")
        for aside_text in ("(as expected!)", "— as expected! —"):
            for words in (
                f"Black plays Qc4 {aside_text} {relation} White plays {move}.",
                f"Black plays Qc4 {relation} {aside_text} White plays {move}.",
                f"{relation.capitalize()} White plays {move} {aside_text}, Black plays Qc4.",
                f"{relation.capitalize()} {aside_text} White plays {move}, Black plays Qc4.",
            ):
                continuations.append((words, candidate, supported))
        for modifier in ("", "right "):
            timing = modifier + relation
            continuations.extend(
                (
                    (f"Black plays Qc4 {timing} White plays {move}.", candidate, supported),
                    (
                        f"{timing.capitalize()} White plays {move}, Black plays Qc4.",
                        candidate,
                        supported,
                    ),
                )
            )
        for reply_text in (
            f"{aside} Black replies with Qc4",
            f"Black {aside} replies with Qc4",
            f"Black replies with Qc4 {aside}",
            f"Black replies with Qc4 {relation} White plays {move}",
            f"Black replies with Qc4 {relation} {move}",
        ):
            continuations.append(
                (
                    f"White plays Qc8+. Then {reply_text}.",
                    candidate,
                    supported,
                )
            )
    continuations.extend(
        (
            f"White plays {first}. Black's king is on c3. {instruction} Qc4.",
            candidate,
            first == "Qc8+",
        )
        for first, instruction in product(
            ("Qc8+", "Rc1+"),
            (
                "Black continues with",
                "Then Black plays",
                "Next, Black plays",
                "Then, without hesitation, Black plays",
                "Then Black, without hesitation, plays",
                "Then Black plays, without hesitation,",
                "Then Black can, with the king on c3, play",
                "Then Black—without hesitation—plays",
                "Then, with the king on c3, Black plays",
                "Next (after some thought), Black plays",
                "After that, Black plays",
                "In reply Black plays",
            ),
        )
    )
    in_both_fields = [
        (words if summary else neutral, neutral if summary else words, line, supported)
        for (words, line, supported), summary in product(
            annotated + commented + stated_results + observations + continuations, (True, False)
        )
    ]
    cases = (
        *orders,
        *in_both_fields,
        ("The continuation is 1. e4 e5.", neutral, candidate, False),
        (neutral, "The continuation is 1. e4 e5.", candidate, False),
        ("The continuation is 1. Qc8+ Qc4 2. Rc1+.", neutral, candidate, True),
        (neutral, "The continuation is 1. Qc8+ Qc4 2. Rc1+.", candidate, True),
        ("White wins a tempo.", neutral, candidate, True),
        (neutral, "White wins a tempo.", candidate, True),
        ("White wins the game.", neutral, candidate, False),
        (neutral, "Black wins the game.", reply["line"], True),
        ("The first move is Rc1.", neutral, candidate, False),
        (neutral, "The first move is Qc8.", candidate, True),
        ("The line ends in checkmate.", neutral, reply["line"], True),
        (neutral, "The line ends in checkmate.", reply["line"], True),
        ("The line ends in checkmate.", neutral, candidate, False),
        (neutral, "The line ends in checkmate.", candidate, False),
        ("The line ends in check.", neutral, candidate, True),
        ("The line ends with Rc1#.", neutral, candidate, False),
        ("The line ends with Rc1+.", neutral, candidate, True),
        ("The line ends with Qb2#.", neutral, reply["line"], True),
        ("The line ends with White in check.", neutral, candidate, False),
        ("The line ends with Black in check.", neutral, candidate, True),
        ("The final position is stalemate.", neutral, reply["line"], False),
        ("The final position is checkmate.", neutral, reply["line"], True),
        (neutral, "The last move is Rc1#.", candidate, False),
        ("The last move is b1c1.", neutral, candidate, True),
        ("The last move is a8c8.", neutral, candidate, False),
        ("The variation finishes in a draw.", neutral, reply["line"], False),
        (neutral, "The variation finishes in a draw.", reply["line"], False),
        ("The variation finishes in a Black win.", neutral, reply["line"], True),
        (neutral, "White wins.", reply["line"], False),
        ("Play Rc1 to continue this variation.", neutral, candidate, True),
        (neutral, "Play Rc1 to continue this variation.", candidate, True),
        ("Play Rc2 to continue this variation.", neutral, candidate, False),
        (neutral, "Play Rc2 to continue this variation.", candidate, False),
        ("Follow b1c1 in this variation.", neutral, candidate, True),
        (neutral, "Follow b1c1 in this variation.", candidate, True),
        ("Follow b1c2 in this variation.", neutral, candidate, False),
        (neutral, "Follow b1c2 in this variation.", candidate, False),
        ("After that, follow the variation.", neutral, candidate, True),
        (neutral, "After that, follow the variation.", candidate, True),
        ("White has mate in nine.", neutral, candidate, True),
        ("White is checkmated after 9 moves.", neutral, candidate, False),
        ("Checkmate immediately.", neutral, candidate, False),
        (neutral, "Checkmate immediately.", candidate, False),
    )
    for summary, claim, line, supported in islice(cases, shard, None, _REPLAY_SHARDS):
        lesson.lesson_spec = {
            **lesson.lesson_spec,
            "explanation": {
                **explanation,
                "text": summary,
                "claims": [{**reply, "text": claim, "line": line}],
            },
        }
        db_session.commit()
        for shown in _four_game_lessons(client, game, lesson, token):
            result = shown["explanation"]
            assert result["text"] == summary
            assert result["claims"][0]["text"] == claim
            assert result["claims"][0]["line"] == (line if supported else []), (summary, claim)


@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
def test_joined_summary_keeps_each_claim_with_its_original_candidate(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, lesson, proof, token = saved_mate
    explanation = lesson.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    candidate = proof.payload["mate_source_multipv"][1]["pv"][:3]
    for preferred, played, extra, expected in (
        ("White has mate in 9.", "Black wins this game.", "", [candidate, reply["line"]]),
        ("Black has mate in 9.", "Black wins this game.", "", [[], reply["line"]]),
        ("White has mate in 9.", "White wins this game.", "", [candidate, []]),
        ("White has mate in 9.", "Black wins this game.", " The line ends in stalemate.", [[], []]),
    ):
        claims = [{**reply, "text": preferred, "line": candidate}, {**reply, "text": played}]
        summary = f"{preferred} {played}{extra}"
        lesson.lesson_spec = {
            **lesson.lesson_spec,
            "explanation": {**explanation, "text": summary, "claims": claims},
        }
        db_session.commit()
        for shown in _four_game_lessons(client, game, lesson, token):
            result = shown["explanation"]
            assert result["text"] == summary
            assert [claim["text"] for claim in result["claims"]] == [preferred, played]
            assert [claim["line"] for claim in result["claims"]] == expected


@pytest.mark.parametrize("saved_mate", ["widened"], indirect=True)
@pytest.mark.parametrize(
    "archive_source",
    [
        "original",
        "consistent replacement",
        "missing link",
        "conflicting link",
        "missing search",
        "wrong position",
        "wrong score",
        "wrong copied score",
        "absent copied score",
        "terminal contradiction",
        "wrong variation",
        "missing reply",
        "conflicting reply",
    ],
)
def test_restored_lesson_uses_consistent_portable_search_references(
    client: TestClient, db_session: Session, saved_mate: SavedMate, archive_source: str
) -> None:
    game, opportunity, proof, token = saved_mate
    headers = {"Authorization": f"Bearer {token}"}
    owner = game.owner_player_id
    board, proof_id = chess.Board(game.headers["FEN"]), proof.evidence_id
    lesson_id, source_id = opportunity.id, UUID(proof.payload["mate_source_analysis_id"])
    game_id = game.id
    moves = proof.payload["mate_source_multipv"][1]["pv"][:3]
    explanation = opportunity.lesson_spec["explanation"]
    reply = explanation["claims"][0]
    candidate = {**reply, "text": "White has mate in nine.", "line": moves}
    wrong_side = {**candidate, "text": "White is checkmated after 9 moves."}
    unscored = {**candidate, "text": "Follow this variation."}
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {**explanation, "claims": [candidate, wrong_side, unscored, reply]},
    }
    db_session.commit()
    exported = client.post("/v1/exports", headers=headers, json={"player_id": owner})
    assert exported.status_code == 200
    archive = exported.json()
    record = next(r["payload"] for r in archive["evidence"] if r["kind"] == "engine_analysis")
    assert record["mate_source_analysis_id"] == str(source_id)
    assert (
        client.request(
            "DELETE",
            f"/v1/players/{owner}/data",
            headers=headers,
            json={"dry_run": False, "confirmation": f"delete-{owner}"},
        ).status_code
        == 200
    )
    db_session.expire_all()
    assert db_session.get(PersistedLessonOpportunity, lesson_id) is None
    assert db_session.get(EngineAnalysis, source_id) is None
    diagnostic = next(r for r in archive["evidence"] if r["evidence_id"] == proof_id)
    row = next(r for r in archive["engine_analyses"] if r["id"] == str(source_id))
    if archive_source == "missing link":
        del record["mate_source_analysis_id"]
    elif archive_source == "conflicting link":
        diagnostic["payload"]["mate_source_analysis_id"] = record["fast_analysis_id"]
    elif archive_source == "missing search":
        archive["engine_analyses"].remove(row)
    elif archive_source == "wrong position":
        row["position_id"] = diagnostic["position_id"]
    elif archive_source == "terminal contradiction":
        # The complete Stockfish 18 PV continues the fixture's three-ply
        # excerpt. White delivers checkmate on the seventeenth ply.
        full_pv = [
            *moves,
            *"c3d4 c8c4 d4e5 c1d1 e5f5 c4e2 f5f4 d1f1 f4g3 f1f3 g3g4 e2g2 g4h5 f3h3".split(),
        ]
        end = board.copy()
        for move in full_pv:
            end.push_uci(move)
        assert end.is_checkmate() and end.turn == chess.BLACK
        row["raw_result"][1]["pv"] = full_pv
        row["raw_result"][1]["score_mate"] = -9
        diagnostic["payload"]["mate_source_multipv"][1]["score_mate"] = -9
    elif archive_source == "wrong score":
        row["raw_result"][1]["score_mate"] = -9
    elif archive_source == "wrong copied score":
        diagnostic["payload"]["mate_source_multipv"][1]["score_mate"] = -9
    elif archive_source == "absent copied score":
        del diagnostic["payload"]["mate_source_multipv"][1]["score_mate"]
    elif archive_source == "wrong variation":
        row["raw_result"][1]["pv"] = row["raw_result"][0]["pv"]
    elif archive_source == "missing reply":
        del record["reply_analysis_id"]
    elif archive_source == "conflicting reply":
        diagnostic["payload"]["reply_analysis_id"] = record["focused_analysis_id"]
    elif archive_source == "consistent replacement":
        replacement = str(uuid4())
        row["id"] = replacement
        record["mate_source_analysis_id"] = replacement
        diagnostic["payload"]["mate_source_analysis_id"] = replacement
    restored = client.post("/v1/imports", headers=headers, json=archive)
    assert restored.status_code == 200, restored.text
    db_session.expire_all()
    lesson = db_session.get(PersistedLessonOpportunity, lesson_id)
    assert lesson is not None
    restored_proof = db_session.get(Evidence, proof_id)
    assert restored_proof is not None
    sources = saved_lesson_citations(db_session, lesson, restored_proof, board)
    reply_known = archive_source not in ("missing reply", "conflicting reply")
    candidate_known = archive_source in (
        "original",
        "consistent replacement",
        "absent copied score",
        "missing reply",
        "conflicting reply",
    )
    if archive_source in ("original", "consistent replacement"):
        assert {s.analysis_field for s in sources.verified} == {
            "fast_analysis_id",
            "reply_analysis_id",
            "focused_analysis_id",
            "mate_source_analysis_id",
        }
        assert any(
            s.analysis_id == record["mate_source_analysis_id"] and s.rank == 1 and s.score_mate == 9
            for s in sources.verified
        )
    restored_game = db_session.get(Game, game_id)
    assert restored_game is not None
    reexport = client.post("/v1/exports", headers=headers, json={"player_id": owner}).json()
    assert reexport["review_schedules"] == archive["review_schedules"]
    for shown in _four_game_lessons(client, restored_game, lesson, token):
        assert shown["explanation"]["text"] == explanation["text"]
        assert [c["line"] for c in shown["explanation"]["claims"]] == [
            moves if candidate_known else [],
            [],
            moves if candidate_known else [],
            reply["line"] if reply_known else [],
        ]
        assert [c["text"] for c in shown["explanation"]["claims"]] == [
            candidate["text"],
            wrong_side["text"],
            unscored["text"],
            reply["text"],
        ]


def test_saved_animation_needs_a_verified_claim_or_objective(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    _, opportunity, proof, token = saved_mate
    explanation = opportunity.lesson_spec["explanation"]
    played = explanation["claims"][0]["line"]
    accepted = proof.payload["mate_source_multipv"][0]["pv"][:2]
    drawings = [
        {"command": "animate_line", "moves": moves, "description": "Engine line"}
        for moves in (played, accepted)
    ]
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "explanation": {**explanation, "visualizations": drawings},
        "hints": [
            {**hint, "visualizations": drawings} for hint in opportunity.lesson_spec["hints"]
        ],
    }
    db_session.commit()
    for expected in ([played, accepted], [accepted]):
        retry = client.post(
            f"/v1/puzzles/mistakes/{opportunity.id}/start",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert retry.status_code == 200
        lesson = retry.json()["moment"]["lesson"]
        for part in [lesson["explanation"], *lesson["hints"]]:
            assert [d["moves"] for d in part["visualizations"]] == expected
        proof.payload = {k: v for k, v in proof.payload.items() if k != "reply_analysis_id"}
        db_session.commit()


def test_legacy_mate_sentence_uses_its_original_reply(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, proof, token = saved_mate
    text = "After Rh1, you allow mate. The engine's mating line is: Qb2#."
    opportunity.lesson_spec = {**opportunity.lesson_spec, "explanation": {"text": text}}
    proof.payload = {k: v for k, v in proof.payload.items() if k != "before_fen"}
    db_session.commit()
    for expected in ([["b1h1", "b3b2"]], []):
        response = client.get(
            f"/v1/games/{game.id}/review", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        explanation = response.json()["key_moments"][0]["lesson"]["explanation"]
        assert explanation["text"] == text
        assert [claim["line"] for claim in explanation["claims"]] == expected
        proof.payload = {k: v for k, v in proof.payload.items() if k != "reply_analysis_id"}
        db_session.commit()


def test_saved_replay_accepts_only_the_grounded_better_move(
    client: TestClient, db_session: Session, saved_mate: SavedMate
) -> None:
    game, opportunity, _proof, token = saved_mate
    explanation = opportunity.lesson_spec["explanation"]
    claim = explanation["claims"][0]
    grounded = " A better move was Rxb3+."
    assert grounded in explanation["text"]
    line = claim["line"]
    board = chess.Board(game.headers["FEN"])
    forged_move = next(
        board.san(move)
        for move in board.legal_moves
        if move.uci() not in {"b1b3", line[0]} and not board.gives_check(move)
    )
    for text, playable in (
        (explanation["text"], True),
        (explanation["text"].replace(grounded, f" A better move was {forged_move}."), False),
    ):
        opportunity.lesson_spec = {
            **opportunity.lesson_spec,
            "explanation": {**explanation, "text": text, "claims": [{**claim, "text": text}]},
        }
        db_session.commit()
        for lesson in _four_game_lessons(client, game, opportunity, token):
            assert lesson["explanation"]["claims"][0]["line"] == (line if playable else []), text
