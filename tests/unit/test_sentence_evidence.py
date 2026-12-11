import chess
import pytest
from pydantic import ValidationError

from spot64.explanations.group_lines import MoveIdea, idea_for_group
from spot64.explanations.reviewed_voice import reviewed_claim
from spot64.explanations.sentence_evidence import SentenceEvidence, joined_sentence_text


@pytest.mark.parametrize(
    ("fen", "moves"),
    [
        (None, ["e2e4"]),
        ("not a FEN", ["e2e4"]),
        (chess.STARTING_FEN, []),
        (chess.STARTING_FEN, ["e2e4", "g1f3"]),
        (chess.STARTING_FEN, ["0000"]),
    ],
)
def test_line_requires_a_legal_nonempty_prefix(fen: str | None, moves: list[str]) -> None:
    with pytest.raises(ValidationError):
        SentenceEvidence(text="White advances a pawn.", kind="line", origin_fen=fen, moves=moves)


@pytest.mark.parametrize("kind", ["fact", "advice", "unavailable"])
def test_no_other_kind_can_carry_replay_moves(kind: str) -> None:
    with pytest.raises(ValidationError, match="Only line evidence"):
        SentenceEvidence.model_validate({"text": "A sentence.", "kind": kind, "moves": ["e2e4"]})


def test_a_root_fact_does_not_get_a_continuation() -> None:
    fen = "7k/8/8/8/3Pp3/8/8/K7 w - - 0 1"
    # A pawn's verified starting position is a fact, not a replay of the later capture.
    idea = MoveIdea("White’s pawn is on d4.", "It advances to d5.", ("d4d5",), observation_ply=0)
    claim = reviewed_claim(idea, "line-1")
    fact, consequence = claim.evidence(fen)
    assert fact.kind == "fact" and fact.detail == "White’s pawn is on d4."
    assert fact.origin_fen is None and fact.moves == []
    assert consequence.detail == "d5" and consequence.moves == ["d4d5"]
    assert joined_sentence_text([fact, consequence]) == claim.claim.text


def test_unsupported_observation_cannot_borrow_the_consequence_replay() -> None:
    idea = MoveIdea("White threatens mate.", "White advances the pawn to e4.", ("e2e4",), None)
    claim = reviewed_claim(idea, "line-1")
    observation, consequence = claim.evidence(chess.STARTING_FEN)
    assert observation.text == "White threatens mate."
    assert observation.kind == "unavailable"
    assert observation.origin_fen is observation.detail is None and observation.moves == []
    assert consequence.kind == "line" and consequence.moves == ["e2e4"]
    with pytest.raises(ValidationError, match="frozen"):
        observation.kind = "advice"


def test_numbered_san_is_not_a_sentence_boundary() -> None:
    fen = "7k/8/6B1/8/3p4/2N5/8/K7 w - - 0 1"
    idea = idea_for_group(chess.Board(fen), ["g6d3", "d4c3"], 8, 100)
    assert idea is not None
    wording = reviewed_claim(idea, "line-1")
    observation, consequence = wording.evidence(fen)
    assert "1. Bd3" in observation.text and observation.moves == ["g6d3"]
    assert "1...dxc3" in consequence.text and consequence.moves == ["g6d3", "d4c3"]
    assert joined_sentence_text([observation, consequence]) == wording.claim.text
