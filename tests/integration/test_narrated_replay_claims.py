"""Saved legacy narration and new frame choices keep their replay (#230).

Edited saved text loses the replay and keeps its words: the approved fallback.

The analysis path is real, but its engine searches are Stockfish 18's, recorded
in ``tests/fixtures/narrated_replay_searches.json``. Another engine version picks
other lines: with Stockfish 19 the mating line gets another label and the e4
sentences keep no replay (#338). To re-record, put Stockfish 18 first on
``PATH`` and set ``SPOT64_RECORD_NARRATED_SEARCHES=1`` for this module.
"""

from __future__ import annotations

import copy
import json
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import spot64.chess.analysis.jobs as jobs
from spot64.chess.analysis.models import (
    EngineAnalysis,
    PersistedLessonOpportunity,
    StoredSentenceProofs,
)
from spot64.chess.games.models import Game
from spot64.explanations.assembly import ExplanationOutcome, grounding_context_for
from spot64.explanations.move_text import DisplayedLine
from spot64.explanations.score_text import supports_stated_score
from spot64.explanations.settings import OPERATOR_LLM_CONFIG, LocalNarratorProvider
from spot64.explanations.validator import validate_generated_explanation
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.evidence.models import Evidence
from spot64.learning.plugins.registry import PluginRegistry
from spot64.providers.llm import GeneratedExplanation
from spot64.providers.llm.contracts import ExplanationRequest, FrameChoiceRequest
from spot64.providers.stockfish.adapter import StockfishAdapter

# 1. f3 e5 2. g4 Qh4#, the review's game, and its mirror 1. g4 e5 2. f3 Qh4#.
FOOLS_MATE = ["f2f3", "e7e5", "g2g4", "d8h4"]
MIRRORED = ["g2g4", "e7e5", "f2f3", "d8h4"]
_SEARCHES = Path(__file__).parents[1] / "fixtures/narrated_replay_searches.json"
_RECORD = "SPOT64_RECORD_NARRATED_SEARCHES"


def _search_key(
    fen: str, nodes: int | None, depth: int | None, time_ms: int | None, multipv: int
) -> str:
    return json.dumps([fen, nodes, depth, time_ms, multipv])


@pytest.fixture(autouse=True, scope="module")
def _recorded_searches() -> Iterator[dict[str, Any]]:
    # A new recording replaces the old one whole, so no other engine's search survives.
    recorded: dict[str, Any] = (
        {"identity": None, "searches": {}}
        if os.environ.get(_RECORD)
        else json.loads(_SEARCHES.read_text(encoding="utf-8"))
    )
    yield recorded
    if os.environ.get(_RECORD) and recorded["identity"] is not None:
        recorded["searches"] = dict(sorted(recorded["searches"].items()))
        _SEARCHES.write_text(json.dumps(recorded, indent=1) + "\n", encoding="utf-8")


@pytest.fixture(autouse=True)
def _stockfish_18(monkeypatch: pytest.MonkeyPatch, _recorded_searches: dict[str, Any]) -> None:
    """Replay the recorded searches, or record them from the engine on PATH."""
    searches: dict[str, Any] = _recorded_searches["searches"]
    if os.environ.get(_RECORD):
        search, identify = StockfishAdapter.analyze_position, StockfishAdapter.analysis_identity

        async def record(
            adapter: StockfishAdapter,
            fen: str,
            nodes: int | None = None,
            depth: int | None = None,
            time_ms: int | None = None,
            multipv: int = 1,
        ) -> EngineAnalysis:
            identity = await identify(adapter)
            # The cases name lines that Stockfish 18 chooses; another engine's
            # recording would break them.
            assert identity["engine_name"] == "Stockfish 18", identity["engine_name"]
            analysis = await search(adapter, fen, nodes, depth, time_ms, multipv)
            searches[_search_key(fen, nodes, depth, time_ms, multipv)] = analysis.raw_result
            _recorded_searches["identity"] = identity
            return analysis

        monkeypatch.setattr(StockfishAdapter, "analyze_position", record)
        return

    async def identity(_adapter: StockfishAdapter) -> dict[str, Any]:
        return dict(_recorded_searches["identity"])

    async def replay(
        _adapter: StockfishAdapter,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        raw_result = searches.get(_search_key(fen, nodes, depth, time_ms, multipv))
        assert raw_result is not None, f"No recorded search for {fen}; re-record (#338)"
        config = dict(
            _recorded_searches["identity"],
            nodes=nodes,
            depth=depth,
            time_ms=time_ms,
            multipv=multipv,
        )
        return EngineAnalysis.from_search(chess.Board(fen), config=config, raw_result=raw_result)

    monkeypatch.setattr(StockfishAdapter, "analyze_position", replay)
    monkeypatch.setattr(StockfishAdapter, "analysis_identity", identity)


@pytest.fixture
def legacy_narrated_job(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Have the real job persist the explanation and proofs a legacy lesson saved."""

    def install(template: str) -> None:
        async def legacy_explanation(
            diagnosis: Diagnosis,
            evidence: list[Evidence],
            fen: str,
            *,
            sentence_proofs: StoredSentenceProofs,
            **_: object,
        ) -> tuple[Explanation, ExplanationOutcome]:
            context = grounding_context_for(diagnosis, evidence, fen)
            evidence_id = diagnosis.evidence_refs[0]
            text = template
            if wanted := re.search(r"\{move:\?:(\w+)\}", template):
                assert context.slots is not None
                # Prefer the earliest occurrence; the same SAN can recur deeper in a line.
                slot = min(
                    (
                        slot
                        for slot in context.slots.slots_for(evidence_id).values()
                        if slot.name.startswith("move:") and slot.value == wanted[1]
                    ),
                    key=lambda slot: len(slot.citation),
                )
                text = text.replace(wanted[0], "{" + slot.name + "}")
            claim = ExplanationClaim(
                text=text, evidence_ref=evidence_id, certainty="observed", disclosure_level=1
            )
            explanation = validate_generated_explanation(
                GeneratedExplanation(claims=(claim,)), context, sentence_proofs=sentence_proofs
            )
            return explanation, ExplanationOutcome("accepted", "openai/replay-fixture")

        monkeypatch.setattr(jobs, "resolve_explanation", legacy_explanation)

    return install


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("moves", "template", "shown", "line"),
    [
        (FOOLS_MATE, "After {played}, {mate:L5:2}.", "After g4, Qh4# is checkmate.", None),
        (
            FOOLS_MATE,
            "You played {played}, and {mate:L5:2}.",
            "You played g4, and Qh4# is checkmate.",
            None,
        ),
        (
            FOOLS_MATE,
            "{played} opens the door and {mate:L5:2}.",
            "g4 opens the door and Qh4# is checkmate.",
            None,
        ),
        # Sentences that state no score keep the replay of the move they name.
        # The first six are the review table of comment 7536904100.
        (FOOLS_MATE, "{move:?:e4} is the better move.", "e4 is the better move.", "e4"),
        (
            FOOLS_MATE,
            "{move:?:e4} would have claimed the centre.",
            "e4 would have claimed the centre.",
            "e4",
        ),
        (FOOLS_MATE, "{move:?:e4} was a calmer move.", "e4 was a calmer move.", "e4"),
        (
            FOOLS_MATE,
            "Instead, {move:?:e4} claims the centre.",
            "Instead, e4 claims the centre.",
            "e4",
        ),
        (FOOLS_MATE, "You could play {move:?:e4}.", "You could play e4.", "e4"),
        (FOOLS_MATE, "{move:?:e4} claims the centre.", "e4 claims the centre.", "e4"),
        (MIRRORED, "{move:?:Nf3} develops calmly.", "Nf3 develops calmly.", "Nf3"),
    ],
)
async def test_saved_legacy_narrated_claim_keeps_its_replay(
    client: TestClient,
    db_session: Session,
    legacy_narrated_job: Callable[[str], None],
    moves: list[str],
    template: str,
    shown: str,
    line: str | None,
) -> None:
    legacy_narrated_job(template)
    game, token = await _analyse(client, db_session, moves)
    lessons = _lesson_response(client, game, token)["lessons"]
    assert len(lessons) == 1
    claim = lessons[0]["explanation"]["claims"][0]
    assert claim["text"] == shown
    if line is None:
        assert claim["line"] == [moves[2], moves[3]]
        return
    # The replay ends with the move the sentence names, from the lesson position.
    board = chess.Board(lessons[0]["source"]["fen"])
    assert claim["line"]
    for uci in claim["line"][:-1]:
        board.push_uci(uci)
    assert board.san(chess.Move.from_uci(claim["line"][-1])) == line


@pytest.mark.asyncio
async def test_edited_saved_text_falls_back_to_text_only(
    client: TestClient,
    db_session: Session,
    legacy_narrated_job: Callable[[str], None],
) -> None:
    legacy_narrated_job("{move:?:e4} is the better move.")
    game, token = await _analyse(client, db_session, FOOLS_MATE)
    opportunity = db_session.exec(
        select(PersistedLessonOpportunity).where(PersistedLessonOpportunity.game_id == game.id)
    ).one()
    assert opportunity.explanation_digest is not None
    # Text that no validator accepted gets the strict word check again.
    edited = "e4 would have claimed the centre."
    spec = copy.deepcopy(opportunity.lesson_spec)
    spec["explanation"]["text"] = edited
    spec["explanation"]["claims"][0]["text"] = edited
    opportunity.lesson_spec = spec
    db_session.add(opportunity)
    db_session.commit()

    lessons = _lesson_response(client, game, token)["lessons"]
    assert len(lessons) == 1
    claim = lessons[0]["explanation"]["claims"][0]
    assert claim["text"] == edited
    assert claim["line"] == []


@pytest.mark.asyncio
async def test_local_frame_job_saves_and_replays_each_chosen_sentence(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(OPERATOR_LLM_CONFIG, raising=False)
    opener = "Take a closer look."
    played = "You played g4."
    lead = "After g4, your opponent can force mate in 1."

    class Chooser:
        model_identity = "ollama/frame-fixture"

        async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
            # Lessons choose checked sentences; a local model never writes one.
            raise AssertionError("The lesson job asked the model to write text")

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            offered = {
                text: int(id_)
                for row in request.messages[-1].content.splitlines()
                if (id_ := row.partition(". ")[0]).isdigit()
                if (text := row.partition(". ")[2])
            }
            return {"frames": [offered[played], offered[lead]], "opener": offered[opener]}

    async def provider(*_: object) -> LocalNarratorProvider:
        return LocalNarratorProvider(Chooser())

    monkeypatch.setattr(jobs, "read_local_explanation_provider", provider)
    game, token = await _analyse(client, db_session, FOOLS_MATE)
    row = db_session.exec(
        select(PersistedLessonOpportunity).where(PersistedLessonOpportunity.game_id == game.id)
    ).one()
    assert row.explanation_sentence_proofs == [
        [[len(opener), "advice"]],
        [[len(played), 1]],
        [[len(lead), 2]],
    ]
    body = _lesson_response(client, game, token)
    [lesson] = body["lessons"]
    lesson_id = lesson["lesson_id"]
    assert lesson["explanation"]["text"] == f"{opener} {played} {lead}"
    assert body["explanation_outcomes"][lesson_id] == {
        "kind": "accepted",
        "model": "ollama/frame-fixture",
        "reason": None,
    }
    sentences = body["explanation_sentences"][lesson_id]
    assert [(sentence["text"], sentence["kind"], sentence["moves"]) for sentence in sentences] == [
        (opener, "advice", []),
        (played, "line", ["g2g4"]),
        (lead, "line", ["g2g4", "d8h4"]),
    ]
    board = chess.Board(sentences[-1]["origin_fen"])
    for move in sentences[-1]["moves"]:
        board.push_uci(move)
    assert board.is_checkmate()


async def _analyse(client: TestClient, db_session: Session, moves: list[str]) -> tuple[Game, str]:
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    token = client.post("/v1/players", json={"id": "narrated"}).json()["access_token"]
    game = Game(pgn="", headers={}, moves=moves, owner_color="white", owner_player_id="narrated")
    db_session.add(game)
    db_session.commit()
    await jobs.run_analysis_for_game(game, db_session, registry)
    return game, token


def _lesson_response(client: TestClient, game: Game, token: str) -> dict[str, Any]:
    response = client.get(
        f"/v1/games/{game.id}/learning-opportunities",
        params={"player_id": "narrated"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("text", "supported"),
    [
        # The review's direct calls on the line e4 e5 Nf3. The validator
        # rejects the plain word "knight", so no narrator writes the second.
        ("e4 claims the centre.", True),
        ("Nf3 develops the knight.", True),
        # Words that change who plays the move or when keep their protection.
        ("Nf3 develops the knight later.", False),
        ("Nf3 develops the knight on move 2.", False),
        ("Nf3 develops the knight for Black.", False),
        ("Nf3 develops the knight without a reply.", False),
        ("Nf3 develops the knight instead.", False),
        ("e5 claims the centre first.", False),
        ("Nf3 is checkmate.", False),
        ("e4 opens the door and Nf3 is checkmate.", False),
    ],
)
def test_sentence_without_a_score_is_not_a_score_claim(text: str, supported: bool) -> None:
    board = chess.Board()
    displayed = DisplayedLine.replay(board, ("e2e4", "e7e5", "g1f3"))
    assert (
        supports_stated_score(text, 30, None, learner_white=True, displayed=displayed) == supported
    )
