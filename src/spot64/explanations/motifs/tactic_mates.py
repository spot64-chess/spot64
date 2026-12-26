# mypy: ignore-errors
"""King confinement on a terminal board. Yield (catalogue number, squares, evidence)."""

import chess as c

bit = c.BB_SQUARES
bits = c.scan_forward
file_of, rank_of = c.square_file, c.square_rank


def same_line(a, b):
    return file_of(a) == file_of(b) or rank_of(a) == rank_of(b)


def mates(b):
    if not b.is_checkmate():
        return
    side = not b.turn
    king = b.king(b.turn)
    ring = c.BB_KING_ATTACKS[king]
    own = b.occupied_co[side]
    blocked = ring & b.occupied_co[b.turn]
    corner = bit[king] & c.BB_CORNERS
    edge = bit[king] & (c.BB_RANK_1 | c.BB_RANK_8 | c.BB_FILE_A | c.BB_FILE_H)
    for s in b.checkers():
        checker = b.piece_type_at(s)
        focus = bit[king] | bit[s]
        guards = b.attackers_mask(side, s)
        near = bool(ring & bit[s])
        straight = same_line(king, s)
        # Removing the king reveals slider control through the king's original square.
        escapes = ring & ~blocked & ~bit[s]
        covers = {
            t: sum(
                bit[e]
                for e in bits(escapes)
                if b.attackers_mask(side, e, b.occupied ^ bit[king]) & bit[t]
            )
            for t in bits(own & ~bit[s])
        }
        helpers = sum(bit[t] for t, mask in covers.items() if mask)
        if checker == c.PAWN:
            yield 128, focus, "pawn gives mate"
        if checker in (c.QUEEN, c.ROOK) and straight:
            back = c.BB_RANK_1 if b.turn else c.BB_RANK_8
            if (
                back & bit[s]
                and back & bit[king]
                and ring & ~back & blocked
                and not escapes & ~back
            ):
                yield 103, focus | blocked, "king confined to its home rank by its own units"
            if edge and not corner and blocked:
                for n in bits(helpers & b.knights):
                    if (
                        covers[n].bit_count() == 2
                        and c.square_distance(n, king) == 3
                        and same_line(n, king)
                    ):
                        yield (
                            104,
                            focus | bit[n] | blocked,
                            "knight seals two flights along the edge",
                        )
            # A protected enemy unit can also occupy a flight. Checkmate
            # already establishes that neither flanking piece can be taken.
            axis = 1 if file_of(s) == file_of(king) else 8
            if 0 <= king - axis < king + axis < 64:
                pair = bit[king - axis] | bit[king + axis]
                if ring & b.occupied & pair == pair:
                    yield (
                        123,
                        focus | pair,
                        "two occupied flights flank the king across the checking line",
                    )
        if checker == c.ROOK:
            for n in bits(own & b.knights):
                if guards & bit[n] and corner and near and b.attacks_mask(n) & ring & ~bit[s]:
                    yield 105, focus | bit[n], "knight protects the rook and covers a corner exit"
                pawns = b.attackers_mask(side, n) & b.pawns
                if near and guards & bit[n] and pawns and blocked & b.pawns and ring & bit[n]:
                    yield (
                        106,
                        focus | bit[n] | pawns,
                        "pawn protects knight, knight protects mating rook",
                    )
                if near and guards & ~bit[n] and covers[n] and c.between(king, n) == bit[s]:
                    yield (
                        107,
                        focus | bit[n] | guards,
                        "supported rook between king and knight covering two flights",
                    )
            if helpers & b.bishops:
                rook_flights = sum(
                    bit[e]
                    for e in bits(escapes)
                    if b.attackers_mask(side, e, b.occupied ^ bit[king]) & bit[s]
                )
                for bishop in bits(helpers & b.bishops):
                    flights = covers[bishop] & ~rook_flights
                    if flights:
                        yield (
                            109,
                            focus | bit[bishop] | flights,
                            "bishop covers a flight outside the mating rook's reach",
                        )
            if guards & b.bishops and near:
                yield 111, focus | (guards & b.bishops), "bishop protects adjacent mating rook"
            for r in bits(helpers & b.rooks):
                if (
                    near
                    and c.square_distance(r, s) == 1
                    and c.square_distance(r, king) == 1
                    and same_line(r, s)
                ):
                    yield 112, focus | bit[r], "two connected rooks and king in a two-by-two area"
        # The queen and rook occupy opposite corners of a 3x3 box.
        # Either one may check. The other must contribute to the mate.
        if checker in (c.ROOK, c.QUEEN) and c.square_distance(s, king) <= 2:
            partners = b.queens if checker == c.ROOK else b.rooks
            for partner in bits(partners & (helpers | guards)):
                if (
                    abs(file_of(s) - file_of(partner)) == 2
                    and abs(rank_of(s) - rank_of(partner)) == 2
                    and c.square_distance(partner, king) <= 2
                ):
                    yield (
                        124,
                        focus | bit[partner],
                        "rook and queen confine the king in a three-by-three box",
                    )
        if checker in (c.ROOK, c.QUEEN) and edge and straight and not blocked:
            for r in bits(helpers & (b.rooks | b.queens)):
                if (rank_of(s) == rank_of(king) and abs(rank_of(r) - rank_of(king)) == 1) or (
                    file_of(s) == file_of(king) and abs(file_of(r) - file_of(king)) == 1
                ):
                    if covers[r].bit_count() >= 2:
                        yield 113, focus | bit[r], "heavy piece fences the adjacent rank or file"
        if checker == c.KNIGHT:
            if blocked == ring:
                yield (
                    114,
                    focus | blocked,
                    "all on-board neighbours occupied by the king's own units",
                )
            if corner and helpers & (b.rooks | b.queens):
                yield (
                    108,
                    focus | (helpers & (b.rooks | b.queens)),
                    "knight mates corner king with heavy piece covering exits",
                )
            if helpers & b.bishops and blocked:
                yield (
                    115,
                    focus | (helpers & b.bishops),
                    "bishop and friendly obstructions deny knight-check exits",
                )
            if helpers & b.knights:
                yield 118, focus | (helpers & b.knights), "second knight covers an exit"
        if checker == c.BISHOP:
            if helpers & b.rooks:
                yield 110, focus | (helpers & b.rooks), "rook denies flight from bishop check"
            if helpers & b.queens:
                yield 120, focus | (helpers & b.queens), "queen denies flight from bishop check"
            slope = (file_of(king) - file_of(s)) * (rank_of(king) - rank_of(s))
            for t in bits(helpers & b.bishops):
                for e in bits(covers[t]):
                    if same_line(t, e) or not blocked:
                        continue
                    other = (file_of(e) - file_of(t)) * (rank_of(e) - rank_of(t))
                    if other * slope < 0:
                        yield 116, focus | bit[t], "bishops confine on crossing diagonals"
                    elif (
                        abs(
                            (file_of(t) - file_of(king))
                            - (1 if slope > 0 else -1) * (rank_of(t) - rank_of(king))
                        )
                        == 1
                    ):
                        yield 117, focus | bit[t], "bishops confine on adjacent parallel diagonals"
        if checker in (c.BISHOP, c.KNIGHT):
            team = (helpers | bit[s]) & (b.knights | b.bishops)
            if (team & b.bishops).bit_count() >= 2 and team & b.knights:
                yield 119, focus | team, "two bishops and a knight participate"
        if checker == c.QUEEN and near and guards:
            remaining = (
                ring
                & ~bit[s]
                & ~(c.BB_DIAG_ATTACKS[s][0] | c.BB_RANK_ATTACKS[s][0] | c.BB_FILE_ATTACKS[s][0])
            )
            if remaining.bit_count() == 2 and remaining & blocked == remaining:
                if straight:
                    yield (
                        122,
                        focus | remaining,
                        "straight queen contact with both rear diagonals blocked",
                    )
                else:
                    yield (
                        121,
                        focus | remaining,
                        "diagonal queen contact with both remaining exits blocked",
                    )
            for p in bits(guards & b.pawns):
                depth = rank_of(s) if side else 7 - rank_of(s)
                if depth == 6 and file_of(s) in (0, 7) and file_of(p) in (1, 6):
                    yield 126, focus | bit[p], "pawn supports queen on outer file at seventh rank"
                if depth == 6 and file_of(s) in (1, 6) and file_of(p) in (2, 5):
                    yield 127, focus | bit[p], "pawn supports queen on knight file at seventh rank"
        if checker in (c.QUEEN, c.ROOK) and near and not straight:
            for r in bits(own & b.rooks & ring):
                if same_line(r, s) and c.square_distance(r, s) == 2:
                    yield (
                        125,
                        focus | bit[r],
                        "king forms triangle with queen and rook two squares apart",
                    )
