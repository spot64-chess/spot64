"""Verify a coaching idea on the same branch the player will replay."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from spot64.explanations import (
    reviewed_activity,
    reviewed_attack,
    reviewed_defence,
    reviewed_structure,
    reviewed_tactics,
)
from spot64.explanations.sentence_evidence import SentenceProof
from spot64.explanations.weak_squares import WeakSquare, find_weak_square


@dataclass(frozen=True)
class MoveIdea:
    observation: str | tuple[str, ...]
    consequence: str
    line: tuple[str, ...]
    observation_ply: int | None
    recapture: str | None = None

    def observation_proofs(self) -> tuple[SentenceProof, ...]:
        parts = (self.observation,) if isinstance(self.observation, str) else self.observation
        return tuple(SentenceProof(part, self.observation_ply) for part in parts)

    def consequence_proofs(self) -> tuple[SentenceProof, ...]:
        if self.recapture is None:
            return (SentenceProof(self.consequence, len(self.line)),)
        return (
            SentenceProof(self.consequence, len(self.line) - 1),
            SentenceProof(self.recapture, len(self.line)),
        )

    def explanation(self) -> str:
        return " ".join(
            proof.text for proof in (*self.observation_proofs(), *self.consequence_proofs())
        )


_FINDERS = {
    group: module.find
    for module in (reviewed_activity, reviewed_attack, reviewed_defence, reviewed_structure)
    for group in module.GROUPS
}


def idea_for_group(
    board: chess.Board, line: Sequence[str], group: int | None, cp_white: int
) -> MoveIdea | WeakSquare | None:
    if group is None or abs(cp_white) < 50 or not line:
        return None
    # Replay the entire displayed branch to reject an illegal tail. Only the
    # first twelve plies can support the short explanation shown to the player.
    replay = board.copy()
    boards = [replay.copy()]
    for index, uci in enumerate(line):
        if replay.is_game_over():
            return None
        move = replay.parse_uci(uci)
        if not move:
            raise ValueError("Null move in a principal variation")
        replay.push(move)
        if index < 12:
            boards.append(replay.copy())
    if group == 25:
        return find_weak_square(board.fen(), line, group, cp_white)
    finder = _FINDERS.get(group)
    match = finder(group, boards, cp_white) if finder else None
    # When the group's own reading finds nothing, a recurring tactic may still
    # be visible in the same displayed moves.
    match = match or reviewed_tactics.find(group, boards, cp_white)
    if match is None:
        return None
    if not 0 <= match.observation_ply <= match.ply < len(boards) or not match.ply:
        raise ValueError("Coaching evidence must end on a displayed move")
    return MoveIdea(
        match.observation,
        match.consequence,
        tuple(line[: match.ply]),
        match.observation_ply,
        match.recapture,
    )
