"""Probe positions that check any engine against the evidence rules.

docs/engine-evidence.md lists the rules. Each probe is searched through
Spot64's own adapter at the review node budget, as game analysis searches,
from White to move and from its colour-mirrored copy with Black to move. A
probe ends in one of four states:

- ``pass``: the result follows every rule.
- ``violation``: at least one rule is broken; ``findings`` names them.
- ``unsupported``: the engine lacks a capability the probe needs
  (``EngineCapabilityError``, including a search that overran its deadline).
- ``not reported``: the probe checks the score's sign, and the engine sent no score.

Any other exception is an error in the engine or in Spot64 and is raised.
Run probes one at a time: each collects python-chess's reports of dropped PVs,
which name no search, and a second probe started while one runs raises.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.chess.analysis.conformance import (
    Finding,
    check_analysis,
    unreadable_pvs,
    unreported,
)
from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.review import REVIEW_NODES
from spot64.explanations.board_lines import scored_legal_lines
from spot64.providers.engine.config import EngineConfig
from spot64.providers.engine.uci import EngineCapabilityError
from spot64.providers.stockfish.adapter import StockfishAdapter
from spot64.providers.stockfish.identity import executable_signature

type Outlook = Literal["ahead", "behind"]
type State = Literal["pass", "violation", "unsupported", "not reported"]


@dataclass(frozen=True)
class Probe:
    """A position with White to move; ``outlook`` is the side to move's, if decided."""

    name: str
    fen: str
    multipv: int = 1
    outlook: Outlook | None = None


PROBES = (
    Probe("start", chess.STARTING_FEN, multipv=4),
    # A queen and a rook up with no tactic against the side to move.
    Probe("queen-and-rook-up", "6k1/5pp1/7p/8/8/8/5PPP/R2Q2K1 w - - 0 1", outlook="ahead"),
    Probe("mate-in-1", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", outlook="ahead"),
    # Kg1 is the only move, and Black mates after it.
    Probe("mated-in-1", "k7/8/8/8/8/8/r3q3/7K w - - 0 1", outlook="behind"),
    Probe("one-legal-move", "k7/8/8/8/8/8/r3q3/7K w - - 0 1", multipv=4),
    Probe("castling", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
    Probe("en-passant-and-promotion", "8/P7/8/3pP3/8/8/8/k6K w - d6 0 1", multipv=4),
    Probe("checkmated", "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"),
    Probe("stalemate", "8/8/8/8/8/6k1/5q2/7K w - - 0 1"),
)
COLOURS = (chess.WHITE, chess.BLACK)


@dataclass(frozen=True)
class ProbeResult:
    probe: str
    colour: str
    state: State
    findings: tuple[Finding, ...] = ()
    unreported: tuple[str, ...] = ()
    reason: str = ""

    def __str__(self) -> str:
        detail = "; ".join(map(str, self.findings)) or self.reason
        return f"{self.probe} ({self.colour}): {self.state}" + (f": {detail}" if detail else "")


def probe_board(probe: Probe, colour: chess.Color) -> chess.Board:
    board = chess.Board(probe.fen)
    return board if colour == chess.WHITE else board.mirror()


def outlook_findings(analysis: EngineAnalysis, outlook: Outlook) -> list[Finding]:
    """E4/E5: in a decided position, a reported score has the side to move's sign.

    "ahead" checks the best line; "behind" every line, since every move loses.
    """
    findings: list[Finding] = []
    lines = analysis.raw_result[:1] if outlook == "ahead" else analysis.raw_result
    for index, line in enumerate(lines):
        mate, cp = line.get("score_mate"), line.get("score_cp")
        if type(mate) is int:
            right, rule, shown = (
                (mate > 0) == (outlook == "ahead") and mate != 0,
                "E5",
                f"mate {mate}",
            )
        elif type(cp) is int:
            right, rule, shown = (cp > 0) == (outlook == "ahead") and cp != 0, "E4", f"cp {cp}"
        else:
            continue
        if not right:
            findings.append(
                Finding(rule, index, f"the side to move is {outlook}, but the score is {shown}")
            )
    return findings


def grounding_findings(board: chess.Board, analysis: EngineAnalysis) -> list[Finding]:
    """E10: every scored, legal line reaches the Analysis Board as itself, cited.

    The board must show each qualifying line, in order, with its moves and
    score, and its citation must name that line's rank, moves and score, tie it
    to this search and replay from the searched position.
    """
    broken = {finding.line for finding in check_analysis(analysis) if finding.rule in ("E2", "E3")}
    qualifying = [
        (index, line)
        for index, line in enumerate(analysis.raw_result)
        if index not in broken
        and line.get("pv")
        and any(line.get(key) is not None for key in ("score_cp", "score_mate"))
    ]
    shown = scored_legal_lines(board, analysis)
    findings = []
    if len(shown) != len(qualifying):
        detail = f"{len(qualifying)} lines qualify, but the board shows {len(shown)}"
        findings.append(Finding("E10", None, detail))
    for (index, line), board_line in zip(qualifying, shown, strict=False):
        pv = tuple(line["pv"])
        score = (line.get("score_cp"), line.get("score_mate"))
        if board_line.uci != pv or (board_line.score_cp, board_line.score_mate) != score:
            findings.append(
                Finding("E10", index, "the board shows other moves or another score for the line")
            )
        citation = board_line.citation
        if (
            citation is None
            or citation.analysis_id != str(analysis.id)
            or citation.root_fen != board.fen()
            or citation.rank != index
            or citation.pv != pv
            or (citation.score_cp, citation.score_mate) != score
            or not citation.replays(board, pv)
        ):
            findings.append(
                Finding("E10", index, "the line's citation does not name and replay this line")
            )
    return findings


def identity_findings(
    config: EngineConfig, analysis: EngineAnalysis, multipv: int
) -> list[Finding]:
    """E1: the result records the engine that ran and the lines that were asked for."""
    executable = executable_signature(config.binary_path)[0]
    with executable.open("rb") as stream:
        digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    findings = []
    if analysis.config.get("engine_version") != digest:
        findings.append(Finding("E1", None, f"engine_version is not {executable}'s digest"))
    if analysis.config.get("multipv") != multipv:
        findings.append(
            Finding("E1", None, f"{multipv} lines were asked for, the config records another")
        )
    return findings


async def run_probe(
    config: EngineConfig, probe: Probe, colour: chess.Color, *, nodes: int = REVIEW_NODES
) -> ProbeResult:
    board = probe_board(probe, colour)
    name = chess.COLOR_NAMES[colour]
    try:
        with unreadable_pvs() as dropped:
            analysis = await StockfishAdapter(config).analyze_position(
                board.fen(), nodes=nodes, multipv=probe.multipv
            )
    except EngineCapabilityError as error:
        return ProbeResult(probe.name, name, "unsupported", reason=str(error))
    findings = [
        *check_analysis(analysis, searched=board),
        *identity_findings(config, analysis, probe.multipv),
        *grounding_findings(board, analysis),
        *(
            Finding("E2", None, f"python-chess dropped an unreadable PV: {report}")
            for report in dropped
        ),
    ]
    if probe.outlook is not None:
        findings += outlook_findings(analysis, probe.outlook)
    missing = unreported(analysis.raw_result)
    if findings:
        return ProbeResult(probe.name, name, "violation", tuple(findings), missing)
    best = analysis.raw_result[0] if analysis.raw_result else {}
    if probe.outlook is not None and all(
        best.get(key) is None for key in ("score_cp", "score_mate")
    ):
        return ProbeResult(probe.name, name, "not reported", (), missing, "no score")
    return ProbeResult(probe.name, name, "pass", (), missing)
