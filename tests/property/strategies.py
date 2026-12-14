"""Legal chess positions, engine-shaped search output and grounded claims."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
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
from spot64.explanations.fact_sheet import fact_sheet_from_board
from spot64.explanations.slots import SlotCatalogue, slot_names
from spot64.explanations.validator import RejectionReason
from spot64.learning.exercises.transfer import mirror_move

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
_FIXTURE = _FIXTURES / "analysis_board_lines.json"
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


_KNIGHT_FORK = ("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", ("b5c7",))
_DISCOVERED_SKEWER = ("4r3/8/8/4k3/8/8/4N3/4R1K1 w - - 0 1", ("e2c1",))
_DISCOVERED_ATTACK = ("4q2k/8/8/8/8/8/4N3/4R1K1 w - - 0 1", ("e2c1",))
_WEAK_ENTRY = ("8/5p2/7k/8/8/8/8/K3R3 b - - 0 1", ("f7f5", "e1e6"))
# Rank boundaries of the weak-square zone: White's 5th rank counts, its 4th doesn't.
_WEAK_FIFTH_RANK = ("8/8/8/7k/8/8/8/K3R3 w - - 0 1", ("e1e5",))
_WEAK_FOURTH_RANK = ("8/8/8/8/7k/8/8/K3R3 w - - 0 1", ("e1e4",))
_CONCEPT_EDGE_FENS = (
    "7k/8/8/8/Pp6/8/8/7K b - a3 0 1",  # legal en passant
    "4k3/P7/8/8/8/8/8/4K3 w - - 0 1",  # all four promotions
    "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",  # both castles
    "7k/6Q1/6K1/8/8/8/8/8 b - - 0 1",  # checkmate
    _KNIGHT_FORK[0],
    _DISCOVERED_SKEWER[0],
    "n7/7k/3P4/2P5/8/8/8/R6K b - - 0 1",  # trapped knight
    "k7/3q4/8/1n6/8/7b/8/1R4KR w - - 0 1",  # queen guards two attacked pieces
    _WEAK_ENTRY[0],
    _DISCOVERED_ATTACK[0],
)
_CONCEPT_EDGE_LINES = {
    "fork": (_KNIGHT_FORK,),
    "skewer": (_DISCOVERED_SKEWER,),
    "discovered_attacks": (_DISCOVERED_ATTACK, _DISCOVERED_SKEWER),
    "move_concepts": (_KNIGHT_FORK, _DISCOVERED_SKEWER, _DISCOVERED_ATTACK),
    "find_weak_square": (_WEAK_ENTRY, _WEAK_FIFTH_RANK, _WEAK_FOURTH_RANK),
}


def concept_edge_line(finder: str) -> st.SearchStrategy[tuple[str, tuple[str, ...]] | None]:
    """Let the CI budget reach tactics that need a specific legal continuation."""
    lines = _CONCEPT_EDGE_LINES.get(finder)
    return st.one_of(st.none(), st.sampled_from(lines)) if lines else st.none()


def concept_board() -> st.SearchStrategy[chess.Board]:
    """Mix legal play with recorded middlegames and rare legal board states."""
    return st.one_of(
        legal_board(),
        st.sampled_from(_RECORDED_FENS).map(chess.Board),
        st.sampled_from(_CONCEPT_EDGE_FENS).map(chess.Board),
    )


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
    return BoardSearch(root.fen(), _search_lines(draw, root, min_lines=min_lines))


def _search_lines(draw: DrawFn, root: chess.Board, *, min_lines: int = 1) -> list[SearchLine]:
    first_moves = list(root.legal_moves)
    if not first_moves:
        return []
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
    return lines


@dataclass(frozen=True)
class LessonSearch:
    fen: str
    played: str  # UCI, so fixture playback recomputes SAN from the root.
    fast: list[SearchLine]
    reply: list[SearchLine]
    focused: list[SearchLine]
    swing_cp: int
    mate_source: list[SearchLine] | None = None
    depth: Literal["deep", "interactive"] = "deep"

    def mirrored(self) -> LessonSearch:
        def move(uci: str) -> str:
            return mirror_move(chess.Move.from_uci(uci)).uci()

        def lines(source: list[SearchLine]) -> list[SearchLine]:
            return [{**line, "pv": [move(uci) for uci in line["pv"]]} for line in source]

        return replace(
            self,
            fen=chess.Board(self.fen).mirror().fen(),
            played=move(self.played),
            fast=lines(self.fast),
            reply=lines(self.reply),
            focused=lines(self.focused),
            mate_source=lines(self.mate_source) if self.mate_source is not None else None,
        )


_SWING_CP = st.one_of(st.sampled_from([99, 100, 199, 200, 299, 300]), st.integers(-1000, 1500))
_MOTIF_FIXTURES = json.loads(
    (_FIXTURES / "motif_holdout" / "synthetic_cases.json").read_text(encoding="utf-8")
)


@st.composite
def lesson_search(draw: DrawFn, *, different_best: bool = False) -> LessonSearch:
    """Search at a decision and at the position reached by a legal played move."""
    source = draw(board_search(min_lines=2 if different_best else 1))
    reached = chess.Board(source.fen)
    best = source.lines[0]["pv"][0]
    choices = [
        move.uci() for move in reached.legal_moves if not different_best or move.uci() != best
    ]
    played = draw(st.sampled_from(choices))
    reached.push_uci(played)
    return LessonSearch(
        source.fen,
        played,
        source.lines,
        _search_lines(draw, reached),
        _search_lines(draw, reached),
        draw(_SWING_CP),
        depth=draw(st.sampled_from(("deep", "interactive"))),
    )


@st.composite
def motif_search(draw: DrawFn, code: str) -> LessonSearch:
    """Vary a known motif by colour, move counters, played move and reply searches."""
    proof = draw(st.sampled_from([case for case in _MOTIF_FIXTURES if case["code"] == code]))
    root = chess.Board(proof["fen"])
    root.fullmove_number = draw(st.integers(1, 90))
    fen = root.fen()
    pv = proof["line"]
    played = draw(st.sampled_from([move.uci() for move in root.legal_moves if move.uci() != pv[0]]))
    root.push_uci(played)
    fast: SearchLine = (
        {"pv": pv, "score_mate": proof["mate"]}
        if proof["mate"] is not None
        else {"pv": pv, "score_cp": draw(st.integers(200, 1200))}
    )
    search = LessonSearch(
        fen,
        played,
        [fast],
        _search_lines(draw, root),
        _search_lines(draw, root),
        draw(st.integers(200, 1500)),
    )
    return search.mirrored() if draw(st.booleans()) else search


# 1.e4 d5, White to move: Bb5+ checks, exd5 wins a pawn, and after 2.Nf3 the
# reply dxe4 takes the e4 pawn.
_OPENING = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2"
# Searches for each trusted template other than allowed mate (its own strategy
# below). Each composes the evidence its detector reads.
_TEMPLATE_CASES: dict[str, tuple[LessonSearch, ...]] = {
    "threat_processing.missed_check": (
        LessonSearch(
            _OPENING,
            "g1f3",
            [{"pv": ["f1b5"], "score_cp": 400}],
            [{"pv": ["c7c6"], "score_cp": 0}],
            [],
            400,
        ),
    ),
    "threat_processing.missed_capture": (
        LessonSearch(
            _OPENING,
            "g1f3",
            [{"pv": ["e4d5"], "score_cp": 300}],
            [{"pv": ["c7c6"], "score_cp": 0}],
            [],
            300,
        ),
    ),
    "threat_processing.missed_direct_threat": (
        LessonSearch(
            _OPENING,
            "g1f3",
            [{"pv": ["e4d5"], "score_cp": 100}],
            [{"pv": ["d5e4"], "score_cp": 200}],
            [],
            300,
        ),
    ),
    # 1...Ne5 leaves the knight to Bxe5.
    "board_awareness.hanging_piece": (
        LessonSearch(
            "6k1/8/8/8/3B4/5n2/8/K7 b - - 0 1",
            "f3e5",
            [{"pv": ["f3h4"], "score_cp": -300}],
            [{"pv": ["d4e5"], "score_cp": 600}],
            [],
            300,
        ),
    ),
    # Nc7+ forks the king and the a8 rook, and with a queen on a6 three pieces;
    # the king steps aside instead.
    "tactics.fork.knight": (
        LessonSearch(
            "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1",
            "e1d1",
            [{"pv": ["b5c7", "e8d7", "c7a8"], "score_cp": 600}],
            [{"pv": ["a8a1"], "score_cp": 0}],
            [],
            600,
        ),
        LessonSearch(
            "r3k3/8/q7/1N6/8/8/8/4K3 w - - 0 1",
            "e1d1",
            [{"pv": ["b5c7", "e8d7", "c7a6"], "score_cp": 900}],
            [{"pv": ["a6b5"], "score_cp": 0}],
            [],
            900,
        ),
    ),
}
TEMPLATE_CODES = tuple(_TEMPLATE_CASES)


@st.composite
def template_search(draw: DrawFn, code: str) -> LessonSearch:
    """Vary one built-in lesson case by colour and move number."""
    case = draw(st.sampled_from(_TEMPLATE_CASES[code]))
    root = chess.Board(case.fen)
    root.fullmove_number = draw(st.integers(1, 90))
    search = replace(case, fen=root.fen())
    return search.mirrored() if draw(st.booleans()) else search


@st.composite
def allowed_mate_search(draw: DrawFn) -> LessonSearch:
    """Vary the recorded mate-in-one, keeping the fast and reply roots distinct."""
    root = chess.Board("8/8/8/8/8/1qk5/8/KR6 w - - 0 1")
    root.fullmove_number = draw(st.integers(1, 90))
    root.halfmove_clock = draw(st.integers(0, 80))
    best: SearchLine = {"pv": ["b1b3", "c3b3"], "score_cp": draw(st.integers(-100, 100))}
    reply: SearchLine = {"pv": ["b3b2"], "score_mate": 1}
    search = LessonSearch(
        root.fen(), "b1h1", [best], [reply], [], draw(st.integers(200, 1500)), mate_source=[best]
    )
    return search.mirrored() if draw(st.booleans()) else search


def template_claims(facts: BoardLinesFacts) -> st.SearchStrategy[ExplanationClaim]:
    return st.sampled_from(template_board_claims(fact_sheet_from_board(facts)).claims)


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
