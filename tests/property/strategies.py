"""Legal chess positions, engine-shaped search output and Analysis Board claims."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import chess
from chess_lesson_spec import ExplanationClaim
from hypothesis import assume
from hypothesis import strategies as st
from hypothesis.strategies import DrawFn

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.board_lines import (
    BoardLinesFacts,
    build_board_lines_facts,
    scored_legal_lines,
    template_board_claims,
)
from spot64.explanations.slots import SlotCatalogue, slot_names
from spot64.explanations.validator import RejectionReason

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "analysis_board_lines.json"
_RECORDED_FENS: tuple[str, ...] = tuple(
    item["fen"] for item in json.loads(_FIXTURE.read_text(encoding="utf-8"))["positions"].values()
)


@st.composite
def legal_board(draw: DrawFn, *, max_plies: int = 80) -> chess.Board:
    """Reach any returned board by legal play from the starting position."""
    board = chess.Board()
    for _ in range(draw(st.integers(0, max_plies))):
        legal = list(board.legal_moves)
        if not legal:
            break
        board.push(draw(st.sampled_from(legal)))
    return board


class SearchLine(TypedDict):
    pv: list[str]
    score_cp: NotRequired[int]
    score_mate: NotRequired[int]


@dataclass(frozen=True)
class BoardSearch:
    fen: str
    lines: list[SearchLine]

    def facts(self) -> BoardLinesFacts:
        board = chess.Board(self.fen)
        search = EngineAnalysis.from_search(board, raw_result=[dict(line) for line in self.lines])
        lines = scored_legal_lines(board, search)
        assert len(lines) == len(self.lines) and all(line.citation for line in lines)
        return build_board_lines_facts(board, lines)


def _score_order(line: SearchLine) -> tuple[int, int]:
    if (mate := line.get("score_mate")) is not None:
        return (1 if mate > 0 else -1, -mate)
    return (0, line["score_cp"])


@st.composite
def board_search(draw: DrawFn, *, min_lines: int = 1) -> BoardSearch:
    """Draw 1–3 distinct candidates, each with at most 8 legal plies and one score."""
    root = draw(
        st.one_of(legal_board(), st.sampled_from(_RECORDED_FENS).map(chess.Board)).filter(
            lambda board: board.legal_moves.count() >= min_lines
        )
    )
    first_moves = list(root.legal_moves)
    lines: list[SearchLine] = []
    for _ in range(draw(st.integers(min_lines, min(3, len(first_moves))))):
        replay = root.copy(stack=False)
        first = draw(st.sampled_from(first_moves))
        first_moves.remove(first)
        replay.push(first)
        pv = [first.uci()]
        for _ in range(draw(st.integers(0, 7))):
            legal = list(replay.legal_moves)
            if not legal:
                break
            move = draw(st.sampled_from(legal))
            replay.push(move)
            pv.append(move.uci())
        if replay.is_checkmate():
            mate = (len(pv) + 1) // 2 if replay.turn != root.turn else -(len(pv) // 2)
            lines.append({"pv": pv, "score_mate": mate})
        elif replay.is_stalemate():
            lines.append({"pv": pv, "score_cp": 0})
        elif draw(st.booleans()):
            mate = draw(st.integers(5, 20))
            lines.append({"pv": pv, "score_mate": mate if draw(st.booleans()) else -mate})
        else:
            lines.append({"pv": pv, "score_cp": draw(st.integers(-1200, 1200))})
    lines.sort(key=_score_order, reverse=True)
    return BoardSearch(root.fen(), lines)


def template_claims(facts: BoardLinesFacts) -> st.SearchStrategy[ExplanationClaim]:
    return st.sampled_from(template_board_claims(facts).claims)


def _first_move_claim(ref: str) -> ExplanationClaim:
    return ExplanationClaim(
        text=f"The first move is {{first:{ref}}}.", evidence_ref=ref, disclosure_level=1
    )


def offered_slot_claims(catalogue: SlotCatalogue) -> st.SearchStrategy[ExplanationClaim]:
    choices = [_first_move_claim(ref) for ref in catalogue.by_evidence]
    if catalogue.example is not None:
        names = set(slot_names(catalogue.example))
        ref = next(ref for ref, slots in catalogue.by_evidence.items() if names <= slots.keys())
        choices.append(
            ExplanationClaim(text=catalogue.example, evidence_ref=ref, disclosure_level=1)
        )
    return st.sampled_from(choices)


GroundingPath = Literal["grammar", "slots"]


@dataclass(frozen=True)
class ClaimMutation:
    path: GroundingPath
    claim: ExplanationClaim
    reason: RejectionReason


@st.composite
def invalid_claims(
    draw: DrawFn, facts: BoardLinesFacts, catalogue: SlotCatalogue
) -> tuple[ClaimMutation, ...]:
    """Change exactly one citation or one text token; leave the other fields grounded."""
    root = chess.Board(facts.position.fen)
    original = draw(template_claims(facts))
    ref = original.evidence_ref
    line = next(line for line in facts.lines if line.line_id == ref)
    verified_san = {move.san for move in line.moves}
    alternatives = [
        m for m in root.legal_moves if m.uci() not in line.uci and root.san(m) not in verified_san
    ]
    assume(alternatives)
    off_line = draw(st.sampled_from(alternatives))
    mentioned = " ".join(slot.value for slot in catalogue.slots_for(ref).values())
    pv = " ".join(line.uci)
    square = draw(
        st.sampled_from([s for s in chess.SQUARE_NAMES if s not in pv and s not in mentioned])
    )
    other = draw(
        st.sampled_from([candidate for candidate in catalogue.by_evidence if candidate != ref])
    )
    slot = _first_move_claim(ref)
    return (
        # The contract checks malformed UCI, legality and then the verified prefix.
        # Syntactically UCI, but a pawn cannot promote from the first rank.
        ClaimMutation(
            "grammar", original.model_copy(update={"line": ("a1a8n",)}), "illegal_line_move"
        ),
        ClaimMutation(
            "grammar", original.model_copy(update={"line": ("not-a-move",)}), "malformed_line_move"
        ),
        ClaimMutation(
            "grammar", original.model_copy(update={"line": (off_line.uci(),)}), "unverified_line"
        ),
        # The slot path checks ownership/existence before inspecting raw chess notation.
        ClaimMutation(
            "slots",
            slot.model_copy(update={"text": f"The first move is {{first:{other}}}."}),
            "slot_not_in_evidence",
        ),
        ClaimMutation(
            "slots",
            slot.model_copy(update={"text": "The first move is {unknown}."}),
            "unknown_slot",
        ),
        *(
            ClaimMutation(
                "slots",
                slot.model_copy(update={"text": f"The first move is {token}."}),
                "chess_token_outside_slot",
            )
            for token in (root.san(off_line), off_line.uci(), square)
        ),
    )


def generated_text() -> st.SearchStrategy[str]:
    """Free text plus fragments likely to reach the notation and slot parsers."""
    return st.one_of(
        st.text(min_size=1, max_size=160),
        st.lists(
            st.sampled_from(
                (
                    "After",
                    "1.e4",
                    "e2e4",
                    "Qh7#",
                    "O-O",
                    "...",
                    "the pawn",
                    "wins",
                    "{first:line-1}",
                    "{eval:line-1}",
                    "{unknown}",
                    "{",
                    "}",
                    "’",
                    ".",
                )
            ),
            min_size=1,
            max_size=10,
        ).map(" ".join),
    )
