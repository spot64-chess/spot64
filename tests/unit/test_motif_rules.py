"""The motif rules find on real positions exactly what the original rules found.

`tests/fixtures/coach/findings.json` was recorded with the original rules before they moved into
Spot64: 699 positions from the 120 games of `real_games.pgn` and `fresh80_real_games.pgn`, five
from each game and the one before its last six half-moves. Each entry starts three half-moves
earlier, because a few rules read the last moves, and holds the positional motifs on the board and
the tactical motifs in the moves played next. A deliberate change to a rule updates its entries.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import chess
import pytest

from spot64.explanations.motifs import motif_rules, tactic_rules
from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF

FINDINGS = Path(__file__).parents[1] / "fixtures/coach/findings.json"


def _digest(evidence: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(evidence).encode()).hexdigest()[:16]


def _board(entry: dict[str, Any]) -> chess.Board:
    board = chess.Board(entry["fen"])
    for uci in entry["before"].split():
        board.push_uci(uci)
    return board


def test_the_table_of_common_motifs_matches_the_recorded_positions() -> None:
    entries: list[dict[str, Any]] = json.loads(FINDINGS.read_text(encoding="utf-8"))
    sides = Counter(
        int(side[:-1])
        for entry in entries
        for side in {motif.split()[0] for motif in entry["motifs"]}
    )
    assert SIDES_WITH_MOTIF == sides


def _side(white: bool) -> str:
    return "w" if white else "b"


@pytest.fixture(scope="module")
def recorded() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads(FINDINGS.read_text(encoding="utf-8"))
    assert len(entries) == 699
    return entries


def test_every_motif_has_a_name() -> None:
    assert list(motif_rules.NAMES) == list(range(1, 116))
    assert list(tactic_rules.NAMES) == list(range(1, 129))
    assert motif_rules.NAMES[7] == "Permanent knight outpost"
    assert tactic_rules.NAMES[94] == "Réti manoeuvre"


def test_positional_motifs_match_the_original(recorded: list[dict[str, Any]]) -> None:
    for entry in recorded:
        hits = list(motif_rules.View(_board(entry)).hits())
        found = [f"{h.number}{_side(h.side)} {motif_rules.names(h.focus)}" for h in hits]
        assert found == entry["motifs"], entry["fen"]
        assert _digest(h.evidence for h in hits) == entry["motif_evidence"], entry["fen"]


def test_tactical_motifs_match_the_original(recorded: list[dict[str, Any]]) -> None:
    for entry in recorded:
        boards = [_board(entry).copy(stack=False)]
        for uci in entry["line"].split():
            board = boards[-1].copy()
            board.push_uci(uci)
            boards.append(board)
        events = list(tactic_rules.classify(boards))
        found = [
            f"{e.number}{_side(e.side)} {e.decision}-{e.end} {e.status} "
            f"{motif_rules.names(e.focus)}"
            for e in events
        ]
        assert found == entry["tactics"], entry["fen"]
        assert _digest(e.evidence for e in events) == entry["tactic_evidence"], entry["fen"]
