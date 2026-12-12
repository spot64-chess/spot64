"""Verify attack readings against the moves that the player can replay."""

from collections.abc import Callable, Sequence
from dataclasses import replace

import chess

from spot64.explanations.reviewed_attack_lines import (
    Ply,
    castle,
    open_line,
    shelter,
    sheltered_check,
    square,
)
from spot64.explanations.reviewed_proof import IdeaMatch

MINORS = (chess.KNIGHT, chess.BISHOP)
MAJORS = (chess.ROOK, chess.QUEEN)


def _arrival(line: Sequence[Ply], index: int) -> int | None:
    """When did this mover last reach its current square in the displayed line?"""
    origin = line[index].src
    return next((i for i in range(index - 1, -1, -1) if line[i].dst == origin), None)


def _racing_pawns(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    check = line[-1]
    king = check.after.king(not side)
    if (
        check.piece != chess.Piece(chess.PAWN, side)
        or check.victim != chess.PAWN
        or not check.direct_check()
        or king is None
    ):
        return None
    i = _arrival(line, len(line) - 1)
    if i is None or i == 0:
        return None
    run, advance = line[i - 1 : i + 1]
    if run.piece.piece_type != chess.PAWN or run.victim or advance.victim:
        return None
    j = _arrival(line, i - 1)
    if j is None or line[j].victim != chess.PAWN:
        return None
    grab = line[j]
    return IdeaMatch(
        run.index,
        check.index,
        f"{grab.side} takes a pawn with {grab.san} and pushes the same pawn "
        f"on to {square(run.dst)}.",
        f"{check.side} uses that time to advance a pawn to {square(advance.dst)}, "
        f"then takes on {square(check.dst)} with {check.san} to check the king on {square(king)}.",
    )


def _pawn_grab(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    if pressure := _racing_pawns(line, side):
        return pressure
    take, chase, retreat = line[-3:]
    if (
        take.piece.color == side
        or take.victim != chess.PAWN
        or take.piece.piece_type not in MAJORS
        or retreat.src != take.dst
        or not chase.starts_attack(take.dst)
        or retreat.victim
        or retreat.after.is_check()
        or chase.after.is_attacked_by(side, retreat.dst)
    ):
        return None
    answer = f"the {take.name} moves to {square(retreat.dst)}"
    if retreat.attacks(chase.dst):
        answer = f"from {square(retreat.dst)} the {take.name} attacks the {chase.name} in return"
    return IdeaMatch(
        take.index,
        retreat.index,
        f"{take.side}’s {take.name} takes the pawn on {square(take.dst)} with {take.san}.",
        f"{chase.side}’s {chase.name} attacks the {take.name} with {chase.san}, and {answer}.",
    )


def _breach(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    last = line[-1]
    if (
        last.piece != chess.Piece(chess.PAWN, side)
        or last.victim != chess.PAWN
        or last.dst not in shelter(last.before, not side)
        or last.move.promotion
    ):
        return None
    targets = [
        s
        for s in last.after.attacks(last.dst)
        if last.after.piece_type_at(s) in MAJORS and last.attacks(s)
    ]
    if not targets:
        return None
    # Follow the same pawn back to its last advance and the piece that answered it.
    arrival = _arrival(line, len(line) - 1)
    if arrival is None:
        return None
    push, reply = line[arrival : arrival + 2]
    if reply.piece.piece_type == chess.PAWN or not push.attacks(reply.src) or reply.dst == push.dst:
        return None
    target = targets[0]
    target_piece = last.after.piece_at(target)
    assert target_piece is not None
    return IdeaMatch(
        reply.index,
        last.index,
        f"{push.side}’s pawn reaches {square(push.dst)}, attacking the {reply.name} "
        f"on {square(reply.src)} and sending it to {square(reply.dst)}.",
        f"The same pawn then breaks through with {last.san}, taking a pawn beside the king "
        f"and attacking the {chess.piece_name(target_piece.piece_type)} on {square(target)}.",
    )


def _exchange(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 4:
        return None
    attack, reply, take, recapture = line[-4:]
    if (
        attack.piece.color != side
        or attack.piece.piece_type not in MINORS
        or take.src != attack.dst
        or take.victim not in MAJORS
        or not attack.starts_attack(take.dst)
        or reply.src == take.dst
        or reply.dst == take.dst
        or recapture.dst != take.dst
        or recapture.victim != take.piece.piece_type
    ):
        return None
    target = chess.piece_name(take.victim)
    return IdeaMatch(
        attack.index,
        line[-1].index,
        f"{attack.san} puts {attack.side}’s {attack.name} on {square(attack.dst)}, "
        f"where it attacks the {target} on {square(take.dst)}.",
        f"The {target} stays there, so {take.san} trades the {attack.name} for it "
        f"when {recapture.side} takes back.",
    )


def _sacrifice(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 2:
        return None
    take, back = line[-2:]
    if (
        take.piece.color == side
        and take.piece.piece_type in MINORS
        and take.victim == chess.ROOK
        and back.piece.piece_type == chess.PAWN
        and back.dst == take.dst
        and back.victim == take.piece.piece_type
    ):
        return IdeaMatch(
            take.index,
            back.index,
            f"From {square(take.src)}, {take.side}’s {take.name} can reach the rook "
            f"on {square(take.dst)} with {take.san}.",
            f"{back.side} takes back with the pawn from {square(back.src)}, "
            f"so the {take.name} has been traded for a rook.",
        )
    check, escape = line[-2:]
    if (
        check.piece != chess.Piece(chess.QUEEN, side)
        or not check.direct_check()
        or escape.piece.piece_type != chess.KING
        or escape.dst == check.dst
    ):
        return None
    arrival = _arrival(line, len(line) - 2)
    if arrival is None or arrival == 0:
        return None
    loss, entry = line[arrival - 1 : arrival + 1]
    if (
        entry.piece != check.piece
        or entry.dst != loss.dst
        or loss.victim not in MINORS
        or entry.victim != chess.PAWN
        or loss.piece.piece_type != chess.PAWN
    ):
        return None
    return IdeaMatch(
        entry.index,
        escape.index,
        f"{loss.side}’s pawn takes the {chess.piece_name(loss.victim)} on {square(loss.dst)}, "
        f"but {entry.san} lets {entry.side}’s queen take the pawn’s place.",
        f"From there the queen reaches {square(check.dst)} with check ({check.san}), "
        f"sending the king to {square(escape.dst)}.",
    )


def _two_targets(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    attack, reply, take = line[-3:]
    if (
        attack.piece.color != side
        or take.src != attack.dst
        or take.dst == reply.src
        or reply.dst == take.dst
        or take.victim not in MAJORS
        or reply.piece.piece_type not in MAJORS
        or {reply.src, take.dst}.issubset(attack.before.attacks(attack.src))
        or not attack.attacks(take.dst)
        or not attack.attacks(reply.src)
    ):
        return None
    target = chess.piece_name(take.victim)
    return IdeaMatch(
        attack.index,
        line[-1].index,
        f"{attack.san} puts {attack.side}’s {attack.name} on {square(attack.dst)}, "
        f"attacking both the {reply.name} on {square(reply.src)} "
        f"and the {target} on {square(take.dst)}.",
        f"When the {reply.name} moves to {square(reply.dst)}, the {attack.name} "
        f"takes the {target} with {take.san}.",
    )


def _fork_recapture(capture: Ply, following: chess.Board) -> str | None:
    move = following.peek()
    if move.to_square != capture.dst:
        return None
    piece = capture.after.piece_at(move.from_square)
    assert piece is not None
    back = Ply(capture.index + 1, capture.after, following, move, piece)
    name = chess.piece_name(piece.piece_type)
    return f"{back.side}’s {name} takes the {capture.name} back with {back.san}."


def _exposed_king(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    first, reply, last = line[-3:]
    if (
        first.piece.color == side
        and first.direct_check()
        and last.direct_check()
        and reply.piece.piece_type == chess.KING
        and first.dst != last.src
        and chess.square_rank(reply.dst) not in (0, 1, 6, 7)
    ):
        return IdeaMatch(
            reply.index,
            last.index,
            f"{first.side} gives check with the {first.name} ({first.san}), "
            f"sending the king to {square(reply.dst)}.",
            f"The {last.name} can reach the king there too, checking from "
            f"{square(last.dst)} with {last.san}.",
        )
    # Sometimes the apparent attack ends in an exchange of queens.
    if (
        first.piece == chess.Piece(chess.QUEEN, not side)
        and first.direct_check()
        and reply.piece.piece_type == chess.QUEEN
        and reply.dst == first.dst
        and last.dst == reply.dst
        and last.victim == chess.QUEEN
        and not last.after.queens
    ):
        return IdeaMatch(
            first.index,
            last.index,
            f"{first.san} brings {first.side}’s queen to {square(first.dst)} with check.",
            f"{reply.side} can answer by taking the checking queen with {reply.san}, "
            f"so after {last.san} neither side has a queen left to attack with.",
        )
    return None


def _queen_checks(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    first, reply, last = line[-3:]
    if (
        first.piece != chess.Piece(chess.QUEEN, side)
        or not first.direct_check()
        or reply.piece.piece_type != chess.KING
        or last.src != first.dst
        or not last.direct_check()
    ):
        return None
    if chess.square_file(last.dst) == chess.square_file(reply.dst):
        direction = "file"
    elif chess.square_rank(last.dst) == chess.square_rank(reply.dst):
        direction = "rank"
    else:
        direction = "diagonal"
    return IdeaMatch(
        reply.index,
        last.index,
        f"{first.san} brings {first.side}’s queen to {square(first.dst)} with check, "
        f"and the king moves to {square(reply.dst)}.",
        f"{last.san} puts the queen on the same {direction} as the king, "
        f"so it can check again from {square(last.dst)}.",
    )


def _centre(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    capture, recapture, reply = line[-3:]
    if (
        recapture.piece.color != side
        or recapture.dst not in (chess.D4, chess.E4, chess.D5, chess.E5)
        or capture.dst != recapture.dst
        or capture.piece.piece_type != chess.PAWN
        or capture.victim != chess.PAWN
        or recapture.victim != chess.PAWN
        or reply.piece.piece_type == chess.PAWN
        or not recapture.attacks(reply.src)
        or reply.dst == recapture.dst
    ):
        return None
    answer = f"moves to {square(reply.dst)}"
    if reply.victim is not None:
        answer = f"takes the {chess.piece_name(reply.victim)} on {square(reply.dst)}"
    return IdeaMatch(
        recapture.index,
        reply.index,
        f"{recapture.side} uses the pawn exchange to bring the {recapture.name} "
        f"to {square(recapture.dst)} with {recapture.san}.",
        f"From the centre it attacks the {reply.name} on {square(reply.src)}, "
        f"which {answer} in reply.",
    )


_DETECTORS: dict[int, Callable[[Sequence[Ply], bool], IdeaMatch | None]] = {
    2: _pawn_grab,
    6: _breach,
    7: lambda line, side: open_line(line, side, repeated_check=True),
    9: _exchange,
    20: sheltered_check,
    32: _sacrifice,
    37: castle,
    38: _two_targets,
    40: _exposed_king,
    44: lambda line, side: open_line(line, side, repeated_check=False),
    51: _queen_checks,
    52: _centre,
}
GROUPS = frozenset(_DETECTORS)


def find(group: int, boards: Sequence[chess.Board], cp_white: int) -> IdeaMatch | None:
    """Return the observation and the last displayed ply its wording needs."""
    detect = _DETECTORS.get(group)
    if detect is None or not cp_white:
        return None
    line: list[Ply] = []
    displayed = boards[:13]
    for ply, (before, after) in enumerate(zip(displayed, displayed[1:]), 1):
        move = after.peek()
        piece = before.piece_at(move.from_square)
        assert piece is not None
        line.append(Ply(ply, before, after, move, piece))
        lead = detect(line, cp_white > 0)
        if lead:
            next_ply = len(line) + 1
            if group == 38 and next_ply < len(displayed):
                if back := _fork_recapture(line[-1], displayed[next_ply]):
                    return replace(
                        lead,
                        ply=next_ply,
                        consequence=f"{lead.consequence.removesuffix('.')} before {back}",
                    )
            return lead
    return None
