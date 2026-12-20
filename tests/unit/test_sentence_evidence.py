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


@pytest.mark.parametrize(
    ("evidence", "reason"),
    [
        ({"kind": "fact", "detail": "A fact.", "moves": []}, "position they describe"),
        (
            {"kind": "fact", "detail": "A fact.", "origin_fen": "not a FEN", "moves": []},
            "fen",
        ),
        (
            {
                "kind": "fact",
                "detail": "A fact.",
                "origin_fen": chess.STARTING_FEN,
                "moves": [],
                "squares": ["e9"],
            },
            "'e9' is not in list",
        ),
        (
            {
                "kind": "line",
                "origin_fen": chess.STARTING_FEN,
                "moves": ["e2e4"],
                "squares": ["e4"],
            },
            "Only fact evidence can mark squares",
        ),
        ({"kind": "advice", "origin_fen": chess.STARTING_FEN, "moves": []}, "cannot carry proof"),
    ],
)
def test_a_fact_needs_its_position_and_only_a_fact_marks_squares(
    evidence: dict[str, object], reason: str
) -> None:
    with pytest.raises(ValidationError, match=reason):
        SentenceEvidence.model_validate({"text": "A sentence.", **evidence})


def test_a_fact_marks_squares_on_its_position() -> None:
    fact = SentenceEvidence(
        text="The knight is on f3.",
        kind="fact",
        detail="White’s knight is on f3.",
        origin_fen=chess.STARTING_FEN,
        moves=[],
        squares=["f3"],
    )
    assert fact.squares == ["f3"] and fact.origin_fen == chess.STARTING_FEN


def test_a_root_fact_does_not_get_a_continuation() -> None:
    fen = "7k/8/8/8/3Pp3/8/8/K7 w - - 0 1"
    # A pawn's verified starting position is a fact, not a replay of the later capture.
    idea = MoveIdea("White’s pawn is on d4.", "It advances to d5.", ("d4d5",), observation_ply=0)
    claim = reviewed_claim(idea, "line-1")
    fact, consequence = claim.evidence(fen)
    assert fact.kind == "fact" and fact.detail == "White’s pawn is on d4."
    # The fact shows the position it describes, without moves or squares of its own.
    assert fact.origin_fen == fen and fact.moves == [] and fact.squares == []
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


_LINE = {"text": "The line.", "kind": "line", "origin_fen": chess.STARTING_FEN, "moves": ["e2e4"]}
_FACT = {
    "text": "The position.",
    "kind": "fact",
    "detail": "A fact.",
    "origin_fen": chess.STARTING_FEN,
    "moves": [],
}
_OTHER_FEN = chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1").fen()


def test_a_sentence_lists_its_line_and_fact_premises() -> None:
    sentence = SentenceEvidence.model_validate(
        {**_LINE, "text": "e4 takes the centre.", "premises": [_LINE, _FACT]}
    )
    assert [(p.kind, p.moves) for p in sentence.premises] == [("line", ["e2e4"]), ("fact", [])]
    fact = SentenceEvidence.model_validate({**_FACT, "premises": [_LINE, _FACT]})
    assert len(fact.premises) == 2


@pytest.mark.parametrize(
    ("sentence", "premises", "reason"),
    [
        (
            {"text": "Look again.", "kind": "advice", "moves": []},
            [_LINE, _FACT],
            "Only line and fact evidence have premises",
        ),
        (_LINE, [_LINE], "only premise lists none"),
        (
            _LINE,
            [_LINE, {"text": "Look again.", "kind": "advice", "moves": []}],
            "one line or one fact",
        ),
        (_LINE, [_LINE, {**_FACT, "premises": [_LINE, _FACT]}], "one line or one fact"),
        (
            _LINE,
            [_LINE, {**_FACT, "origin_fen": _OTHER_FEN}],
            "start from the sentence's position",
        ),
        (
            _LINE,
            [{**_LINE, "moves": ["d2d4"]}, _FACT],
            "own proof must be one of its premises",
        ),
    ],
)
def test_premises_are_lines_and_facts_from_the_sentence_position_including_its_proof(
    sentence: dict[str, object], premises: list[dict[str, object]], reason: str
) -> None:
    with pytest.raises(ValidationError, match=reason):
        SentenceEvidence.model_validate({**sentence, "premises": premises})
