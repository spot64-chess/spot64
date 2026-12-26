# mypy: ignore-errors
"""Observable board patterns for positional_motifs.md. Never assigns a score."""

import re
from dataclasses import dataclass
from pathlib import Path

import chess as c

NAMES = {
    int(i): name
    for i, name in re.findall(
        r"^\| (\d+) \| ([^|]+?) \|",
        Path(__file__).with_name("positional_motifs.md").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
}
bits = c.scan_forward
bit = c.BB_SQUARES
files = c.BB_FILES
ranks = c.BB_RANKS
file_of = c.square_file
rank_of = c.square_rank
LIGHT, DARK = c.BB_LIGHT_SQUARES, c.BB_DARK_SQUARES
NEIGHBOURS = [(files[f - 1] if f else 0) | (files[f + 1] if f < 7 else 0) for f in range(8)]
WINGS = (files[0] | files[1] | files[2], files[5] | files[6] | files[7])
CENTRE = c.BB_D4 | c.BB_E4 | c.BB_D5 | c.BB_E5
LONG = c.BB_DIAG_ATTACKS[c.A1][0] | c.BB_DIAG_ATTACKS[c.H1][0] | bit[c.A1] | bit[c.H1]


def wings(mask):
    return bool(mask & WINGS[0] and mask & WINGS[1])


def advance(mask, side):
    return mask << 8 & c.BB_ALL if side else mask >> 8


def names(mask):
    return " ".join(map(c.square_name, bits(mask)))


def relative(s, side):
    return 1 + rank_of(s) if side else 8 - rank_of(s)


def ahead(s, side):
    return c.BB_ALL << (8 * (rank_of(s) + 1)) & c.BB_ALL if side else (1 << (8 * rank_of(s))) - 1


def is_passer(board, s, side):
    f = file_of(s)
    blockers = files[f] | (NEIGHBOURS[f] & board.occupied_co[not side])
    return not (board.pawns & blockers & ahead(s, side))


def key_squares(p, side):
    offset = 1 if relative(p, side) >= 5 else 2
    row = rank_of(p) + (offset if side else -offset)
    return (NEIGHBOURS[file_of(p)] | files[file_of(p)]) & ranks[row]


def promotion_plies(b, p, side):
    """Unopposed pushes on a clear file, including an initial double step."""
    steps = 8 - relative(p, side) - (relative(p, side) == 2)
    return steps * 2 - (b.turn == side)


def slider_reach(b, s, blocker):
    occ = b.occupied & ~bit[blocker]
    reach = 0
    if bit[s] & (b.queens | b.bishops):
        reach |= c.BB_DIAG_ATTACKS[s][occ & c.BB_DIAG_MASKS[s]]
    if bit[s] & (b.queens | b.rooks):
        reach |= c.BB_FILE_ATTACKS[s][occ & c.BB_FILE_MASKS[s]]
        reach |= c.BB_RANK_ATTACKS[s][occ & c.BB_RANK_MASKS[s]]
    return reach


@dataclass(frozen=True)
class Hit:
    number: int
    side: bool  # side whose possible advantage is under review
    focus: int  # squares identifying this instance
    evidence: str


class View:
    """Build direct attacks once. Pinned pieces still exert geometric control."""

    def __init__(self, board):
        self.b = board
        self.attack = [0] * 64
        self.sources = [0] * 64
        self.control = [0, 0]
        self.pawns = [board.pawns & occ for occ in board.occupied_co]
        self.passed = [0, 0]
        self.pair = [False, False]
        self.material = []
        self.pawn_control = [0, 0]
        self.pawn_future = [0, 0]
        self.isolated = [0, 0]
        self.doubled = [0, 0]
        self.islands = [0, 0]
        self.open_files = [f for f in files if not f & board.pawns]
        for side, occ in enumerate(board.occupied_co):
            bishops = board.bishops & occ
            self.pair[side] = bool(bishops & LIGHT and bishops & DARK)
            self.material.append(
                tuple(
                    (occ & kind).bit_count()
                    for kind in (
                        board.pawns,
                        board.knights,
                        board.bishops,
                        board.rooks,
                        board.queens,
                    )
                )
            )
            for s in bits(occ):
                reach = self.attack[s] = board.attacks_mask(s)
                self.control[side] |= reach
                for t in bits(reach):
                    self.sources[t] |= bit[s]
            for s in bits(self.pawns[side]):
                f = file_of(s)
                self.pawn_control[side] |= self.attack[s]
                self.pawn_future[side] |= NEIGHBOURS[f] & ahead(s, side)
                if not NEIGHBOURS[f] & self.pawns[side]:
                    self.isolated[side] |= bit[s]
                if files[f] & self.pawns[side] & ~bit[s]:
                    self.doubled[side] |= bit[s]
                if is_passer(board, s, side):
                    self.passed[side] |= bit[s]
            occupied = [bool(f & self.pawns[side]) for f in files]
            self.islands[side] = sum(
                v and (not i or not occupied[i - 1]) for i, v in enumerate(occupied)
            )
        self.free = [
            self.attack[s] & ~board.occupied_co[side] & ~self.control[not side]
            if (side := board.color_at(s)) is not None
            else 0
            for s in range(64)
        ]
        self.men = board.occupied & ~(board.pawns | board.kings)
        self.space = [0, 0]
        self.mobile = [0, 0]
        self.breaks = [0, 0]
        self.developed = [0, 0]
        for side, occ in enumerate(board.occupied_co):
            for p in bits(self.pawns[side]):
                self.space[side] |= ahead(p, not side) & files[file_of(p)]
                push = advance(bit[p], side) & ~board.occupied
                if push and c.BB_PAWN_ATTACKS[side][c.lsb(push)] & self.pawns[not side]:
                    self.breaks[side] |= bit[p]
            self.space[side] &= ~(ranks[0] | ranks[7] | ranks[1] | ranks[6])
            self.mobile[side] = sum(self.free[s].bit_count() for s in bits(occ & self.men))
            self.developed[side] = occ & (board.knights | board.bishops) & ~ranks[0 if side else 7]

    def core(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        pawns = self.pawns[side]
        step = 8 if side else -8
        if self.pair[side] and not self.pair[not side]:
            yield Hit(1, side, own & b.bishops, "bishops on both colours")
        for p in bits(self.pawns[not side]):
            s = p - step
            if bit[s] & own & b.knights:
                status = "passed" if self.passed[not side] & bit[p] else "ordinary"
                yield Hit(9, side, bit[p] | bit[s], f"blocks {status} pawn {c.square_name(p)}")
        seventh = own & b.rooks & ranks[6 if side else 1]
        for r in bits(seventh):
            reach = self.attack[r]
            targets = names(reach & opp)
            exits = names(reach & self.attack[b.king(not side)])
            entries = names(reach & ~b.occupied & ranks[rank_of(r)] & self.control_without(side, r))
            yield Hit(
                16,
                side,
                bit[r],
                f"targets [{targets}] king ring [{exits}] shared entries [{entries}]",
            )
        if seventh.bit_count() >= 2:
            yield Hit(17, side, seventh, "rooks on enemy second rank")
        for f in range(1, 6):
            left, right = pawns & files[f], pawns & files[f + 1]
            if left.bit_count() != 1 or right != left << 1 or pawns & (files[f - 1] | files[f + 2]):
                continue
            pair = left | right
            if relative(c.lsb(left), side) < 3:
                continue
            clear = (pair << 8 if side else pair >> 8) & ~b.occupied
            attacked = pair & self.control[not side]
            detail = f"attacked [{names(attacked)}] clear steps [{names(clear)}]"
            # The weak side of this motif is the opponent of the pawn owner.
            if attacked:
                yield Hit(46, not side, pair, detail)
            if clear:
                yield Hit(47, side, pair, detail)
        ours, theirs = self.material[side], self.material[not side]
        if (
            ours[0] + 1 == theirs[0]
            and ours[3:] == theirs[3:]
            and sum(ours[1:3]) == sum(theirs[1:3])
        ):
            balance = "same pieces" if ours[1:] == theirs[1:] else "different minor pieces"
            yield Hit(111, side, 0, f"pawns {ours[0]} vs {theirs[0]}, {balance}")

    def control_without(self, side, excluded):
        mask = 0
        for s in bits(self.b.occupied_co[side] & ~bit[excluded]):
            mask |= self.attack[s]
        return mask

    def hits(self):
        for side in c.COLORS:
            yield from self.core(side)
            yield from self.pieces(side)
            yield from self.rooks(side)
            yield from self.squares(side)
            yield from self.structure(side)
            yield from self.restriction(side)
            yield from self.coordination(side)
            yield from self.safety(side)
            yield from self.tempo(side)
            yield from self.endings(side)

    def pieces(self, side):
        b, a = self.b, self.attack
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        men = b.queens | b.rooks | b.bishops | b.knights
        bad = 0
        for s in bits(opp & b.bishops):
            colour = DARK if bit[s] & DARK else LIGHT
            if (self.pawns[not side] & colour).bit_count() >= 3 and self.free[s].bit_count() <= 2:
                bad |= bit[s]
        for s in bits(own & b.bishops):
            colour = DARK if bit[s] & DARK else LIGHT
            if bad and self.free[s].bit_count() >= 5:
                yield Hit(
                    2,
                    side,
                    bit[s] | bad,
                    "5+ free bishop squares vs at most 2 and 3+ own pawns on its colour",
                )
            if wings(a[s] & ~own):
                for n in bits(opp & b.knights):
                    if self.free[n].bit_count() <= 1:
                        yield Hit(
                            4,
                            side,
                            bit[s] | bit[n],
                            "bishop reaches both wings vs restricted knight",
                        )
                if wings(a[s] & b.occupied):
                    yield Hit(5, side, bit[s], "contacts on both wings")
            if not opp & b.bishops & colour:
                if bit[s] & LONG and (a[s] & LONG & colour).bit_count() >= 3:
                    yield Hit(
                        11, side, bit[s], "3+ long diagonal contacts, no matching enemy bishop"
                    )
                if relative(s, side) == 2 and file_of(s) in (1, 6):
                    yield Hit(12, side, bit[s], "fianchetto square, no matching enemy bishop")
        locked = advance(self.pawns[side], side) & self.pawns[not side]
        for n in bits(own & b.knights):
            for s in bits(bad):
                colour = DARK if bit[s] & DARK else LIGHT
                if a[n] & colour & self.pawns[not side]:
                    yield Hit(
                        3,
                        side,
                        bit[n] | bit[s],
                        "knight attacks pawn on restricted bishop's colour",
                    )
            if locked.bit_count() >= 3 and self.free[n].bit_count() >= 3 and opp & b.bishops:
                yield Hit(6, side, bit[n], "3+ locked pawn pairs and 3+ free knight squares")
            if 4 <= relative(n, side) <= 6 and bit[n] & self.pawn_control[side]:
                if not bit[n] & self.pawn_future[not side]:
                    yield Hit(
                        7, side, bit[n], "pawn support, no opposing pawn can advance to attack"
                    )
                elif a[n] & opp & (men | b.kings):
                    yield Hit(8, side, bit[n], "pawn challenge possible, hits enemy piece")
            if bit[n] & CENTRE:
                yield Hit(10, side, bit[n], "central four squares")
        for q in bits(own & b.queens & ~self.control[not side]):
            if (a[q] & opp).bit_count() >= 2 and self.free[q].bit_count() >= 6:
                yield Hit(13, side, bit[q], "unattacked queen, 2+ targets and 6+ free squares")
        if own & men and opp & men:

            def least(s):
                return self.free[s].bit_count(), relative(s, side), file_of(s)

            worst = min(bits(own & men), key=least)
            other = min(bits(opp & men), key=least)
            if self.free[worst].bit_count() >= self.free[other].bit_count() + 3:
                yield Hit(14, side, bit[worst] | bit[other], "minimum free reach ahead by 3+")
        for s in bits(opp & men & self.control[side]):
            if not self.free[s]:
                yield Hit(15, side, bit[s], "attacked piece with no free square")

    def rooks(self, side):
        b, a = self.b, self.attack
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        king = b.king(not side)
        for r in bits(own & b.rooks):
            rank, file = ranks[rank_of(r)], files[file_of(r)]
            depth = relative(r, side)
            if depth == 8:
                yield Hit(18, side, bit[r], "enemy back rank")
            if not file & self.pawns[side] and (a[r] & file).bit_count() >= 3:
                if not file & b.pawns:
                    yield Hit(19, side, bit[r], "rook reaches 3+ squares on open file")
                    if len(self.open_files) == 1 and not file & b.rooks & opp:
                        yield Hit(23, side, bit[r], "only open file, no opposing rook on it")
                else:
                    yield Hit(20, side, bit[r], "rook reaches 3+ squares on half-open file")
            for t in bits(a[r] & own & b.rooks):
                if t > r and file & bit[t]:
                    yield Hit(21, side, bit[r] | bit[t], "connected rooks on same file")
            for t in bits(a[r] & own & b.queens):
                yield Hit(30, side, bit[r] | bit[t], "queen and rook connected on rank or file")
            for t in bits(a[r] & file & b.pawns):
                owner = b.color_at(t)
                if bit[t] & ahead(r, owner):
                    if bit[t] & self.passed[owner]:
                        yield Hit(
                            24,
                            side,
                            bit[r] | bit[t],
                            "behind " + ("own" if owner == side else "enemy") + " passer",
                        )
                    if owner != side:
                        yield Hit(28, side, bit[r] | bit[t], "attacking pawn from behind")
            barrier = a[r] | bit[r]
            if b.occupied.bit_count() <= 12 and (
                (
                    file & barrier == file
                    and abs(file_of(king) - file_of(r)) == 1
                    and file_of(r) in range(1, 7)
                )
                or (
                    rank & barrier == rank
                    and abs(rank_of(king) - rank_of(r)) == 1
                    and 1 < depth < 8
                )
            ):
                yield Hit(
                    25, side, bit[r], "unbroken rank or file next to king in reduced material"
                )
            if self.free[r].bit_count() >= 7:
                for t in bits(opp & b.rooks):
                    if self.free[t].bit_count() <= 2:
                        yield Hit(26, side, bit[r] | bit[t], "7+ free rook squares vs at most 2")
            if depth in (3, 4):
                lateral = a[r] & rank & ~own
                if lateral.bit_count() >= 3:
                    yield Hit(
                        27, side, bit[r], f"third or fourth rank, lateral reach [{names(lateral)}]"
                    )
            for t in bits(a[r] & ~b.occupied & ahead(32 if side else 24, side)):
                partners = self.sources[t] & own & ~(b.pawns | b.kings | bit[r])
                if partners:
                    yield Hit(
                        29,
                        side,
                        bit[r] | bit[t],
                        f"shared entry {c.square_name(t)} with {names(partners)}",
                    )
        for middle in bits(own & (b.queens | b.rooks)):
            for axis in (files[file_of(middle)], ranks[rank_of(middle)]):
                line = bit[middle] | (a[middle] & axis & own & (b.queens | b.rooks))
                if line.bit_count() == 3 and (line & b.rooks).bit_count() == 2:
                    yield Hit(22, side, line, "two rooks and queen connected in line")

    def squares(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        controlled = self.control[side]
        holes = (
            controlled
            & ~b.occupied
            & ~self.pawn_future[not side]
            & ahead(24 if side else 32, side)
            & (ranks[4] | ranks[5] if side else ranks[2] | ranks[3])
        )
        for s in bits(holes & self.pawn_control[side]):
            yield Hit(31, side, bit[s], "pawn-supported hole beyond enemy pawn challenge")
        for number, colour in ((32, DARK), (33, LIGHT)):
            group = holes & colour
            if group.bit_count() >= 3:
                yield Hit(number, side, group, "3+ controlled holes on one colour")
        for s in bits(holes & ~self.control[not side]):
            if (self.sources[s] & own & ~(b.pawns | b.kings)).bit_count() >= 2:
                yield Hit(34, side, bit[s], "2+ pieces reach an uncontested hole")
        centre = CENTRE & controlled & ~self.control[not side]
        if centre.bit_count() >= 2:
            yield Hit(35, side, centre, "exclusive control of 2+ centre squares")
        ring = self.attack[b.king(not side)] & controlled
        if ring.bit_count() >= 3:
            yield Hit(36, side, ring, "3+ squares around opposing king")
        for t in bits(self.passed[0] | self.passed[1]):
            end = files[file_of(t)] & ranks[7 if b.color_at(t) else 0]
            if end & controlled:
                yield Hit(37, side, bit[t] | end, "control of passer's promotion square")
        for s in bits(opp & b.knights & ranks[7 if side else 0]):
            if file_of(s) in (1, 6):
                target = self.attack[s] & controlled & ~b.occupied & (files[2] | files[5])
                if target:
                    yield Hit(38, side, bit[s] | target, "controls c or f development square")
        weak = self.isolated[not side] | self.doubled[not side]
        for t in bits(advance(weak, not side) & controlled):
            yield Hit(39, side, bit[t], "controls stop square of isolated or doubled pawn")
        for t in bits(own & (CENTRE | self.passed[side])):
            if (self.sources[t] & own).bit_count() >= 3 and (
                self.sources[t] & opp
            ).bit_count() <= 1:
                yield Hit(
                    40,
                    side,
                    bit[t],
                    "central unit or passer defended 3+ times against at most one attack",
                )

    def structure(self, side):
        b = self.b
        own, enemy = self.pawns[side], self.pawns[not side]
        passed = self.passed[side]
        control = self.pawn_control[side]
        if own and enemy and self.islands[side] < self.islands[not side]:
            yield Hit(41, side, 0, f"pawn islands {self.islands[side]} vs {self.islands[not side]}")
        defects = self.doubled[side] | self.isolated[side]
        if (
            own
            and defects.bit_count() + 2
            <= (self.doubled[not side] | self.isolated[not side]).bit_count()
        ):
            yield Hit(42, side, 0, "2+ fewer isolated or doubled pawns")
        for p in bits(self.isolated[side]):
            yield Hit(43, not side, bit[p], "isolated enemy pawn")
            if file_of(p) == 3 and 3 <= relative(p, side) <= 5:
                yield Hit(48, side, bit[p], "isolated d-pawn on third to fifth")
        for f in files:
            if self.doubled[side] & f:
                yield Hit(45, not side, self.doubled[side] & f, "enemy pawns doubled")
        for p in bits(own):
            adj = NEIGHBOURS[file_of(p)] & own
            front = advance(bit[p], side)
            if adj and not adj & ~ahead(p, side) and front & self.pawn_control[not side]:
                yield Hit(
                    44, not side, bit[p], "lags all adjacent pawns, advance under pawn attack"
                )
            if not bit[p] & control and self.attack[p] & own:
                if bit[p] & self.control[not side]:
                    yield Hit(58, not side, bit[p], "attacked chain base")
                if any(self.attack[t] & own for t in bits(self.attack[p] & own)):
                    yield Hit(57, side, bit[p], "three-pawn diagonal chain from this base")
            if bit[p] & defects and front & enemy and not self.attack[p] & b.occupied_co[not side]:
                yield Hit(59, not side, bit[p], "isolated or doubled, locked, no capture")
            if (
                relative(p, side) >= 5
                and self.attack[p] & enemy
                and adj
                and not ahead(p, side) & files[file_of(p)] & b.occupied
            ):
                yield Hit(60, side, bit[p], "advanced lever with adjacent pawn and open path")
        for p in bits(passed):
            if bit[p] & control:
                yield Hit(49, side, bit[p], "passed and pawn-supported")
            if file_of(p) in (0, 1, 6, 7) and not enemy & (
                NEIGHBOURS[file_of(p)] | files[file_of(p)]
            ):
                if enemy & (WINGS[1] if file_of(p) < 2 else WINGS[0]):
                    yield Hit(50, side, bit[p], "flank passer remote from opposing pawns")
            if file_of(p) < 7:
                for t in bits(passed & files[file_of(p) + 1]):
                    if abs(rank_of(t) - rank_of(p)) <= 1:
                        yield Hit(51, side, bit[p] | bit[t], "adjacent passers within one rank")
            if relative(p, side) >= 6:
                yield Hit(52, side, bit[p], "passed on sixth or seventh")
            block = advance(bit[p], side) & b.occupied_co[not side]
            if block:
                yield Hit(53, not side, bit[p] | block, "enemy passer directly blocked")
        for wing in WINGS:
            here, there = own & wing, enemy & wing
            if here.bit_count() > there.bit_count() and here.bit_count() >= 2:
                if advance(here, side) & ~b.occupied:
                    yield Hit(54, side, here, "wing majority with clear step")
                else:
                    yield Hit(65, not side, here, "wing majority with no clear step")
                if bit[b.king(not side)] & (WINGS[0] | WINGS[1]) & ~wing:
                    yield Hit(55, side, here, "majority opposite enemy king")
            if (
                here.bit_count() == there.bit_count() >= 2
                and not here & self.doubled[side]
                and there & self.doubled[not side]
            ):
                yield Hit(56, side, here | there, "equal wing count vs doubled pawns")

    def restriction(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        for number, zone in ((61, files[3] | files[4]), (62, WINGS[1]), (63, WINGS[0])):
            if (self.space[side] & zone).bit_count() >= (
                self.space[not side] & zone
            ).bit_count() + 2:
                yield Hit(
                    number, side, own & b.pawns & zone, "2+ more squares behind pawns in sector"
                )
        bind = (files[2] | files[4]) & ranks[3 if side else 4]
        if (
            bind & self.pawns[side] == bind
            and not files[3] & self.pawns[side]
            and not files[2] & self.pawns[not side]
            and files[3] & self.pawns[not side]
        ):
            yield Hit(64, side, bind, "c and e pawns restrain d break after c-for-d structure")
        for p in bits(self.breaks[not side]):
            t = p - (8 if side else -8)
            if (self.sources[t] & own).bit_count() > (self.sources[t] & opp).bit_count():
                yield Hit(
                    66, side, bit[p], f"outnumbers defenders on break square {c.square_name(t)}"
                )
        for s in bits(opp & (b.knights | b.bishops)):
            if self.attack[s] & ~opp and not self.free[s]:
                yield Hit(67, side, bit[s], "all non-friendly destinations under observation")
        screened = set()
        for s in bits(opp & (b.bishops | b.rooks | b.queens)):
            for t in bits(self.attack[s] & opp & self.men):
                beyond = c.ray(s, t) & ~c.between(s, t) & ~bit[s] & ~bit[t]
                beyond &= b.attacks_mask(s) ^ slider_reach(b, s, t)
                if beyond.bit_count() >= 3 and bit[s] | bit[t] not in screened:
                    screened.add(bit[s] | bit[t])
                    yield Hit(68, side, bit[s] | bit[t], f"{c.square_name(t)} screens 3+ squares")
        home = (ranks[7] | ranks[6]) if side else (ranks[0] | ranks[1])
        if (
            (opp & self.men).bit_count() >= 3
            and not opp & ~home
            and own & self.men & ~self.home(side)
        ):
            yield Hit(69, side, opp & self.men, "opposing army entirely on first two ranks")
        if (
            self.mobile[side] >= self.mobile[not side] + 10
            and self.material[side][1:] == self.material[not side][1:]
        ):
            yield Hit(
                70,
                side,
                0,
                f"free piece destinations {self.mobile[side]} vs {self.mobile[not side]}",
            )

    @staticmethod
    def home(side):
        return ranks[0] | ranks[1] if side else ranks[7] | ranks[6]

    def coordination(self, side):
        b, a = self.b, self.attack
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        ours, theirs = own & self.men, opp & self.men
        duties = {}
        for t in bits(opp & self.control[side] & ~b.kings):
            attackers, defenders = self.sources[t] & own, self.sources[t] & opp
            if (attackers & self.men).bit_count() >= 2:
                yield Hit(72, side, bit[t], f"converging pieces {names(attackers & self.men)}")
            if defenders.bit_count() == 1 and defenders & self.men:
                duties[defenders] = duties.get(defenders, 0) | bit[t]
        for unit, targets in duties.items():
            if targets.bit_count() >= 2:
                yield Hit(
                    75,
                    side,
                    unit | targets,
                    f"sole defender {names(unit)} of multiple attacked units",
                )
            for t in bits(targets & theirs):
                if unit < bit[t] and duties.get(bit[t], 0) & unit:
                    yield Hit(77, side, unit | bit[t], "mutual sole defenders, both attacked")
        if len(duties) >= 2:
            yield Hit(76, side, sum(duties), "2+ pieces each solely defending an attacked unit")
        for s in bits(ours):
            mutual = a[s] & self.sources[s] & ours
            for t in bits(mutual):
                if t > s:
                    yield Hit(71, side, bit[s] | bit[t], "mutual direct defence")
            if bit[s] & b.bishops:
                for q in bits(a[s] & own & b.queens):
                    yield Hit(73, side, bit[s] | bit[q], "connected bishop and queen")
            if not bit[s] & b.knights:
                for t in bits(a[s] & b.occupied):
                    for u in bits(slider_reach(b, s, t) & ~a[s] & opp & (self.men | b.kings)):
                        yield Hit(
                            74,
                            side,
                            bit[s] | bit[t] | bit[u],
                            f"{c.square_name(s)} through {c.square_name(t)} to {c.square_name(u)}",
                        )
        for zone in WINGS:
            if (ours & zone).bit_count() >= (theirs & zone).bit_count() + 3:
                yield Hit(78, side, ours & zone, "3+ extra pieces on wing")
        if wings(theirs) and not any(a[s] & theirs for s in bits(theirs)):
            yield Hit(80, side, theirs, "pieces on both wings without direct mutual contacts")
        transfer = sum(bit[s] for s in bits(ours) if wings(self.free[s]))
        if transfer.bit_count() >= 2 and not any(wings(self.free[t]) for t in bits(theirs)):
            yield Hit(79, side, transfer, "2+ pieces with free reach to both wings vs none")

    def safety(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        k, enemy = b.king(side), b.king(not side)
        ring = self.attack[enemy]
        shelter = (self.attack[k] & self.pawns[side]).bit_count()
        exposed = (ring & self.pawns[not side]).bit_count()
        attackers = sum(bit[s] for s in bits(own & self.men) if self.attack[s] & ring)
        defenders = sum(bit[s] for s in bits(opp & self.men) if self.attack[s] & ring)
        if not own & self.men:
            return
        if shelter >= exposed + 2 and opp & self.men:
            yield Hit(
                81, side, bit[k] | bit[enemy], f"adjacent shelter pawns {shelter} vs {exposed}"
            )
        if not exposed and attackers.bit_count() >= 2:
            yield Hit(
                82, side, bit[enemy], f"no adjacent pawn shelter, attackers {names(attackers)}"
            )
        file = files[file_of(enemy)]
        if not file & b.pawns and file & own & (b.rooks | b.queens):
            yield Hit(
                83,
                side,
                bit[enemy] | (file & own & (b.rooks | b.queens)),
                "heavy piece on open king file",
            )
        for s in bits(own & (b.bishops | b.queens) & c.BB_DIAG_ATTACKS[enemy][0]):
            if c.square_distance(s, enemy) >= 2 and not c.between(s, enemy) & b.occupied:
                yield Hit(84, side, bit[s] | bit[enemy], "direct diagonal check from distance")
        for colour in (DARK, LIGHT):
            if (
                attackers & colour & b.bishops
                and not opp & colour & b.bishops
                and (ring & colour & self.control[side]).bit_count() >= 2
            ):
                yield Hit(
                    85,
                    side,
                    bit[enemy] | (attackers & colour & b.bishops),
                    "unopposed bishop and 2+ king-ring contacts of its colour",
                )
        if attackers and not self.free[enemy]:
            yield Hit(
                86,
                side,
                bit[enemy],
                f"no free king step, occupied [{names(ring & opp)}] "
                f"attacked [{names(ring & self.control[side])}]",
            )
        if attackers.bit_count() >= defenders.bit_count() + 2:
            yield Hit(
                87,
                side,
                attackers,
                f"2+ extra pieces reaching king ring, defenders [{names(defenders)}]",
            )
        if relative(enemy, side) == 8 and not self.free[enemy] & ~ranks[rank_of(enemy)]:
            heavy = own & (b.rooks | b.queens)
            if any(self.attack[s] & ranks[rank_of(enemy)] & ~own for s in bits(heavy)):
                yield Hit(
                    88,
                    side,
                    bit[enemy],
                    "no forward king exit and enemy heavy piece reaches back rank",
                )
        for rook in bits(b.clean_castling_rights() & opp):
            dest = c.square(6 if file_of(rook) > file_of(enemy) else 2, rank_of(enemy))
            path = bit[enemy] | c.between(enemy, dest) | bit[dest]
            if path & self.control[side]:
                yield Hit(
                    89,
                    side,
                    bit[rook] | bit[enemy],
                    f"castling path attacked [{names(path & self.control[side])}]",
                )
        for p in bits(own & b.pawns):
            if relative(p, side) >= 6 and self.attack[p] & ring:
                yield Hit(90, side, bit[p], "advanced pawn controls an enemy king neighbour")

    def tempo(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        developed = self.developed[side]
        lead = developed.bit_count() - self.developed[not side].bit_count()
        opening = b.fullmove_number <= 15 and (b.bishops | b.knights).bit_count() >= 6
        if opening and lead >= 2:
            yield Hit(91, side, developed, f"developed minors ahead by {lead}")
        active = sum(bit[s] for s in bits(developed) if self.attack[s] & CENTRE)
        if active.bit_count() >= 3 and not any(
            self.attack[t] & CENTRE for t in bits(self.developed[not side])
        ):
            yield Hit(93, side, active, "3+ developed minors reaching centre vs none")
        if opening and lead > 0 and len(b.move_stack) >= 3 and b.turn == side:
            before, after = b.move_stack[-3], b.peek()
            if (
                before.to_square == after.from_square
                and after.to_square == before.from_square
                and bit[after.to_square] & self.men
            ):
                yield Hit(
                    94,
                    side,
                    bit[after.to_square],
                    "opponent immediately returned a piece while behind in development",
                )
        breaks = self.breaks[side]
        if (
            breaks & (files[3] | files[4])
            and lead > 0
            and relative(b.king(not side), not side) == 1
            and file_of(b.king(not side)) in (3, 4)
        ):
            yield Hit(
                95, side, breaks, "central pawn lever, development lead and opposing king central"
            )
        for p in bits(breaks):
            yield Hit(96, side, bit[p], "clear single push creates pawn contact")
        if wings(breaks):
            yield Hit(100, side, breaks, "pawn levers available on both wings")
        threats = opp & (b.rooks | b.queens | b.kings) & self.control[side]
        if b.turn != side and threats & b.kings:
            yield Hit(92, side, b.checkers_mask(), "check in the current position")
        if threats and self.control[not side] & own & (b.queens | b.rooks):
            yield Hit(
                97, side, threats, "attacks heavy piece or king while own heavy piece attacked"
            )
        if (
            not self.breaks[not side]
            and self.mobile[not side] <= 3
            and self.mobile[side] >= 12
            and not own & self.control[not side]
        ):
            yield Hit(
                98,
                side,
                0,
                "opponent has no lever, no attacks and at most 3 free piece destinations",
            )
        if b.move_stack and b.turn != side:
            s = b.peek().to_square
            targets = self.attack[s] & threats
            if targets and not bit[s] & self.control[not side]:
                yield Hit(
                    99,
                    side,
                    bit[s] | targets,
                    "last mover lands unattacked, hits king or heavy piece",
                )

    def endings(self, side):
        b = self.b
        own, opp = b.occupied_co[side], b.occupied_co[not side]
        k, enemy = b.king(side), b.king(not side)
        reduced = self.men.bit_count() <= 4 and not b.queens
        plain = not self.men and b.pawns
        ours, theirs = self.material[side], self.material[not side]
        if reduced and relative(k, side) >= 4 and self.attack[k] & b.pawns:
            yield Hit(101, side, bit[k], "advanced king touching a pawn")
        if plain:
            if (
                c.square_distance(k, enemy) == 2
                and c.ray(k, enemy)
                and not c.between(k, enemy) & b.occupied
                and b.turn != side
            ):
                yield Hit(
                    102,
                    side,
                    bit[k] | bit[enemy],
                    "direct or diagonal opposition, opponent to move",
                )
            for p in bits(self.passed[side] & ~(files[0] | files[7])):
                if relative(p, side) <= 6:
                    key = key_squares(p, side)
                    if key & (self.free[k] | bit[k]):
                        yield Hit(
                            103,
                            side,
                            bit[k] | bit[p],
                            f"king on or next to key square [{names(key)}]",
                        )

            def race(colour):
                times = []
                for p in bits(self.passed[colour]):
                    if not files[file_of(p)] & ahead(p, colour) & b.occupied:
                        times.append(promotion_plies(b, p, colour))
                return min(times, default=0)

            first, second = race(side), race(not side)
            if first and second and first < second:
                yield Hit(
                    104,
                    side,
                    self.passed[side] | self.passed[not side],
                    f"clear lanes, earliest promotion plies {first} vs {second}",
                )
            for p in bits(self.pawns[side] & ranks[1 if side else 6]):
                if not b.occupied & (advance(bit[p], side) | advance(advance(bit[p], side), side)):
                    yield Hit(105, side, bit[p], "one-step and two-step pawn pushes clear")
        if reduced and b.turn != side and not b.is_check() and self.free[enemy].bit_count() <= 1:
            if 0 < b.legal_moves.count() <= 2:
                yield Hit(
                    106, side, bit[enemy], "opponent has one or two legal moves outside check"
                )
        targets = self.pawns[not side] & self.control[side]
        if wings(targets):
            yield Hit(107, side, targets, "attacked pawns on both wings")
        if targets and not wings(targets) and wings(self.pawns[not side]) and reduced:
            if any(wings(self.free[s]) for s in bits(own & self.men)):
                yield Hit(
                    108,
                    side,
                    targets,
                    "one wing attacked, piece can reach both, other wing has pawn",
                )
        for s in bits(own & self.men):
            for t in bits(self.attack[s] & opp & b.pieces_mask(b.piece_type_at(s), not side)):
                if self.sources[t] & opp and self.passed[side]:
                    yield Hit(
                        109, side, bit[s] | bit[t], "like-piece exchange contact with own passer"
                    )
        if b.move_stack and b.turn != side and not b.queens and b.halfmove_clock == 0:
            previous = b.copy(stack=1)
            previous.pop()
            if previous.queens:
                yield Hit(110, side, bit[b.peek().to_square], "last queen removed")
        minors = ours[1] + ours[2] - theirs[1] - theirs[2]
        if ours[4] == theirs[4] and abs(ours[0] - theirs[0]) <= 2:
            if ours[3] + 1 == theirs[3] and minors == 1:
                yield Hit(112, side, 0, "one rook fewer and one minor extra, pawn gap at most two")
            if ours[3] == theirs[3] and minors == -1:
                yield Hit(113, side, 0, "one minor fewer, pawn gap at most two")
        bishops = b.bishops
        if (
            ours[2] == theirs[2] == 1
            and bishops & LIGHT
            and bishops & DARK
            and self.attack[c.lsb(own & bishops)] & self.attack[enemy]
        ):
            yield Hit(114, side, bishops, "opposite bishops, own bishop reaches king ring")
        if reduced and own & b.pawns and not self.breaks[not side] and not self.passed[not side]:
            weights = (1, 3, 3, 5, 9)
            if (
                sum((x - y) * w for x, y, w in zip(ours, theirs, weights)) <= -2
                and not advance(self.pawns[not side], not side) & ~b.occupied
            ):
                yield Hit(
                    115,
                    side,
                    bit[k],
                    "material deficit, opponent lacks passer and clear pawn step",
                )
