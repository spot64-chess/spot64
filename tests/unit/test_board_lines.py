"""Analysis Board line facts, template and grounding on recorded Stockfish 18 lines."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import chess
import httpx
import pytest
from chess_lesson_spec import ExplanationClaim

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import assembly, reviewed_groups, reviewed_theme
from spot64.explanations.board_lines import (
    BOARD_SCHEMA_PATH,
    BoardLinesFacts,
    board_lines_facts_schema,
    board_lines_grounding,
    board_lines_request,
    board_narrator_system_prompt,
    board_slot_catalogue,
    build_board_lines_facts,
    claim_line_id,
    numbered_san,
    resolve_board_lines_explanation,
    scored_legal_lines,
    template_board_claims,
    template_board_explanation,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board
from spot64.explanations.validator import (
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.explanations.voice import voice_rules
from spot64.providers.llm import ExplanationRequest, LLMProviderError, local_ollama
from spot64.providers.llm.adapters import ExplanationConsentWithdrawn
from spot64.providers.llm.config import MAX_CONCURRENT_CALLS_ENV
from spot64.providers.llm.contracts import GeneratedExplanation
from tests.fixtures.record_analysis_board_lines import engine_key

RECORDING = json.loads(
    (Path(__file__).parents[1] / "fixtures/analysis_board_lines.json").read_text(encoding="utf-8")
)
POSITIONS: dict[str, dict[str, Any]] = RECORDING["positions"]


def _facts(name: str, count: int = 3) -> BoardLinesFacts:
    entry = POSITIONS[name]
    board = chess.Board(entry["fen"])
    analysis = EngineAnalysis.from_search(
        board, config=entry["config"], raw_result=entry["raw_result"]
    )
    return build_board_lines_facts(board, scored_legal_lines(board, analysis)[:count])


# Blackburne–Wilson, position 31208. The reviewed SF11 line and the displayed
# SF18 line diverge after 21...Bc5. Only the displayed continuation may be cited.
_BLACKBURNE = "r2q2kr/p3b1pp/1p3p2/1B2Q3/3p2b1/2N1B3/PPP3PP/3R1RK1 b - - 0 19"
_DISPLAYED = ["g4d1", "e5e6", "g8f8", "f1d1", "e7c5", "e6e4"]


def _blackburne_facts(
    pv: list[str], score_cp: int = -427, *, competing: bool = False
) -> BoardLinesFacts:
    board = chess.Board(_BLACKBURNE)
    lines = [{"pv": pv, "score_cp": score_cp}]
    if competing:
        lines.append({"pv": ["d8c8"], "score_cp": score_cp - 30})
    engine = EngineAnalysis.from_search(board, raw_result=lines)
    return build_board_lines_facts(board, scored_legal_lines(board, engine))


@pytest.mark.asyncio
@pytest.mark.parametrize("narrated", [False, True])
async def test_weak_square_leads_the_text_and_first_clickable_claim(
    monkeypatch: pytest.MonkeyPatch, narrated: bool
) -> None:
    facts = _blackburne_facts(_DISPLAYED)
    assess = AsyncMock(
        return_value=reviewed_groups.Assessment("assigned", 346, group=25, line=("d8c8",))
    )
    monkeypatch.setattr(reviewed_theme, "assessment", assess)

    class Narrator:
        model_identity = "ollama/test"

        async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
            # Choose one of the narrator's offered wordings for the verified idea.
            if request.claim_text_choices:
                claim = _claim(request.claim_text_choices[0], "idea", ())
            else:
                claim = _claim("The first move is {first:line-1}.", "line-1", ("g4d1",))
            return GeneratedExplanation(claims=(claim,))

    resolved = await resolve_board_lines_explanation(
        facts,
        environment={"SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"},
        local_provider=Narrator() if narrated else None,
    )
    assess.assert_awaited_once_with("/recorded/sf11", chess.Board(_BLACKBURNE))
    assert resolved.source == ("narrator" if narrated else "template")
    (lead,) = resolved.explanation.claims
    assert resolved.explanation.text == lead.text
    assert claim_line_id(lead, facts) == lead.evidence_ref == "line-1"
    assert lead.line == tuple(_DISPLAYED[:2])
    assert all(word in lead.text for word in ["queen", "e6", "light", "Qe6+", "check"])
    if narrated:
        assert lead.text.startswith("Follow ")
    replay = chess.Board(_BLACKBURNE)
    for move in lead.line:
        replay.push_uci(move)
    assert replay.piece_at(chess.E6) == chess.Piece(chess.QUEEN, chess.WHITE)
    assert chess.E6 in replay.checkers()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("lead_ok", "detail_outcome", "source", "reason"),
    [
        (True, "valid", "narrator", None),
        (True, "unavailable", "mixed", "provider_error"),
        (True, "withdrawn", "mixed", "provider_error"),
        (False, "withdrawn", "template", "provider_error"),
        (None, "withdrawn", "template", "provider_error"),
        (True, "truncated", "mixed", "provider_error"),
        (True, "unsupported", "mixed", "unsupported_claim"),
        (False, "valid", "mixed", "unsupported_claim"),
        (False, "unavailable", "template", "provider_error"),
    ],
)
async def test_board_uses_one_client_and_voice_and_labels_the_wording_shown(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    lead_ok: bool | None,
    detail_outcome: str,
    source: str,
    reason: str | None,
) -> None:
    monkeypatch.setattr(
        reviewed_theme,
        "assessment",
        AsyncMock(return_value=reviewed_groups.Assessment("assigned", 346, group=25)),
    )

    def unexpected_client(*_args: object) -> None:
        pytest.fail("The operator client was already supplied")

    monkeypatch.setattr(assembly, "DeadlineClient", unexpected_client)
    config = tmp_path / "operator.toml"
    config.write_text(
        '[llm]\nprovider="ollama"\nmodel="test"\nbase_url="http://127.0.0.1"\nvoice="terse"\n'
    )
    env = {"SPOT64_LLM_CONFIG": str(config), "SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"}
    calls: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["messages"][0]["content"].endswith(voice_rules("playful"))
        frames = payload["format"]["$defs"]["ExplanationClaim"]["properties"]["text"].get("enum")
        if frames and "{fact:line-2}" not in frames:
            calls.append("lead")
            if lead_ok is None:
                raise ExplanationConsentWithdrawn("Consent withdrawn before the lead")
            claim = _claim(frames[0] if lead_ok else "Unsupported claim", "idea", ())
        else:
            calls.append("detail")
            if detail_outcome == "unavailable":
                return httpx.Response(503)
            if detail_outcome == "withdrawn":
                raise ExplanationConsentWithdrawn("Consent withdrawn after the lead")
            if detail_outcome == "truncated":
                # SmolLM2 ended its full-line JSON in the middle of a string.
                return httpx.Response(200, json={"message": {"content": '{"claims":[{"text":"'}})
            text = "Spot the idea? {fact:line-2}" if detail_outcome == "valid" else "A rook wins."
            claim = _claim(text, "line-2", ())
        body = GeneratedExplanation(claims=(claim,)).model_dump_json()
        return httpx.Response(200, json={"message": {"content": body}})

    facts = _blackburne_facts(_DISPLAYED, competing=True)
    before = assembly.narrator_counts()["board"]
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        result = await resolve_board_lines_explanation(
            facts, environment=env, client=client, voice="playful"
        )
    after = assembly.narrator_counts()["board"]
    assert calls == (["lead"] if lead_ok is None else ["lead", "detail"])
    assert (result.source, result.fallback_reason) == (source, reason)
    assert after.attempts - before.attempts == (lead_ok is not None)
    assert after.not_attempted - before.not_attempted == (lead_ok is None)
    if detail_outcome == "withdrawn":
        assert after.fallback_total - before.fallback_total == (lead_ok is not None)
    if lead_ok is None:
        assert result.outcome == assembly.ExplanationOutcome("not_attempted")
    elif reason is None:
        assert result.outcome == assembly.ExplanationOutcome("accepted", "ollama/test")
    elif reason == "provider_error":
        assert result.outcome == assembly.ExplanationOutcome("provider_error", "ollama/test")
    else:
        assert result.outcome.kind == "rejected"
        assert result.outcome.model == "ollama/test"
        assert result.outcome.reason == reason
    lead, *details = result.explanation.claims
    assert lead.line == tuple(_DISPLAYED[:2])
    assert lead.text.startswith("Where can" if lead_ok else "With 20. Qe6+")
    if detail_outcome == "valid":
        assert len(details) == 1 and details[0].text.startswith("Spot the idea?")
    else:
        assert details == template_board_explanation(facts).claims[1:]


@pytest.mark.asyncio
async def test_detail_only_gets_the_time_left_by_the_accepted_lead(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        reviewed_theme,
        "assessment",
        AsyncMock(return_value=reviewed_groups.Assessment("assigned", 346, group=25)),
    )
    config = tmp_path / "operator.toml"
    config.write_text(
        '[llm]\nprovider="ollama"\nmodel="test"\nbase_url="http://127.0.0.1"\ntimeout_seconds=0.5\n'
    )
    calls = []

    async def reply(request: httpx.Request) -> httpx.Response:
        frames = json.loads(request.content)["format"]["$defs"]["ExplanationClaim"]["properties"][
            "text"
        ].get("enum")
        # Each response would succeed with a fresh 0.5 s. Only the first fits.
        calls.append("lead" if "{fact:line-2}" not in frames else "detail")
        await asyncio.sleep(0.30)
        claim = _claim(frames[0], "idea", ()) if frames else _claim("{first:line-1}.", "line-1", ())
        return httpx.Response(
            200,
            json={"message": {"content": GeneratedExplanation(claims=(claim,)).model_dump_json()}},
        )

    env = {"SPOT64_LLM_CONFIG": str(config), "SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"}
    facts = _blackburne_facts(_DISPLAYED, competing=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        result = await resolve_board_lines_explanation(facts, environment=env, client=client)
    assert calls == ["lead", "detail"]
    assert (result.source, result.fallback_reason) == ("mixed", "provider_error")
    assert result.outcome == assembly.ExplanationOutcome("timeout", "ollama/test")
    lead, *details = result.explanation.claims
    assert lead.text.startswith("Follow ") and lead.line == tuple(_DISPLAYED[:2])
    assert details == template_board_explanation(facts).claims[1:]


@pytest.mark.asyncio
@pytest.mark.parametrize("authorized", [True, False])
async def test_stalled_or_unauthorized_local_chat_returns_the_verified_template(
    monkeypatch: pytest.MonkeyPatch, authorized: bool
) -> None:
    monkeypatch.setattr(
        reviewed_theme,
        "assessment",
        AsyncMock(return_value=reviewed_groups.Assessment("assigned", 346, group=25)),
    )
    paths: list[str] = []

    async def stall(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "local"}]})
        await asyncio.Event().wait()
        raise AssertionError("expected cancellation")

    monkeypatch.setattr(
        local_ollama.httpx, "AsyncHTTPTransport", lambda **_: httpx.MockTransport(stall)
    )
    limits = local_ollama.LocalOllamaLimits(operation_seconds=0.1)
    provider = local_ollama.LocalOllamaExplanationProvider(
        "local", AsyncMock(return_value=authorized), limits
    )
    facts = _blackburne_facts(_DISPLAYED)
    env = {"SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"}
    template = await resolve_board_lines_explanation(facts, environment=env)
    async with asyncio.timeout(2):
        result = await resolve_board_lines_explanation(
            facts, environment=env, local_provider=provider
        )
    assert paths == (["/api/tags", "/api/chat"] if authorized else ["/api/tags"])
    assert result.source == "template" and result.fallback_reason == "provider_error"
    assert result.outcome == (
        assembly.ExplanationOutcome("timeout", "ollama/local")
        if authorized
        else assembly.ExplanationOutcome("not_attempted")
    )
    assert result.explanation == template.explanation
    assert result.explanation.claims[0].line == tuple(_DISPLAYED[:2])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pv", "group", "cp_white", "searches"),
    [
        (_DISPLAYED, 24, 346, 1),  # similar advantage, different group
        (_DISPLAYED, 25, -346, 1),  # engines favour opposite sides
        (_DISPLAYED, None, None, 1),  # SF11 unavailable
        (["g4d1"], 25, 346, 1),  # supported root, but no entry in the displayed line
    ],
)
async def test_unsupported_theme_keeps_the_whole_factual_explanation(
    monkeypatch: pytest.MonkeyPatch,
    pv: list[str],
    group: int | None,
    cp_white: int | None,
    searches: int,
) -> None:
    assess = AsyncMock(return_value=reviewed_groups.Assessment("recorded", cp_white, group=group))
    monkeypatch.setattr(reviewed_theme, "assessment", assess)
    facts = _blackburne_facts(pv)
    result = await resolve_board_lines_explanation(
        facts, environment={"SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"}
    )
    assert result.explanation == template_board_explanation(facts)
    assert assess.await_count == searches


@pytest.mark.asyncio
async def test_concurrent_theme_check_falls_back_and_cancellation_frees_capacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()

    async def pending(binary: str, board: chess.Board) -> reviewed_groups.Assessment:
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("expected cancellation")

    env = {"SPOT64_COACH_STOCKFISH_PATH": "/recorded/sf11"}
    monkeypatch.setattr(reviewed_theme, "assessment", pending)
    facts = _blackburne_facts(_DISPLAYED)
    first = asyncio.create_task(resolve_board_lines_explanation(facts, environment=env))
    try:
        async with asyncio.timeout(5):
            await entered.wait()
            busy = await resolve_board_lines_explanation(facts, environment=env)
        assert busy.explanation == template_board_explanation(facts)
    finally:
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
    assess = AsyncMock(return_value=reviewed_groups.Assessment("assigned", 346, group=25))
    monkeypatch.setattr(reviewed_theme, "assessment", assess)
    available = await resolve_board_lines_explanation(facts, environment=env)
    assert available.explanation.claims[0].line == tuple(_DISPLAYED[:2])


def test_the_recording_names_the_engine_that_produced_every_line() -> None:
    engine = RECORDING["engine"]
    assert engine == engine_key(entry["config"] for entry in POSITIONS.values())
    # The UCI ``id name`` carries the engine's name and version.
    assert engine["engine_name"].startswith("Stockfish ")
    assert engine["engine_version"].startswith("sha256:")


def test_the_recorder_refuses_lines_from_more_than_one_engine() -> None:
    configs = [entry["config"] for entry in POSITIONS.values()]
    other = dict(configs[0], engine_version="sha256:" + "0" * 64)
    with pytest.raises(RuntimeError, match="found 2"):
        engine_key([*configs, other])


def test_stored_schema_matches_the_models() -> None:
    assert json.loads(BOARD_SCHEMA_PATH.read_text(encoding="utf-8")) == board_lines_facts_schema()


@pytest.mark.parametrize("name", sorted(POSITIONS))
@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_template_is_grounded_for_every_recorded_position(name: str, count: int) -> None:
    facts = _facts(name, count)
    explanation = template_board_explanation(facts)
    assert explanation.claims
    assert {claim.evidence_ref for claim in explanation.claims} >= {
        line.line_id for line in facts.lines
    }
    for claim in explanation.claims:
        assert claim_line_id(claim, facts) in {line.line_id for line in facts.lines}
    assert len(explanation.claims) == count
    for line in facts.lines:
        if len(line.uci) > 1:
            assert numbered_san(chess.Board(facts.position.fen), line.uci) not in explanation.text
    assert (
        BoardLinesFacts.model_validate_json(facts.to_prompt_json(), strict=True).model_dump()
        == facts.model_dump()
    )


@pytest.mark.parametrize("name", sorted(POSITIONS))
def test_lines_keep_the_full_principal_variation(name: str) -> None:
    facts = _facts(name, 4)
    recorded = POSITIONS[name]["raw_result"]
    assert [list(line.uci) for line in facts.lines] == [entry["pv"] for entry in recorded]
    assert [len(line.moves) for line in facts.lines] == [len(entry["pv"]) for entry in recorded]
    for line, entry in zip(facts.lines, recorded, strict=True):
        assert line.depth == entry["depth"]
        assert line.moves[0].evaluation_after.status in ("centipawns", "mate")


def test_outcome_states_what_the_line_wins_and_threatens() -> None:
    facts = _facts("scholar_mate_in_one", 3)
    best = facts.lines[0]
    assert best.moves[0].san == "Qxf7#"
    assert best.evaluation.status == "mate"
    assert best.outcome.ends_in_checkmate
    assert best.outcome.material_change == 1
    assert best.outcome.checks_by_side_to_move == 1
    second = facts.lines[1]
    assert second.difference_from_best_cp is None  # mate against centipawns
    text = template_board_explanation(facts).text
    assert "4.Qxf7# gives checkmate." in text


def test_scores_stay_in_the_engine_data() -> None:
    facts = _facts("start", 3)
    assert [line.difference_from_best_cp for line in facts.lines] == [None, 6, 11]
    text = template_board_explanation(facts).text
    assert "0.06 pawns" not in text


def test_numbered_san_follows_the_side_to_move() -> None:
    black = chess.Board(POSITIONS["italian_black"]["fen"])
    assert numbered_san(black, ["a7a5", "f3g5"]) == "8...a5 9.Ng5"
    assert numbered_san(chess.Board(), ["e2e4", "e7e5", "g1f3"]) == "1.e4 e5 2.Nf3"


def test_lines_with_an_illegal_or_unscored_move_are_dropped_whole() -> None:
    board = chess.Board()
    analysis = EngineAnalysis(
        raw_result=[
            {"pv": ["e2e4", "e2e4"], "score_cp": 30},
            {"pv": ["d2d4"], "score_cp": 20, "score_mate": 3},
            {"pv": ["0000"], "score_cp": 10},
            {"pv": ["g1f3", "g8f6"], "score_cp": 15},
        ]
    )
    assert [line.uci for line in scored_legal_lines(board, analysis)] == [("g1f3", "g8f6")]


def _claim(text: str, evidence_ref: str, line: tuple[str, ...]) -> ExplanationClaim:
    return ExplanationClaim(text=text, evidence_ref=evidence_ref, line=line, disclosure_level=1)


def test_citation_requires_its_original_board_and_search() -> None:
    board = chess.Board()
    board.push_san("a3")
    board.push_san("a6")
    first = board_lines_grounding(_facts("start", 1))
    other = board_lines_grounding(_facts("start", 1))
    claim = GeneratedExplanation(claims=(_claim("Line 1 starts with e4.", "line-1", ("e2e4",)),))
    assert validate_generated_explanation(claim, first).claims[0].line == ("e2e4",)
    assert first.evidence[0].engine_analysis_id != other.evidence[0].engine_analysis_id
    for mismatch in (replace(first, fen=board.fen()), replace(first, evidence=other.evidence)):
        with pytest.raises(GroundedExplanationValidationError, match="position and search"):
            validate_generated_explanation(claim, mismatch)


def test_cannot_rebuild_a_citation_on_another_search_root() -> None:
    from chess.variant import AtomicBoard

    board = chess.Board()
    raw = [{"pv": ["e2e4"], "score_cp": 25}]
    analysis = EngineAnalysis.from_search(board, raw_result=raw)
    assert scored_legal_lines(board, analysis)[0].citation is not None
    assert scored_legal_lines(AtomicBoard(), analysis) == []
    atomic = AtomicBoard()
    searched = EngineAnalysis.from_search(atomic, raw_result=raw)
    facts = build_board_lines_facts(atomic, scored_legal_lines(atomic, searched))
    context = board_lines_grounding(facts)
    assert context.variant == "atomic"
    claim = GeneratedExplanation(claims=(_claim("Line 1 starts with e4.", "line-1", ("e2e4",)),))
    assert validate_generated_explanation(claim, context).claims[0].line == ("e2e4",)
    board.push_san("a3")
    board.push_san("a6")
    assert board.parse_san("e4") in board.legal_moves
    assert scored_legal_lines(board, analysis) == []
    detached = scored_legal_lines(board, EngineAnalysis(raw_result=raw))
    explanation = template_board_explanation(build_board_lines_facts(board, detached))
    assert explanation.text and not explanation.claims


@pytest.mark.parametrize(
    ("claim", "reason"),
    [
        # A move of line 2 cited from line 1's evidence.
        (_claim("Line 1 starts with 1.Nf3.", "line-1", ("e2e4",)), "move_not_verified"),
        # An evaluation no line records.
        (_claim("Line 1 is worth +1.50.", "line-1", ("e2e4",)), "evaluation_not_supported"),
        # Line 1 cited under line 2.
        (_claim("Line 2 begins 1.Nf3.", "line-2", ("e2e4",)), "unverified_line"),
        # The board has no shared comparison evidence.
        (
            _claim("Line 2 scores 0.90 pawns less than line 1.", "comparison", ()),
            "unknown_evidence",
        ),
    ],
)
def test_validator_rejects_claims_the_lines_do_not_support(
    claim: ExplanationClaim, reason: str
) -> None:
    facts = _facts("start", 3)
    with pytest.raises(GroundedExplanationValidationError) as raised:
        validate_generated_explanation(
            GeneratedExplanation(claims=(claim,)), board_lines_grounding(facts)
        )
    assert raised.value.reason == reason


def test_claim_without_a_line_is_linked_to_none() -> None:
    facts = _facts("start", 3)
    with pytest.raises(GroundedExplanationValidationError) as raised:
        claim_line_id(_claim("The lines differ.", "comparison", ()), facts)
    assert raised.value.reason == "missing_line"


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


@pytest.mark.asyncio
async def test_without_a_provider_the_template_is_returned() -> None:
    facts = _facts("start", 3)
    resolved = await resolve_board_lines_explanation(facts, environment={})
    assert resolved.source == "template"
    assert resolved.fallback_reason is None
    assert resolved.explanation == template_board_explanation(facts)


@pytest.mark.asyncio
async def test_grounded_provider_wording_replaces_the_template() -> None:
    facts = _facts("start", 1)
    provider = _Provider(
        (_claim("Look at the position after the move. {fact:line-1}", "line-1", ()),)
    )
    resolved = await resolve_board_lines_explanation(facts, local_provider=provider, environment={})
    assert resolved.source == "narrator"
    (claim,) = resolved.explanation.claims
    assert claim.text == "Look at the position after the move. 1.e4 places the pawn in the centre."
    assert claim.line == ("e2e4",)
    assert len(provider.requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ((_claim("Line 1 wins a queen.", "line-1", ("e2e4",)),), "unsupported_claim"),
        ((_claim("{first:line-9} is best.", "line-1", ("e2e4",)),), "unsupported_claim"),
        ((_claim("{first:line-2} is best.", "line-1", ("e2e4",)),), "unsupported_claim"),
        ((_claim("The lines differ.", "comparison", ()),), "unsupported_claim"),
        (None, "provider_error"),
    ],
)
async def test_rejected_provider_output_falls_back_to_the_template(
    claims: tuple[ExplanationClaim, ...] | None, reason: str
) -> None:
    facts = _facts("start", 3)
    resolved = await resolve_board_lines_explanation(
        facts, local_provider=_Provider(claims), environment={}
    )
    assert resolved.source == "template"
    assert resolved.fallback_reason == reason
    assert resolved.explanation == template_board_explanation(facts)


def test_mate_in_two_takes_priority_over_an_attacked_pawn() -> None:
    board = chess.Board("8/k1p5/8/2K5/8/8/8/1Q6 w - - 0 1")
    pv = ["c5c6", "a7a6", "b1a1"]
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": pv, "score_mate": 2}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    assert facts.lines[0].outcome.first_move_threats
    (claim,) = template_board_explanation(facts).claims
    assert "checkmate" in claim.text
    assert claim.line == tuple(pv)


@pytest.mark.parametrize("piece", ["queen", "rook", "bishop", "knight"])
def test_promotion_names_the_piece_that_replaces_the_pawn(piece: str) -> None:
    board = chess.Board("8/P7/7k/8/7q/8/8/6K1 w - - 0 1")
    uci = "a7a8" + chess.piece_symbol(chess.PIECE_NAMES.index(piece))
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": [uci], "score_cp": 0}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    (claim,) = template_board_explanation(facts).claims
    assert claim.text == f"1.{board.san(board.parse_uci(uci))} promotes the pawn to a {piece}."
    assert claim.line == (uci,)
    board.push_uci(uci)
    assert chess.piece_name(board.piece_type_at(chess.A8)) == piece


def test_unfinished_exchange_does_not_turn_into_a_material_loss_lesson() -> None:
    board = chess.Board()
    pv = "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 d2d4 e5d4".split()
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": pv, "score_cp": 48}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    assert facts.lines[0].outcome.material_change < 0
    (claim,) = template_board_explanation(facts).claims
    assert "centre" in claim.text
    assert claim.line == ("e2e4",)


def test_template_claims_cite_prefixes_of_their_lines() -> None:
    facts = _facts("king_pawn", 3)
    by_id = {line.line_id: line.uci for line in facts.lines}
    for claim in template_board_claims(fact_sheet_from_board(facts)).claims:
        linked = by_id[claim_line_id(claim, facts)]
        assert claim.line and linked[: len(claim.line)] == claim.line


def test_a_line_may_state_how_far_it_trails_line_one() -> None:
    facts = _facts("start", 3)
    claim = _claim("1.Nf3 is 6 centipawns worse than line 1.", "line-2", ("g1f3",))
    validate_generated_explanation(
        GeneratedExplanation(claims=(claim,)), board_lines_grounding(facts)
    )


@pytest.mark.parametrize("name", sorted(POSITIONS))
def test_prompt_is_the_slot_list_but_a_claim_may_cite_the_full_line(name: str) -> None:
    facts = _facts(name, 4)
    system, slots = board_lines_request(fact_sheet_from_board(facts)).messages
    assert system.content == board_narrator_system_prompt()
    catalogue = board_slot_catalogue(fact_sheet_from_board(facts))
    assert "comparison" not in slots.content
    for line in facts.lines:
        assert f'evidence_ref "{line.line_id}"' in slots.content
    # No facts JSON reaches the model, so long lines do not grow the prompt.
    assert '"schema_version"' not in system.content + slots.content
    for line in facts.lines:
        reference = catalogue.slots_for(line.line_id)[f"line:{line.line_id}"]
        assert reference.moves == line.uci[:1]
        assert reference.citation == line.uci
    # The facts the response, template and grounding use are not cut.
    assert [len(line.moves) for line in facts.lines] == [len(line.uci) for line in facts.lines]


@pytest.mark.asyncio
async def test_explanation_over_the_local_model_limit_gets_the_template(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two explanations at a limit of one: the second gets the template at once."""
    monkeypatch.setenv(MAX_CONCURRENT_CALLS_ENV, "1")
    entered = asyncio.Event()
    release = asyncio.Event()

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "local"}]})
        entered.set()
        await release.wait()
        return httpx.Response(503)

    def transport(**_kwargs: object) -> httpx.MockTransport:
        return httpx.MockTransport(handler)

    monkeypatch.setattr(local_ollama.httpx, "AsyncHTTPTransport", transport)

    async def authorized() -> bool:
        return True

    facts = _facts("start", 3)

    async def explain() -> Any:
        provider = local_ollama.LocalOllamaExplanationProvider("local", authorized)
        return await resolve_board_lines_explanation(facts, local_provider=provider, environment={})

    holder = asyncio.create_task(explain())
    try:
        async with asyncio.timeout(10):
            await entered.wait()
            over = await explain()
        assert over.source == "template"
        assert over.fallback_reason == "provider_error"
        assert over.explanation == template_board_explanation(facts)
        assert not holder.done()
    finally:
        release.set()
        async with asyncio.timeout(10):
            await asyncio.gather(holder, return_exceptions=True)
    assert holder.exception() is None


@pytest.mark.parametrize(
    ("fen", "pv", "mate", "expected"),
    [
        (
            "6k1/p4ppp/8/8/8/8/P4PPP/3R2K1 w - - 0 1",
            ["a2a3", "a7a6", "d1d8"],
            2,
            "After 1.a3, White plays Rd8#, which is checkmate.",
        ),
        (
            "3r2k1/p4ppp/8/8/8/8/P4PPP/6K1 b - - 0 1",
            ["a7a6", "a2a3", "d8d1"],
            2,
            "After 1...a6, Black plays Rd1#, which is checkmate.",
        ),
        (
            "3r2k1/5ppp/8/8/8/8/P4PPP/6K1 w - - 0 1",
            ["a2a3", "d8d1"],
            -1,
            "After 1.a3, Black plays Rd1#, which is checkmate.",
        ),
    ],
)
def test_a_later_mate_names_the_mating_colour_and_move(
    fen: str, pv: list[str], mate: int, expected: str
) -> None:
    # "The side to move" read as the other side once the first move was played.
    board = chess.Board(fen)
    facts = build_board_lines_facts(
        board,
        scored_legal_lines(
            board,
            EngineAnalysis.from_search(board, raw_result=[{"pv": pv, "score_mate": mate}]),
        ),
    )
    replay = board.copy()
    for move in pv:
        replay.push_uci(move)
    assert replay.is_checkmate()
    winner = "White" if replay.turn == chess.BLACK else "Black"
    claim = template_board_explanation(facts).claims[0]
    assert claim.text == expected
    assert expected.split(" plays")[0].endswith(winner)
    assert list(claim.line) == pv
    assert "side to move" not in claim.text


_BARE_MOVE = re.compile(r"^\S+ moves the (king|queen|rook|bishop|knight|pawn) to [a-h][1-8]\.$")


@pytest.mark.parametrize(
    ("name", "rank", "expected"),
    [
        ("king_pawn", 1, "1.Kd1 is the engine's first choice."),
        ("king_pawn", 2, "1.Kd2 scores 0.03 pawns less than line 1."),
        ("king_pawn", 3, "1.Kf1 scores the same as line 1."),
        ("rook_vs_knight_black", 4, "1...Rb8 scores 0.02 pawns more than line 1."),
        # Line 1 mates, so the line gives its own score.
        ("back_rank", 3, "1.Kf1 keeps an advantage of 6.25 pawns."),
    ],
)
def test_a_quiet_move_states_its_score_change_not_its_destination(
    name: str, rank: int, expected: str
) -> None:
    # #43: "1.Kf1 moves the king to f1." only restated the move.
    explanation = template_board_explanation(_facts(name, 5))
    assert explanation.claims[rank - 1].text == expected


def test_a_losing_quiet_move_names_the_opponent_as_ahead() -> None:
    entry = POSITIONS["back_rank"]
    board = chess.Board(entry["fen"])
    raw = [dict(line) for line in entry["raw_result"]]
    raw[2]["score_cp"] = -625
    analysis = EngineAnalysis.from_search(board, config=entry["config"], raw_result=raw)
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis)[:5])
    texts = [claim.text for claim in template_board_explanation(facts).claims]
    assert "1.Kf1 leaves the opponent ahead by 6.25 pawns." in texts


def test_a_defence_behind_the_attacking_pawn_is_not_stated() -> None:
    # #336: White's e4 pawn blocks g2-d5, so Qg2 guards d5 only after exd5 opens the line.
    # It does guard the attacked pawn on g3 now, and the validated template says so.
    board = chess.Board("7k/3n4/r6r/3pp1P1/pP2P1np/2PR2pq/PB1P4/2RK1B2 b - - 0 38")
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": ["h3g2"], "score_cp": 0}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    (claim,) = template_board_explanation(facts).claims
    assert claim.text == "38...Qg2 defends the attacked pawn on g3."
    assert list(claim.line) == ["h3g2"]


def test_no_recorded_line_only_restates_its_move() -> None:
    for name in POSITIONS:
        for claim in template_board_explanation(_facts(name, 5)).claims:
            assert not _BARE_MOVE.match(claim.text), (name, claim.text)
