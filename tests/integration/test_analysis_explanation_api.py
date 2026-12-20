"""POST /v1/analysis/position/explanation on recorded Stockfish 18 lines."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import chess
import httpx
import pytest
import uvicorn
from chess_lesson_spec import ExplanationClaim
from fastapi.testclient import TestClient
from sqlmodel import Session

import spot64.api.analysis_explanation as endpoint_module
import spot64.explanations.settings as settings_module
from spot64.api.app import app
from spot64.api.models import Player, PlayerCredential, issue_player_token
from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.board_lines import (
    BoardLinesFacts,
    board_lines_grounding,
    template_board_explanation,
)
from spot64.explanations.settings import OPERATOR_LLM_CONFIG, OwnerExplanationSettings
from spot64.explanations.validator import (
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.providers.llm import ExplanationRequest, LLMProviderError
from spot64.providers.llm import local_ollama as local_ollama_module
from spot64.providers.llm.contracts import GeneratedExplanation
from spot64.providers.llm.narrator_model import DEFAULT_NARRATOR_MODEL
from spot64.providers.stockfish.pool import HINT_MULTIPV, HINT_NODES

ENDPOINT = "/v1/analysis/position/explanation"
PLAYER = "explain-owner"
RECORDING = json.loads(
    (Path(__file__).parents[1] / "fixtures/analysis_board_lines.json").read_text(encoding="utf-8")
)
POSITIONS: dict[str, dict[str, Any]] = RECORDING["positions"]


LINE_RECORDING = json.loads(
    (Path(__file__).parents[1] / "fixtures/analysis_board_line_evaluations.json").read_text(
        encoding="utf-8"
    )
)


def recorded_line_searches(
    boards: list[chess.Board], *, deadline: float
) -> list[EngineAnalysis | None]:
    """The recorded per-move searches along the recorded lines; no engine runs."""
    by_position = {
        (chess.Board(POSITIONS[name]["fen"]).fen(), tuple(item["moves"])): item["raw_result"]
        for name, items in LINE_RECORDING["positions"].items()
        for item in items
    }
    return [
        EngineAnalysis.from_search(
            board,
            config=LINE_RECORDING["config"],
            raw_result=by_position[
                (board.root().fen(), tuple(move.uci() for move in board.move_stack))
            ],
        )
        for board in boards
    ]


@pytest.fixture(autouse=True)
def _no_operator_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(OPERATOR_LLM_CONFIG, raising=False)


@pytest.fixture(autouse=True)
def _recorded_line_searches(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # After ``client``: the app's lifespan creates the pool manager.
    monkeypatch.setattr(
        app.state.engine_pool_manager,
        "analyze_hint_positions",
        AsyncMock(side_effect=recorded_line_searches),
    )


def register(session: Session, player_id: str = PLAYER) -> dict[str, str]:
    token, hashed = issue_player_token()
    session.add(Player(id=player_id))
    session.add(PlayerCredential(player_id=player_id, token_hash=hashed))
    session.commit()
    return {"Authorization": f"Bearer {token}"}


def recorded(name: str) -> AsyncMock:
    entry = POSITIONS[name]
    analysis = EngineAnalysis.from_search(
        chess.Board(entry["fen"]), config=entry["config"], raw_result=entry["raw_result"]
    )
    return AsyncMock(side_effect=lambda *args, **kwargs: analysis.model_copy(deep=True))


def body(name: str, **extra: Any) -> dict[str, Any]:
    return {"player_id": PLAYER, "fen": POSITIONS[name]["fen"], **extra}


class _Provider:
    model_identity = "ollama/test"

    def __init__(self, claims: tuple[ExplanationClaim, ...] | None) -> None:
        self.claims = claims
        self.requests: list[ExplanationRequest] = []

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        self.requests.append(request)
        if self.claims is None:
            raise LLMProviderError("provider unavailable")
        return GeneratedExplanation(claims=self.claims)


def _grant(provider: _Provider | None) -> Callable[..., Awaitable[_Provider | None]]:
    async def read(session: Session, player_id: str, owner_generation: int | None) -> Any:
        assert player_id == PLAYER
        return provider

    return read


@pytest.mark.parametrize("name", sorted(POSITIONS))
def test_template_explains_three_grounded_lines_for_any_position(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    headers = register(db_session)
    analyze = recorded(name)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    response = client.post(ENDPOINT, headers=headers, json=body(name))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["source"] == "template"
    assert data["fallback_reason"] is None
    assert data["outcome"] == {"kind": "not_attempted", "model": None, "reason": None}
    assert [line["line_id"] for line in data["lines"]] == ["line-1", "line-2", "line-3"]
    recorded_pvs = [entry["pv"] for entry in POSITIONS[name]["raw_result"][:3]]
    assert [[move["uci"] for move in line["moves"]] for line in data["lines"]] == recorded_pvs
    facts = BoardLinesFacts.model_validate(data["facts"])
    assert [list(line.uci) for line in facts.lines] == recorded_pvs
    claims = tuple(
        ExplanationClaim(
            text=claim["text"],
            evidence_ref=claim["evidence_ref"],
            line=tuple(claim["moves"]),
            disclosure_level=1,
        )
        for claim in data["claims"]
    )
    # V1 display facts round-trip. A detached sheet has no trusted search identity.
    with pytest.raises(GroundedExplanationValidationError, match="position and search"):
        validate_generated_explanation(
            GeneratedExplanation(claims=claims), board_lines_grounding(facts)
        )
    ordinary = template_board_explanation(facts)
    assert ordinary.text and not ordinary.claims
    assert {claim["line_id"] for claim in data["claims"]} == {"line-1", "line-2", "line-3"}
    for claim in data["claims"]:
        line = next(line for line in data["lines"] if line["line_id"] == claim["line_id"])
        uci = [move["uci"] for move in line["moves"]]
        assert claim["moves"] and uci[: len(claim["moves"])] == claim["moves"]
        (sentence,) = claim["sentences"]
        assert sentence["text"] == claim["text"]
        assert sentence["kind"] == "line"
        assert sentence["origin_fen"] == data["fen"]
        assert sentence["moves"] == claim["moves"]
    assert len(data["claims"]) == len(data["lines"])
    assert (
        " ".join(sentence["text"] for c in data["claims"] for sentence in c["sentences"])
        == data["text"]
    )
    assert all("at depth" not in claim["text"] for claim in data["claims"])
    analyze.assert_awaited_once_with(chess.Board(POSITIONS[name]["fen"]), nodes=None, depth=None)


def test_explained_lines_are_the_lines_the_board_shows(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("open_centre"))
    shown = client.post("/v1/analysis/position", headers=headers, json=body("open_centre"))
    explained = client.post(ENDPOINT, headers=headers, json=body("open_centre"))
    assert shown.status_code == explained.status_code == 200
    assert [
        {key: line[key] for key in ("score_cp", "mate", "moves", "depth")}
        for line in explained.json()["lines"]
    ] == shown.json()["lines"]


def test_black_to_move_scores_are_white_view_and_facts_are_side_to_move_view(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("italian_black"))
    data = client.post(ENDPOINT, headers=headers, json=body("italian_black")).json()
    assert data["lines"][0]["score_cp"] == -53
    assert data["facts"]["lines"][0]["evaluation"]["centipawns"] == 53
    first_move = data["lines"][0]["moves"][0]["san"]
    assert f"8...{first_move}" in data["claims"][0]["text"]


@pytest.mark.parametrize(
    ("entries", "selected"),
    [
        ([(2, "own"), (1, "own"), (3, "own")], {1, 2, 3}),
        ([(2, "own"), (9, "own")], {2}),
        ([(1, "own"), (1, "own"), (2, "own")], {2}),
        ([(1, "foreign"), (2, "own"), (3, "pronoun")], {2}),
        ([(1, "mixed"), (2, "pronoun")], set()),
    ],
)
def test_each_displayed_candidate_has_one_verified_claim(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    entries: list[tuple[int, str]],
    selected: set[int],
) -> None:
    headers = register(db_session)
    analyze = recorded("start")
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    baseline = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    analyze.reset_mock()
    prefix = "Look at the position after the move. "
    claims = []
    for rank, kind in entries:
        ref = f"line-{rank}"
        texts = {
            "own": prefix + "{fact:" + ref + "}",
            "foreign": "{fact:line-2}",
            "mixed": "{eval:line-1}. {fact:line-2}",
            "pronoun": "Its first move is {first:line-2}.",
        }
        claims.append(ExplanationClaim(text=texts[kind], evidence_ref=ref, disclosure_level=1))
    provider = _Provider(tuple(claims))
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant(provider))
    response = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == (
        "narrator" if len(selected) == 3 else "mixed" if selected else "template"
    )
    assert [claim["line_id"] for claim in data["claims"]] == [
        line["line_id"] for line in data["lines"]
    ]
    for index, (claim, original) in enumerate(
        zip(data["claims"], baseline["claims"], strict=True), start=1
    ):
        if index not in selected:
            assert claim == original
            continue
        assert claim["text"] == prefix + original["text"]
        assert claim["moves"] == original["moves"]
        advice, fact = claim["sentences"]
        assert advice == {
            "text": prefix.rstrip(),
            "kind": "advice",
            "detail": None,
            "origin_fen": None,
            "moves": [],
            "squares": [],
            "premises": [],
        }
        assert [fact] == original["sentences"]
        assert " ".join(s["text"] for s in claim["sentences"]) == claim["text"]
    [request] = provider.requests
    assert "comparison" not in request.messages[1].content
    analyze.assert_awaited_once()


@pytest.mark.parametrize("name", ["start", "italian_black"])
def test_narrated_pawn_score_matches_its_white_view_row(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded(name))
    choices = tuple(
        ExplanationClaim(
            text=f"{{fact:line-{i}}} The engine scores this candidate at {{eval:line-{i}}}.",
            evidence_ref=f"line-{i}",
            disclosure_level=1,
        )
        for i in range(1, 4)
    )
    monkeypatch.setattr(
        endpoint_module, "read_local_explanation_provider", _grant(_Provider(choices))
    )
    data = client.post(ENDPOINT, headers=headers, json=body(name)).json()
    assert data["source"] == "narrator"
    for line, claim in zip(data["lines"], data["claims"], strict=True):
        assert claim["line_id"] == line["line_id"]
        value = f"{line['score_cp'] / 100:+.2f} pawns for White"
        assert claim["text"].endswith(value + ".")
        fact, score = claim["sentences"]
        assert f"{fact['text']} {score['text']}" == claim["text"]
        assert score["detail"] == value
        assert score["origin_fen"] == data["fen"]
        assert score["moves"] == [line["moves"][0]["uci"]]


@pytest.mark.parametrize("multipv", [1, 2])
@pytest.mark.parametrize("lead_in", [False, True])
def test_narrated_mate_replays_to_the_terminal_position(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    multipv: int,
    lead_in: bool,
) -> None:
    fen = "8/k1p5/8/2K5/8/8/8/1Q6 w - - 0 1"
    pv = ["c5c6", "a7a6", "b1a1"]
    engine = app.state.engine_pool_manager
    analysis = EngineAnalysis.from_search(
        chess.Board(fen),
        raw_result=[
            {"pv": pv, "score_mate": 2},
            {"pv": ["b1b2", "c7c6", "c5c6", "a7a6", "b2b6"], "score_mate": 3},
        ],
    )
    monkeypatch.setattr(engine, "analyze_hint", AsyncMock(return_value=analysis))
    monkeypatch.setattr(
        engine,
        "analyze_hint_positions",
        AsyncMock(side_effect=lambda boards, **_: [None] * len(boards)),
    )
    frame = (
        "In {line:line-1}, consider {move:line-1:3}. {mate:line-1:3}."
        if lead_in
        else "In {line:line-1}, {mate:line-1:3}."
    )
    claim = ExplanationClaim(text=frame, evidence_ref="line-1", disclosure_level=1)
    provider = _Provider((claim,))
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant(provider))
    response = client.post(
        ENDPOINT,
        headers=register(db_session),
        json={"player_id": PLAYER, "fen": fen, "multipv": multipv},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["claims"]) == len(data["lines"]) == multipv
    assert data["source"] == ("narrator" if multipv == 1 else "mixed")
    lead = data["claims"][0]
    assert lead["evidence_ref"] == lead["line_id"] == "line-1"
    assert lead["moves"] == pv
    sentences = lead["sentences"]
    if lead_in:
        prompt, mate = sentences
        assert prompt["text"] == "In the continuation after 1.Kc6, consider Qa1#."
        assert prompt["kind"] == "line" and prompt["moves"] == pv
        assert mate["text"] == "Qa1# is checkmate."
    else:
        (mate,) = sentences
        assert mate["text"] == "In the continuation after 1.Kc6, Qa1# is checkmate."
    assert " ".join(s["text"] for s in sentences) == lead["text"]
    assert mate["kind"] == "line" and mate["origin_fen"] == fen and mate["moves"] == pv
    board = chess.Board(fen)
    for uci in mate["moves"]:
        board.push_uci(uci)
    assert board.is_checkmate()
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        (
            (
                ExplanationClaim(
                    text="Line 1 is worth +2.00.",
                    evidence_ref="line-1",
                    line=("e2e4",),
                    disclosure_level=1,
                ),
            ),
            "unsupported_claim",
        ),
        (
            # No chess word, but material is level on the starting position.
            (
                ExplanationClaim(
                    text="You are up a piece.",
                    evidence_ref="line-1",
                    disclosure_level=1,
                ),
            ),
            "unsupported_claim",
        ),
        (
            (
                ExplanationClaim(
                    text="The second line drops a knight.",
                    evidence_ref="line-2",
                    line=("g1f3",),
                    disclosure_level=1,
                ),
            ),
            "unsupported_claim",
        ),
        (
            (
                ExplanationClaim(
                    text="The lines are close.",
                    evidence_ref="comparison",
                    disclosure_level=1,
                ),
            ),
            "unsupported_claim",
        ),
        (None, "provider_error"),
    ],
)
def test_rejected_provider_output_falls_back_to_the_template(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    claims: tuple[ExplanationClaim, ...] | None,
    reason: str,
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    template = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    monkeypatch.setattr(
        endpoint_module, "read_local_explanation_provider", _grant(_Provider(claims))
    )
    data = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    assert data["source"] == "template"
    assert data["fallback_reason"] == reason
    assert data["outcome"] == {
        "kind": "provider_error" if claims is None else "rejected",
        "model": "ollama/test",
        "reason": None if claims is None else reason,
    }
    assert data["claims"] == template["claims"]


def test_the_owner_grant_selects_the_local_provider(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    db_session.add(OwnerExplanationSettings(player_id=PLAYER, model="granted-model"))
    db_session.commit()
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    models: list[str] = []

    def local_provider(model: str, still_authorized: Any) -> _Provider:
        models.append(model)
        return _Provider(None)

    monkeypatch.setattr(settings_module, "LocalOllamaExplanationProvider", local_provider)
    data = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    assert models == ["granted-model"]
    assert data["source"] == "template"
    assert data["fallback_reason"] == "provider_error"


class _OllamaDouble:
    """The local Ollama daemon behind the app's real local provider."""

    def __init__(self, installed: list[str], *, running: bool = True) -> None:
        self.installed = installed
        self.running = running
        self.paths: list[str] = []
        self.chats: list[dict[str, Any]] = []

    def __call__(self, **_kwargs: object) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        self.paths.append(request.url.path)
        if not self.running:
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in self.installed]})
        assert request.url.path == "/api/chat"
        chat = json.loads(request.content)
        self.chats.append(chat)
        limit = chat["format"]["properties"]["claims"]["maxItems"]
        claims = [
            {
                "text": f"{{fact:line-{rank}}}",
                "evidence_ref": f"line-{rank}",
                "line": [],
                "certainty": "observed",
                "disclosure_level": 1,
            }
            for rank in range(1, limit + 1)
        ]
        content = json.dumps({"claims": claims})
        return httpx.Response(200, json={"prompt_eval_count": 900, "message": {"content": content}})


@pytest.mark.parametrize("multipv", [1, 2, 3])
def test_the_default_narrator_request_through_the_real_app(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, multipv: int
) -> None:
    """Settings grant, then one explanation: model tag, think false, num_ctx 4096."""
    monkeypatch.delenv(local_ollama_module.CONTEXT_TOKENS_ENV, raising=False)
    daemon = _OllamaDouble(["other-model:latest", DEFAULT_NARRATOR_MODEL])
    monkeypatch.setattr(local_ollama_module.httpx, "AsyncHTTPTransport", daemon)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    headers = register(db_session)
    settings = f"/v1/players/{PLAYER}/explanation-settings"
    probe = client.post(f"{settings}/probe", headers=headers).json()
    assert probe["recommended_model"] == DEFAULT_NARRATOR_MODEL
    assert DEFAULT_NARRATOR_MODEL in probe["models"]
    grant = {"model": probe["recommended_model"], "consent": True}
    assert client.put(settings, headers=headers, json=grant).json()["model"] == (
        DEFAULT_NARRATOR_MODEL
    )
    daemon.paths.clear()

    data = client.post(ENDPOINT, headers=headers, json=body("start", multipv=multipv)).json()
    assert data["source"] == "narrator", data
    assert data["outcome"] == {
        "kind": "accepted",
        "model": f"ollama/{DEFAULT_NARRATOR_MODEL}",
        "reason": None,
    }
    assert daemon.paths == ["/api/tags", "/api/chat"]
    [chat] = daemon.chats
    assert chat["format"]["properties"]["claims"]["maxItems"] == len(data["lines"]) == multipv
    assert chat["model"] == DEFAULT_NARRATOR_MODEL
    assert chat["think"] is False
    assert chat["options"] == {"num_ctx": 4096}
    assert chat["stream"] is False


@pytest.mark.parametrize("player", ["no-grant", "model-not-installed", "ollama-stopped"])
def test_without_a_local_model_the_template_explains(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, player: str
) -> None:
    """Players without the model or Ollama keep the template; no evidence leaves."""
    daemon = _OllamaDouble(
        ["other-model:latest"] if player == "model-not-installed" else [],
        running=player != "ollama-stopped",
    )
    monkeypatch.setattr(local_ollama_module.httpx, "AsyncHTTPTransport", daemon)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    headers = register(db_session)
    template = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    assert daemon.paths == []
    if player != "no-grant":
        db_session.add(OwnerExplanationSettings(player_id=PLAYER, model=DEFAULT_NARRATOR_MODEL))
        db_session.commit()
    data = client.post(ENDPOINT, headers=headers, json=body("start")).json()
    assert data["source"] == "template"
    assert data["claims"] == template["claims"]
    assert data["fallback_reason"] == (None if player == "no-grant" else "provider_error")
    assert daemon.chats == []
    assert daemon.paths == ([] if player == "no-grant" else ["/api/tags"])


def test_a_saved_grant_for_another_model_is_kept(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default model does not replace a model the player chose."""
    daemon = _OllamaDouble(["other-model:latest", DEFAULT_NARRATOR_MODEL])
    monkeypatch.setattr(local_ollama_module.httpx, "AsyncHTTPTransport", daemon)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    headers = register(db_session)
    db_session.add(OwnerExplanationSettings(player_id=PLAYER, model="other-model:latest"))
    db_session.commit()
    settings = f"/v1/players/{PLAYER}/explanation-settings"
    assert client.get(settings, headers=headers).json()["model"] == "other-model:latest"
    client.post(ENDPOINT, headers=headers, json=body("start"))
    assert [chat["model"] for chat in daemon.chats] == ["other-model:latest"]
    assert client.get(settings, headers=headers).json()["model"] == "other-model:latest"


@pytest.mark.parametrize("multipv", [1, 2, 4])
def test_multipv_selects_how_many_ranked_lines_are_explained(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, multipv: int
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("king_pawn"))
    data = client.post(ENDPOINT, headers=headers, json=body("king_pawn", multipv=multipv)).json()
    assert len(data["lines"]) == multipv
    assert len(data["lines"][0]["moves"]) == len(POSITIONS["king_pawn"]["raw_result"][0]["pv"])


def test_narrower_node_and_depth_budgets_reach_the_hint_search(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    analyze = recorded("start")
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    response = client.post(ENDPOINT, headers=headers, json=body("start", nodes=50_000, depth=12))
    assert response.status_code == 200, response.text
    analyze.assert_awaited_once_with(chess.Board(), nodes=50_000, depth=12)


@pytest.mark.parametrize(
    "extra",
    [
        {"multipv": HINT_MULTIPV + 1},
        {"multipv": 0},
        {"nodes": HINT_NODES + 1},
        {"nodes": 0},
        {"depth": 0},
        {"depth": 246},
    ],
)
def test_budgets_beyond_the_analysis_limits_are_rejected_before_search(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, extra: dict[str, int]
) -> None:
    headers = register(db_session)
    analyze = recorded("start")
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    response = client.post(ENDPOINT, headers=headers, json=body("start", **extra))
    assert response.status_code == 422, response.text
    analyze.assert_not_awaited()


def test_authentication_position_and_game_over_precede_engine_access(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(db_session)
    other = register(db_session, "explain-other")
    analyze = recorded("start")
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    assert client.post(ENDPOINT, json=body("start")).status_code == 401
    assert client.post(ENDPOINT, headers=other, json=body("start")).status_code == 404
    invalid = client.post(ENDPOINT, headers=owner, json={"player_id": PLAYER, "fen": "not a FEN"})
    assert invalid.status_code == 422
    mated = client.post(
        ENDPOINT, headers=owner, json={"player_id": PLAYER, "fen": "7k/6Q1/6K1/8/8/8/8/8 b - - 0 1"}
    )
    assert mated.status_code == 409
    analyze.assert_not_awaited()


def test_busy_unavailable_and_unusable_engine_output_are_retryable_503(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    manager = app.state.engine_pool_manager
    monkeypatch.setattr(manager, "_hint_in_progress", True)
    busy = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert busy.status_code == 503 and "busy" in busy.json()["detail"]
    monkeypatch.setattr(manager, "_hint_in_progress", False)
    unusable = AsyncMock(return_value=EngineAnalysis(raw_result=[{"pv": ["e2e5"], "score_cp": 3}]))
    monkeypatch.setattr(manager, "analyze_hint", unusable)
    invalidate = MagicMock()
    monkeypatch.setattr(manager, "invalidate_hint", invalidate)
    failed = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert failed.status_code == 503 and "try again" in failed.json()["detail"]
    invalidate.assert_called_once_with(chess.Board(), nodes=None, depth=None)
    monkeypatch.setattr(manager.interactive_pool, "concurrency", 1)
    single = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert single.status_code == 503 and "at least two" in single.json()["detail"]
    monkeypatch.setattr(app.state, "engine_pool_manager", None)
    absent = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert absent.status_code == 503 and "interactive engine pool" in absent.json()["detail"]


def test_playwright_fixture_is_the_current_template_response(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    response = client.post(ENDPOINT, headers=headers, json=body("start"))
    stored = (
        Path(__file__).parents[2]
        / "apps/spot64-web/tests/e2e/fixtures/analysis-explanation-start.json"
    )
    expected = json.loads(stored.read_text(encoding="utf-8"))
    assert response.json() == expected, (
        "regenerate: uv run python tests/fixtures/write_analysis_explanation_e2e.py"
    )


def test_every_ply_up_to_the_cut_is_scored_within_the_deadline(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    manager = app.state.engine_pool_manager
    monkeypatch.setattr(manager, "analyze_hint", recorded("castling_choice"))
    response = client.post(ENDPOINT, headers=headers, json=body("castling_choice"))
    assert response.status_code == 200, response.text
    facts = BoardLinesFacts.model_validate(response.json()["facts"])
    for line in facts.lines:
        assert all(
            (move.evaluation_after.status == "unknown") == (move.ply > 8) for move in line.moves
        )
        assert line.evaluation_change is not None
    (boards,), options = manager.analyze_hint_positions.await_args
    loop_deadline = options["deadline"]
    assert boards and isinstance(loop_deadline, float)


def test_an_expired_deadline_leaves_later_plies_unknown(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real pool method: with no time left it searches nothing and the request succeeds."""
    headers = register(db_session)
    manager = app.state.engine_pool_manager
    monkeypatch.setattr(manager, "analyze_hint", recorded("start"))
    monkeypatch.delattr(manager, "analyze_hint_positions")
    monkeypatch.setattr(endpoint_module, "HINT_DEADLINE_S", 0.0)
    response = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert response.status_code == 200, response.text
    facts = BoardLinesFacts.model_validate(response.json()["facts"])
    for line in facts.lines:
        assert line.moves[0].evaluation_after.status != "unknown"
        assert all(move.evaluation_after.status == "unknown" for move in line.moves[1:])


class _FirstCallBlocks:
    """The first model call runs until it is cancelled; later calls fail at once."""

    model_identity = "ollama/test"

    def __init__(self) -> None:
        self.calls = 0
        self.started = threading.Event()
        self.cancelled = threading.Event()

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        self.calls += 1
        if self.calls > 1:
            raise LLMProviderError("second call")
        self.started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        raise LLMProviderError("never cancelled")


def _grant_player(provider: _FirstCallBlocks) -> Callable[..., Awaitable[Any]]:
    async def grant(session: Session, player_id: str, owner_generation: int | None) -> Any:
        return provider if player_id == PLAYER else None

    return grant


def test_a_second_explanation_for_the_same_player_cancels_the_first(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    other_headers = register(db_session, "explain-other")
    analyze = recorded("start")
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    provider = _FirstCallBlocks()
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant_player(provider))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, ENDPOINT, headers=headers, json=body("start"))
        assert provider.started.wait(10)
        # Calls are per player: another player runs while the first call runs.
        other = client.post(
            ENDPOINT, headers=other_headers, json={**body("start"), "player_id": "explain-other"}
        )
        assert not provider.cancelled.is_set()
        second = client.post(ENDPOINT, headers=headers, json=body("start"))
        replaced = first.result(10)
    assert provider.cancelled.is_set()
    assert replaced.status_code == 409
    assert replaced.json()["detail"] == endpoint_module.SUPERSEDED_DETAIL
    assert second.status_code == 200, second.text
    assert second.json()["fallback_reason"] == "provider_error"
    assert other.status_code == 200, other.text
    assert provider.calls == 2
    assert analyze.await_count == 3
    assert not app.state.analysis_explanation_calls.running(PLAYER)


def test_a_request_replaced_during_its_search_starts_no_model_call(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    analysis = recorded("start")
    searching = threading.Event()
    finish_search = threading.Event()

    async def analyze(*args: Any, **kwargs: Any) -> EngineAnalysis:
        if not searching.is_set():
            searching.set()
            while not finish_search.is_set():
                await asyncio.sleep(0.01)
        result: EngineAnalysis = await analysis(*args, **kwargs)
        return result

    provider = _Provider(None)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant(provider))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, ENDPOINT, headers=headers, json=body("start"))
        assert searching.wait(10)
        second = client.post(ENDPOINT, headers=headers, json=body("start"))
        finish_search.set()
        replaced = first.result(10)
    assert second.status_code == 200, second.text
    assert replaced.status_code == 409
    assert replaced.json()["detail"] == endpoint_module.SUPERSEDED_DETAIL
    # Only the latest request reached the model.
    assert len(provider.requests) == 1


def test_a_failed_explanation_frees_the_player_slot(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    manager = app.state.engine_pool_manager
    monkeypatch.setattr(manager, "analyze_hint", AsyncMock(side_effect=TimeoutError))
    assert client.post(ENDPOINT, headers=headers, json=body("start")).status_code == 503
    monkeypatch.setattr(manager, "analyze_hint", recorded("start"))
    assert client.post(ENDPOINT, headers=headers, json=body("start")).status_code == 200


def test_the_request_session_is_released_before_search_and_generation(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = register(db_session)
    in_transaction: list[bool] = []
    analysis = recorded("start")

    async def analyze(*args: Any, **kwargs: Any) -> EngineAnalysis:
        in_transaction.append(db_session.in_transaction())
        result: EngineAnalysis = await analysis(*args, **kwargs)
        return result

    class _Checking(_Provider):
        async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
            in_transaction.append(db_session.in_transaction())
            return await super().generate(request)

    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", analyze)
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant(_Checking(None)))
    response = client.post(ENDPOINT, headers=headers, json=body("start"))
    assert response.status_code == 200, response.text
    assert in_transaction == [False, False]


@contextmanager
def _served(asgi_app: Any) -> Iterator[str]:
    """Serve ``asgi_app`` with uvicorn on an ephemeral port; the lifespan is the caller's."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(asgi_app, lifespan="off", log_level="warning", timeout_graceful_shutdown=5)
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.01)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()


def test_through_uvicorn_a_new_request_cancels_the_abandoned_model_call(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real middleware stack: the client leaves, then explains again.

    ``Request.is_disconnected`` never sees the first client leave behind
    ``IdempotencyMiddleware``; the second request must cancel the first call.
    """
    headers = register(db_session)
    monkeypatch.setattr(app.state.engine_pool_manager, "analyze_hint", recorded("start"))
    provider = _FirstCallBlocks()
    monkeypatch.setattr(endpoint_module, "read_local_explanation_provider", _grant_player(provider))

    async def leave_then_explain_again(base_url: str) -> httpx.Response:
        async with httpx.AsyncClient(base_url=base_url, headers=headers, timeout=20) as http:
            first = asyncio.ensure_future(http.post(ENDPOINT, json=body("start")))
            while not provider.started.is_set():
                assert not first.done(), first.result().text
                await asyncio.sleep(0.01)
            # The player moves on: the client aborts the first request.
            first.cancel()
            with suppress(asyncio.CancelledError):
                await first
            await asyncio.sleep(0.5)
            # The abandoned call still runs: the server did not see the disconnect.
            assert not provider.cancelled.is_set()
            return await http.post(ENDPOINT, json=body("start"))

    with _served(app) as base_url:
        second = asyncio.run(leave_then_explain_again(base_url))
        # Checked before the server stops, since its shutdown also cancels tasks.
        assert provider.cancelled.is_set()
    assert second.status_code == 200, second.text
    assert second.json()["fallback_reason"] == "provider_error"
    assert provider.calls == 2
