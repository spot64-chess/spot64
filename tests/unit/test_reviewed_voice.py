from dataclasses import dataclass, replace
from pathlib import Path

import chess
import pytest
from chess_lesson_spec import ExplanationClaim

from spot64.explanations.group_lines import MoveIdea
from spot64.explanations.reviewed_voice import generate_reviewed_claim, voice_reviewed_idea
from spot64.explanations.sentence_evidence import joined_sentence_text
from spot64.explanations.settings import LocalNarratorProvider
from spot64.explanations.voice import NARRATOR_VOICES, NarratorVoice
from spot64.explanations.weak_squares import WeakSquare
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation, LLMProviderError


@dataclass(frozen=True)
class CheckedIdea(WeakSquare):
    """Recorded #188 result for Blackburne–Wilson, registry position 31208."""

    side: str = "White"
    piece: str = "queen"
    origin: str = "e5"
    colour: str = "light"
    square: str = "e6"
    move: str = "20. Qe6+"
    consequence: str = "checks the king on g8"
    defender: str = "Black"
    line: tuple[str, ...] = ("g4d1", "e5e6")


_BLACKBURNE = "r2q2kr/p3b1pp/1p3p2/1B2Q3/3p2b1/2N1B3/PPP3PP/3R1RK1 b - - 0 19"


@pytest.mark.asyncio
@pytest.mark.parametrize("voice", NARRATOR_VOICES)
@pytest.mark.parametrize("index", [0, 1])
async def test_a_weak_square_lead_replays_to_the_position_before_the_entry_move(
    voice: NarratorVoice, index: int
) -> None:
    # The queen reaches e6 on the second ply, so its origin and the weak square are
    # shown after 19...Bxd1, never claimed as facts of the analysed position.
    idea = CheckedIdea()
    result = await generate_reviewed_claim(idea, "played", ChooseWording(index), voice)
    evidence = result.evidence(_BLACKBURNE)
    assert joined_sentence_text(evidence) == result.claim.text
    for sentence in evidence:
        names_square = "e5" in sentence.text or "e6" in sentence.text
        if sentence.kind == "line" and sentence.moves == ["g4d1"]:
            assert sentence.detail == "White’s queen is on e5, and the light square e6 is weak."
        elif names_square:
            assert sentence.kind == "line" and sentence.moves == ["g4d1", "e5e6"]
        assert sentence.kind != "fact"


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1])
async def test_a_weak_square_on_the_position_itself_marks_the_piece_and_the_square(
    index: int,
) -> None:
    board = chess.Board(_BLACKBURNE)
    board.push_uci("g4d1")
    # The entry move is the first ply, so the queen on e5 and the weak e6 are facts of the
    # position shown, not of one replayed later.
    idea = replace(CheckedIdea(), line=("e5e6",))
    # Coach frames name the piece or the square before the move; terse ones do not.
    result = await generate_reviewed_claim(idea, "played", ChooseWording(index), "coach")
    facts = [s for s in result.evidence(board.fen()) if s.kind == "fact"]
    assert facts
    for fact in facts:
        assert fact.origin_fen == board.fen() and fact.moves == []
        assert fact.squares == ["e5", "e6"]
        assert fact.detail == "White’s queen is on e5, and the light square e6 is weak."


class ChooseWording:
    def __init__(self, index: int = 0) -> None:
        self.index = index

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        return GeneratedExplanation(
            claims=(
                ExplanationClaim(
                    text=request.claim_text_choices[self.index],
                    evidence_ref="idea",
                    disclosure_level=1,
                ),
            )
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("voice", NARRATOR_VOICES)
@pytest.mark.parametrize("index", [0, 1])
async def test_each_voice_keeps_the_two_verified_facts_and_the_cited_moves(
    voice: NarratorVoice, index: int
) -> None:
    observation = "White advances the passed pawn from e5 to e6."
    consequence = "Black’s king moves to h7."
    idea = MoveIdea(observation, consequence, ("e5e6", "h8h7"), observation_ply=1)
    result = await generate_reviewed_claim(idea, "played", ChooseWording(index), voice)
    fen = "7k/8/8/4P3/8/8/8/4R1K1 w - - 0 1"
    evidence = result.evidence(fen)
    assert joined_sentence_text(evidence) == result.claim.text
    assert result.claim.line == idea.line and result.claim.evidence_ref == "played"
    assert [(s.text, s.origin_fen, s.moves) for s in evidence if s.kind == "line"] == [
        (observation, fen, ["e5e6"]),
        (consequence, fen, ["e5e6", "h8h7"]),
    ]
    assert sum(s.kind == "advice" for s in evidence) == (0 if voice == "terse" else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("voice", NARRATOR_VOICES)
@pytest.mark.parametrize("index", [0, 1])
async def test_each_offered_wording_preserves_the_reviewed_move_and_replay(
    voice: NarratorVoice, index: int
) -> None:
    idea = CheckedIdea()
    provider = LocalNarratorProvider(ChooseWording(index), voice)
    claim = await voice_reviewed_idea(
        idea, "game-analysis-id", local_provider=provider, environment={}
    )
    assert claim.evidence_ref == "game-analysis-id"
    assert claim.line == idea.line
    assert claim.text != idea.explanation()
    for fact in (
        "White’s queen on e5",
        "the light square e6",
        "20. Qe6+",
        "checks the king on g8",
        "After that move, no black pawn guards e6",
    ):
        assert fact in claim.text
    board = chess.Board("r2q2kr/p3b1pp/1p3p2/1B2Q3/3p2b1/2N1B3/PPP3PP/3R1RK1 b - - 0 19")
    board.push_uci(claim.line[0])
    move = board.parse_uci(claim.line[1])
    assert board.variation_san([move]) == idea.move
    board.push(move)
    assert board.piece_at(chess.E6) == chess.Piece(chess.QUEEN, chess.WHITE)
    assert chess.E6 in board.checkers() and board.king(chess.BLACK) == chess.G8


@pytest.mark.asyncio
async def test_opposite_side_and_target_are_taken_from_this_positions_slots() -> None:
    # Registry position 22327. The target is a rook, not a king in check.
    idea = replace(
        CheckedIdea(),
        side="Black",
        defender="White",
        piece="knight",
        origin="g4",
        square="e3",
        colour="dark",
        move="32...Ne3",
        consequence="attacks the rook on d1",
        line=tuple("c6d4 c3d4 d8d4 d2c3 f8d8 c3a1 d4d7 a3a4 g4e3".split()),
    )
    claim = await voice_reviewed_idea(
        idea, "line-1", local_provider=ChooseWording(), environment={}
    )
    assert claim.text.startswith(
        "Follow Black’s knight on g4 to the dark square e3. "
        "With 32...Ne3, it attacks the rook on d1."
    )
    assert "no white pawn guards e3" in claim.text
    assert claim.line == idea.line and claim.evidence_ref == "line-1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault",
    [
        "unavailable",
        "extra claim",
        "changed line",
        "changed reference",
        "certain",
        "hint level",
        "missing fact",
        "negation",
        "swapped slots",
        "new threat",
        "extra result",
    ],
)
async def test_reject_entire_generation_and_return_exact_original(fault: str) -> None:
    class Faulty:
        async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
            if fault == "unavailable":
                raise LLMProviderError("offline")
            (claim,) = (await ChooseWording().generate(request)).claims
            alterations = {
                "changed line": {"line": ("g4d1",)},
                "changed reference": {"evidence_ref": "line-2"},
                "certain": {"certainty": "certain"},
                "hint level": {"disclosure_level": 2},
                "missing fact": {"text": claim.text.replace("{effect}", "")},
                "negation": {"text": claim.text.replace("it {effect}", "it almost {effect}")},
                "swapped slots": {"text": claim.text.replace("{actor}", "{move}")},
                "new threat": {"text": claim.text + " It threatens the rook."},
                "extra result": {"text": claim.text + " Victory is inevitable."},
            }
            claims = (
                (claim, claim)
                if fault == "extra claim"
                else (claim.model_copy(update=alterations[fault]),)
            )
            return GeneratedExplanation(claims=claims)

    idea = CheckedIdea()
    original = await voice_reviewed_idea(idea, "line-1", environment={})
    assert original == ExplanationClaim(
        text=idea.explanation(), evidence_ref="line-1", line=idea.line, disclosure_level=1
    )
    assert (
        await voice_reviewed_idea(idea, "line-1", environment={}, local_provider=Faulty())
        == original
    )


@pytest.mark.asyncio
async def test_operator_template_disables_local_generation(tmp_path: Path) -> None:
    config = tmp_path / "wording.toml"
    config.write_text('[llm]\nprovider = "template"\n')
    idea = CheckedIdea()
    claim = await voice_reviewed_idea(
        idea,
        "line-1",
        local_provider=ChooseWording(),
        environment={"SPOT64_LLM_CONFIG": str(config)},
    )
    assert claim.text == idea.explanation()


@pytest.mark.asyncio
async def test_unreadable_operator_config_keeps_the_reviewed_claim(tmp_path: Path) -> None:
    idea = CheckedIdea()
    claim = await voice_reviewed_idea(
        idea, "line-1", environment={"SPOT64_LLM_CONFIG": str(tmp_path)}
    )
    assert claim.text == idea.explanation() and claim.line == idea.line
