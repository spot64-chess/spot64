# mypy: ignore-errors
"""Tactical events anchored to the decision ply, with the last supporting ply."""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import chess as c

from .tactic_mates import mates

NAMES = {
    int(i): name
    for i, name in re.findall(
        r"^\| T(\d{3}) \| ([^|]+?) \|",
        Path(__file__).with_name("tactical_motifs.md").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
}
bit, bits = c.BB_SQUARES, c.scan_forward
sq, file_of, rank = c.square_name, c.square_file, c.square_rank
VALUE = (0, 1, 3, 3, 5, 9, 100)


def value(board, s):
    return VALUE[board.piece_type_at(s) or 0]


def depth(s, side):
    return rank(s) + 1 if side else 8 - rank(s)


def sliders(b, side):
    return b.occupied_co[side] & (b.bishops | b.rooks | b.queens)


def material(b, side):
    return sum(
        (b.pieces_mask(kind, side).bit_count() - b.pieces_mask(kind, not side).bit_count())
        * VALUE[kind]
        for kind in range(1, 6)
    )


def targets(b, s):
    """Enemy non-pawns under new pressure. Keep king, costlier and loose targets."""
    side = b.color_at(s)
    if side is None:
        return 0
    return sum(
        bit[t]
        for t in bits(b.attacks_mask(s) & b.occupied_co[not side] & ~b.pawns)
        if value(b, t) > value(b, s) or not b.is_attacked_by(not side, t)
    )


def screens(b, side):
    """Attacking slider, first enemy unit, second enemy unit, in that order."""
    for s in bits(sliders(b, side)):
        for t in bits(b.attacks_mask(s) & b.occupied_co[not side]):
            for u in bits(c.ray(s, t) & b.occupied_co[not side] & ~bit[t]):
                if c.between(s, u) & b.occupied == bit[t]:
                    yield s, t, u


def mate_moves(board, maximum=2):
    """Distinct immediate mates on a legal board, capped once enough are found."""
    out = []
    for m in board.legal_moves:
        if board.gives_check(m):
            board.push(m)
            mate = board.is_checkmate()
            board.pop()
            if mate:
                out.append(m)
                if len(out) >= maximum:
                    break
    return out


@dataclass(frozen=True)
class Event:
    number: int
    decision: int
    end: int
    side: bool
    focus: int
    evidence: str
    status: str


class Step:
    def __init__(self, before, move, after):
        self.b, self.m, self.a = before, move, after
        self.side = before.turn
        self.s, self.t = move.from_square, move.to_square
        self.kind = before.piece_type_at(self.s)
        self.ep = before.is_en_passant(move)
        self.victim = self.t ^ 8 if self.ep else self.t
        self.captured = value(before, self.victim)
        self.check = after.is_check()
        self.mate = self.check and after.is_checkmate()
        self.threats = targets(after, self.t) & ~before.attacks_mask(self.s)
        self.focus = bit[self.s] | bit[self.t]
        self.gain = self.captured + (VALUE[move.promotion] - 1 if move.promotion else 0)


class Decision:
    def __init__(self, steps, i, solution):
        self.steps, self.i, self.now = steps, i, steps[i]
        self.solution = solution
        self.prev = steps[i - 1] if i else None
        self.reply = steps[i + 1] if i + 1 < len(steps) else None
        self.follow = steps[i + 2] if i + 2 < len(steps) else None
        self.events = {}

    def add(self, number, evidence, mask=0, length=1, *, exact=False, potential=False):
        # Merge participants of the same rule at a single decision.
        if not (1 <= length <= len(self.steps) - self.i):
            raise ValueError((number, self.i, length))
        prior = self.events.get(number)
        status = "potential" if potential else "observed" if exact else "candidate"
        # A played continuation takes precedence over incidental geometry.
        if prior and (prior.status == "potential") != potential:
            if potential:
                return
            prior = None
        end = self.i + length
        if prior:
            mask |= prior.focus
            end = max(end, prior.end)
            if evidence != prior.evidence:
                evidence = prior.evidence + " / " + evidence
        self.events[number] = Event(
            number, self.i, end, self.now.side, self.now.focus | mask, evidence, status
        )

    def attacks(self):
        x, y, z = self.now, self.reply, self.follow
        b, a, side, s, t = x.b, x.a, x.side, x.s, x.t
        enemy = a.occupied_co[not side]
        defended = a.attackers_mask(not side, t)
        if x.captured:
            defenders = b.attackers_mask(not side, x.victim)
            if self.prev and self.prev.captured and self.prev.t == x.victim:
                choices = {m.from_square for m in b.generate_legal_captures(to_mask=bit[t])}
                if len(choices) > 1:
                    self.add(
                        48, "several legal recapturers", sum(bit[u] for u in choices), exact=True
                    )
            if x.captured >= 3 and not defenders:
                self.add(
                    1,
                    "captured undefended non-pawn",
                    exact=True,
                    potential=self.solution and self.i > 0,
                )
            if defenders and b.attackers_mask(side, t).bit_count() > defenders.bit_count():
                self.add(2, "capture with more attackers than defenders", defenders)
            if y and z and y.victim == z.victim == t and y.captured and z.captured:
                self.add(
                    3,
                    f"three captures on {sq(t)}, balance {x.gain - y.gain + z.gain:+}",
                    length=3,
                    exact=True,
                )
            if (
                self.prev
                and self.prev.captured
                and self.prev.t != t
                and y
                and y.captured
                and y.victim == t
            ):
                if b.is_attacked_by(not side, s) and x.captured < value(b, s):
                    self.add(12, "threatened piece takes material before falling", length=2)
        if x.threats and x.kind != c.KING and not a.is_pinned(side, t):
            fork = targets(a, t)
            if fork.bit_count() >= 2:
                self.add(4, "two valuable or loose targets", fork)
                self.add(5, "same attacker reaches multiple targets", fork)
                if fork & a.kings and fork & a.queens:
                    self.add(6, "king and queen attacked together", fork, exact=True)
                if x.kind == c.PAWN:
                    self.add(7, "pawn attacks two targets", fork, exact=True)
            if not defended:
                self.add(44, "new attack from an unattacked square", x.threats)
                if depth(t, side) < depth(s, side):
                    self.add(45, "retreat creates an attack", x.threats)
            for u in bits(x.threats & ~a.kings):
                exits = a.attacks_mask(u) & ~enemy
                if exits and all(a.is_attacked_by(side, v) for v in bits(exits)):
                    self.add(10, "every geometric destination is attacked", bit[u])
                    if not exits & ~a.attacks_mask(t):
                        self.add(11, "one attacker covers all destinations", bit[u])
        # A quiet change of line can create two distinct mating entries.
        if not x.check and not a.is_check() and x.kind in (c.QUEEN, c.ROOK, c.BISHOP, c.KNIGHT):
            ring = c.BB_KING_ATTACKS[a.king(not side)]
            if (a.attacks_mask(t) & ring).bit_count() >= 2 and (x.threats or z and z.mate):
                probe = a.copy(stack=False)
                probe.push(c.Move.null())
                threats = mate_moves(probe, 8)
                destinations = {m.to_square for m in threats}
                if threats and x.threats:
                    self.add(9, "material threat and mate after a hypothetical pass", x.threats)
                if len(destinations) >= 2:
                    squares = sum(bit[d] for d in destinations)
                    self.add(41, "two distinct mating destinations after a pass", squares)
                    if (squares & ~a.occupied).bit_count() >= 2:
                        self.add(8, "two empty mating entries", squares)
        revealed = 0
        for vacated in [s, x.victim] if x.ep else [s]:
            for r in bits(a.attackers_mask(side, vacated) & sliders(a, side) & ~bit[t]):
                if b.piece_at(r) != a.piece_at(r):
                    continue
                new = a.attacks_mask(r) & enemy & ~a.pawns & ~b.attacks_mask(r)
                if new:
                    revealed |= bit[r] | new
                    self.add(21, f"line from {sq(r)} opens", bit[r] | new, exact=True)
                    if new & a.kings:
                        self.add(22, f"uncovered check from {sq(r)}", bit[r] | new, exact=True)
                        if self.i + 4 < len(self.steps):
                            later = self.steps[self.i + 4]
                            if (
                                z.s == t
                                and z.t == s
                                and z.check
                                and later.s == s
                                and later.a.checkers_mask() & bit[r]
                                and (x.captured or later.captured)
                            ):
                                self.add(
                                    24,
                                    "two discoveries with a checking return and a capture",
                                    bit[r] | later.focus,
                                    5,
                                )
                    if x.threats & ~new:
                        self.add(
                            4,
                            "mover and uncovered slider attack different targets",
                            new | x.threats,
                        )
        if a.checkers_mask().bit_count() >= 2:
            self.add(23, "two simultaneous checkers", a.checkers_mask(), exact=True)
        if x.ep:
            if revealed:
                self.add(
                    72, "en passant opens a slider attack", revealed | bit[x.victim], exact=True
                )
            if b.legal_moves.count() == 1:
                self.add(73, "en passant is the sole legal move", bit[x.victim], exact=True)
        if not x.captured and bit[s] & sliders(b, side):
            facing = b.attacks_mask(s) & b.attackers_mask(not side, s) & sliders(b, not side)
            for r in bits(facing):
                if c.ray(s, r) & bit[t] and a.attacks_mask(t) & bit[r]:
                    self.add(25, "slides along a contested line", bit[r], exact=True)
        for r, front, rear in screens(a, side):
            if r != t and b.attacks_mask(r) & bit[front] and b.piece_at(front) == a.piece_at(front):
                continue
            mask = bit[r] | bit[front] | bit[rear]
            self.add(19, f"{sq(r)} through {sq(front)} to {sq(rear)}", mask, potential=True)
            if value(a, rear) > value(a, front):
                if bit[rear] & a.kings:
                    self.add(13, "new absolute pin", mask, exact=True)
                else:
                    self.add(14, "more valuable target behind screen", mask)
                if any(
                    u != r
                    and v == front
                    and value(a, w) > value(a, front)
                    and not c.ray(r, front) & bit[u]
                    for u, v, w in screens(a, side)
                ):
                    self.add(15, "same unit pinned on two axes", mask)
                if (
                    z
                    and z.captured
                    and bit[front] & b.occupied_co[not side]
                    and b.attacks_mask(front) & bit[z.t]
                ):
                    if y.s != front and z.t != front:
                        self.add(
                            37,
                            "follow-up capture on a square guarded by the pinned piece",
                            mask | bit[z.t],
                            3,
                        )
            elif (
                value(a, front) > value(a, rear)
                and y
                and y.s == front
                and y.a.attacks_mask(r) & bit[rear]
            ):
                if z and z.s == r and z.t == rear and z.captured:
                    self.add(
                        18, f"front target moved and {sq(r)} took {sq(rear)}", mask, 3, exact=True
                    )
                else:
                    self.add(18, "more valuable front target moved away", mask, 2, potential=True)
        # The defender must still be pinned when it would have to reply.
        # Moving the pinning piece itself can release the defender.
        for u in bits(b.attackers_mask(not side, t) & a.attackers_mask(not side, t)):
            if not ((b.pin_mask(not side, u) | a.pin_mask(not side, u)) & bit[t]):
                self.add(
                    16,
                    f"pinned {sq(u)} cannot take on {sq(t)} off its pin line",
                    bit[u] | bit[a.king(not side)],
                    exact=True,
                )
        for u in bits(b.occupied_co[side] & ~b.kings):
            if b.is_pinned(side, u):
                v = t if s == u else u
                if not a.is_pinned(side, v):
                    self.add(17, "absolute pin released", bit[u], exact=True)

    def sequence(self):
        x, y, z, prev = self.now, self.reply, self.follow, self.prev
        b, a, side, s, t = x.b, x.a, x.side, x.s, x.t
        king = a.king(not side)
        ring = c.BB_KING_ATTACKS[king]
        if b.is_check() and x.check:
            self.add(40, "check met with check", b.checkers_mask(), exact=True)
            if any(c.between(r, b.king(side)) & bit[t] for r in b.checkers()):
                self.add(49, "blocking piece gives a cross-check", b.checkers_mask(), exact=True)
        if x.check and b.is_castling(x.m):
            self.add(102, "castling gives check", a.checkers_mask(), exact=True)
        if not y:
            return
        if y.victim == t and y.captured and x.captured and a.legal_moves.count() == 1:
            self.add(47, "only legal reply recaptures", bit[y.s], 2, exact=True)
        if not z:
            return
        finish = bit[z.t]
        if z.captured and z.victim != t:
            if x.captured and b.attacks_mask(x.victim) & bit[z.victim] and y.t != z.victim:
                self.add(26, "captured guard then took its former charge", bit[z.victim], 3)
            if (
                b.attacks_mask(y.s) & bit[z.victim]
                and not y.a.attacks_mask(y.t) & bit[z.victim]
                and y.t != z.victim
                and (y.t == t or x.check)
            ):
                self.add(
                    27, "reply left its former target unguarded by that piece", y.focus | finish, 3
                )
                if b.attacks_mask(y.s) & bit[t] and y.t == t:
                    self.add(29, "recapturer had a second duty", y.focus | finish, 3)
        if y.t == t and y.captured and (z.t == t or z.mate or z.threats & bit[t]):
            if x.check or y.gain > x.gain or z.mate:
                self.add(
                    28,
                    "recapture drew responder onto a follow-up target or mating obstruction",
                    y.focus | finish,
                    3,
                )
        if y.captured and z.captured and z.t == y.t and z.s != s:
            if bit[z.s] & sliders(a, side) and c.between(z.s, z.t) & bit[y.s]:
                self.add(
                    20,
                    "recapture through the attacker's vacated square",
                    y.focus | bit[z.s],
                    3,
                    exact=True,
                )
                self.add(
                    19,
                    "slider recaptures through the former screen",
                    y.focus | bit[z.s],
                    3,
                    exact=True,
                )
        if x.captured and z.s == t and (z.check or z.captured) and bit[t] & sliders(a, side):
            if c.between(s, z.t) & bit[t]:
                self.add(36, "slider continues past the captured blocker", z.focus, 3, exact=True)
        if z.s != t:
            slider = bit[z.s] & sliders(y.a, side)
            crosses = slider and c.between(z.s, z.t) & bit[s]
            forcing = z.check or z.threats or z.captured
            pin = 0
            if not forcing and slider and (z.t == s or crosses):
                # A quiet follow-up can pin an otherwise defended unit.
                k = z.a.king(not side)
                screen = c.between(z.t, k) & z.a.occupied
                if (
                    screen.bit_count() == 1
                    and screen & z.a.occupied_co[not side]
                    and z.a.attacks_mask(z.t) & screen
                ):
                    pin = screen | bit[k]
            if forcing or pin:
                reason = " to create an absolute pin" if pin else ""
                if z.t == s:
                    self.add(
                        34,
                        f"another piece uses the vacated {sq(s)}" + reason,
                        bit[z.s] | pin,
                        3,
                        exact=True,
                    )
                if crosses:
                    self.add(
                        35,
                        "follow-up crosses the vacated square" + reason,
                        z.focus | pin,
                        3,
                        exact=True,
                    )
            if forcing and x.captured and slider and c.between(z.s, z.t) & bit[x.victim]:
                self.add(36, "follow-up crosses the earlier capture square", z.focus, 3, exact=True)
        if z.captured or z.check:
            for guard in bits(sliders(b, not side) & b.attackers_mask(not side, z.t)):
                if c.between(guard, z.t) & bit[t] and y.s != guard and y.a.piece_at(t):
                    self.add(
                        30,
                        "interposed on a defensive line before the follow-up",
                        bit[guard] | finish,
                        3,
                    )
                if x.check and y.s != guard and c.between(guard, z.t) & bit[y.t]:
                    self.add(
                        30,
                        "reply to check obstructs a defensive line",
                        bit[guard] | y.focus | finish,
                        3,
                    )
            if bit[y.s] & sliders(b, not side) and y.t == t:
                for g in bits(sliders(b, not side) & b.attackers_mask(not side, z.t)):
                    if not c.ray(g, z.t) & bit[y.s] and c.between(g, z.t) & bit[t]:
                        self.add(
                            31,
                            "one slider obstructs the other at their crossing",
                            bit[g] | y.focus | finish,
                            3,
                        )
        if y.t != king and bit[y.t] & ring and y.kind != c.KING and z.mate:
            self.add(32, "reply occupies king neighbour before mate", y.focus, 3)
        if (
            z.captured >= 3
            and z.victim != y.t
            and b.attacks_mask(z.victim) & bit[t]
            and y.a.color_at(t) == side
        ):
            if a.is_attacked_by(side, t):
                self.add(
                    33,
                    "protected arrival occupies a possible retreat of the captured piece",
                    finish,
                    3,
                )
        if z.captured and x.t != z.t and (x.check or x.threats) and y.t != z.t and b.is_legal(z.m):
            if b.is_capture(z.m):
                self.add(38, "available capture delayed by a threat", bit[z.t], 3)
                if x.check and prev and prev.captured and prev.t == z.t:
                    self.add(39, "check inserted before a recapture", bit[z.t], 3, exact=True)
        if x.captured and y.t == t and z.captured and z.t == t and (x.check or z.check):
            if z.s != s and b.is_legal(z.m):
                self.add(
                    46,
                    "either attacker could capture first, compare checks after reversing order",
                    z.focus,
                    3,
                )
        if not (x.check or x.captured or x.threats or b.is_check()):
            contact = a.attacks_mask(t) & a.occupied_co[not side]
            forcing = z.check or z.captured >= 3
            others = a.occupied_co[side] & ~bit[t]
            if (not contact or forcing) and not any(
                targets(a, r) & ~targets(b, r) for r in bits(others)
            ):
                if not contact:
                    # A puzzle already supplies tactical context. In a game, even
                    # routine development can meet the no-contact test.
                    self.add(
                        42,
                        "no direct contact or new piece threat, review continuation",
                        finish,
                        3,
                        potential=not (self.solution or forcing),
                    )
                else:
                    self.add(
                        42,
                        "direct contact before forcing move",
                        finish | contact,
                        3,
                        potential=True,
                    )
                if (
                    forcing
                    and x.kind == c.KING
                    and a.occupied.bit_count() <= 10
                    and a.legal_moves.count() <= 3
                ):
                    self.add(43, "quiet king move leaves at most three replies", finish, 3)
        if (
            z.mate
            and rank(king) in (0, 7)
            and rank(z.t) == rank(king)
            and y.t == t
            and y.kind != c.KING
        ):
            if a.attacks_mask(y.s) & bit[z.t] and not y.a.attacks_mask(y.t) & bit[z.t]:
                self.add(100, "back-rank guard drawn away before mate", y.focus | finish, 3)

    def sacrifices(self):
        x, y, z = self.now, self.reply, self.follow
        b, a, side, t = x.b, x.a, x.side, x.t
        k = a.king(not side)
        ring = c.BB_KING_ATTACKS[k]
        accepted = y and y.captured and y.victim == t and y.gain > x.gain and not x.m.promotion
        if accepted:
            self.add(
                50,
                f"offered unit taken, immediate material swing {x.gain - y.gain:+}",
                bit[y.s],
                2,
            )
            if x.kind == c.ROOK and x.captured == 3:
                self.add(51, "rook given for minor piece", bit[y.s], 2, exact=True)
            if x.kind == c.QUEEN:
                self.add(52, "queen taken for less material", bit[y.s], 2)
            if x.captured == 1 and ring & bit[t]:
                self.add(53, "unit given for pawn by king", bit[k], 2)
            if material(b, side) >= y.gain - x.gain and b.is_check():
                self.add(77, "material lead reduced to answer check", bit[y.s], 2)
            if b.is_check() or (self.prev and self.prev.threats & b.queens):
                self.add(82, "material concession under check or attack on queen", bit[y.s], 2)
            if x.captured == 1 and depth(t, side) == 2:
                self.add(71, "piece given for enemy pawn on its seventh", bit[y.s], 2)
        if (
            x.kind == c.BISHOP
            and x.captured == 1
            and depth(t, side) == 7
            and file_of(t) == 7
            and x.check
        ):
            self.add(54, "bishop takes h-pawn with check beside king", bit[k])
            if accepted:
                for j in range(self.i + 2, min(len(self.steps) - 1, self.i + 7), 2):
                    u, v = self.steps[j : j + 2]
                    if (
                        u.kind == c.BISHOP
                        and u.captured == 1
                        and file_of(u.t) == 6
                        and depth(u.t, side) == 7
                        and v.victim == u.t
                        and v.captured
                    ):
                        self.add(55, "both bishops given on h and g files", u.focus, j - self.i + 2)
        if t == (c.F7 if side else c.F2) and (x.check or x.captured):
            self.add(56, "capture or check on f-pawn square", exact=True)
        if x.check:
            if not ring & a.pawns & a.occupied_co[not side]:
                self.add(57, "checked king without adjacent pawn shelter", bit[k])
            if depth(k, side) >= 7:
                if file_of(k) >= 5:
                    self.add(58, "check in kingside castling sector", bit[k])
                if file_of(k) <= 2:
                    self.add(59, "check in queenside castling sector", bit[k])
            if y and z and y.kind == c.KING and z.check and depth(y.t, side) < depth(k, side):
                self.add(60, "king driven forward into another check", y.focus, 3)
            if b.has_castling_rights(not side) and y and y.kind == c.KING:
                self.add(61, "king reply forfeits castling rights", y.focus, 2, exact=True)
        if x.kind != c.PAWN:
            return
        if depth(t, side) >= 6:
            self.add(62, "pawn reaches sixth rank or beyond", exact=True)
            if y and z and y.t == t and y.captured and (z.check or z.captured >= 3):
                adjacent = sum(
                    c.BB_FILES[f] for f in range(max(0, file_of(t) - 1), min(8, file_of(t) + 2))
                )
                if not any(
                    depth(p, side) > depth(t, side)
                    for p in bits(adjacent & a.pawns & a.occupied_co[not side])
                ):
                    self.add(64, "passed pawn taken before forcing follow-up", y.focus | z.focus, 3)
        if y and z and y.t == t and y.captured and y.kind == z.kind == c.PAWN and z.s != t:
            if depth(z.t, side) >= 5 and not c.BB_FILES[file_of(z.t)] & z.a.occupied_co[not side]:
                self.add(63, "pawn offer followed by another pawn on a clear file", z.focus, 3)
        if x.m.promotion:
            if x.check:
                self.add(65, "promotion with check", exact=True)
            if x.captured:
                self.add(66, "capture on promotion", exact=True)
            if x.m.promotion != c.QUEEN:
                self.add(
                    {c.KNIGHT: 67, c.ROOK: 68, c.BISHOP: 69}[x.m.promotion],
                    "underpromotion",
                    exact=True,
                )
            for j in range(self.i + 1, min(self.i + 6, len(self.steps)), 2):
                if self.steps[j].m.promotion:
                    self.add(
                        70,
                        "both sides promote within six plies",
                        self.steps[j].focus,
                        j - self.i + 1,
                        exact=True,
                    )
                    break

    def defence(self):
        x, y, z, prev = self.now, self.reply, self.follow, self.prev
        b, a, side, s, t = x.b, x.a, x.side, x.s, x.t
        k = b.king(side)
        if b.is_check():
            self.add(
                74,
                "only legal response to check" if b.legal_moves.count() == 1 else "check evasion",
                b.checkers_mask(),
            )
            if any(c.between(u, k) & bit[t] for u in b.checkers()):
                self.add(75, "blocked a checking line", b.checkers_mask(), exact=True)
            if b.checkers_mask() & bit[x.victim]:
                self.add(78, "checking piece captured", b.checkers_mask(), exact=True)
        if (
            prev
            and prev.threats
            and (
                a.color_at(prev.t) != prev.side
                or not prev.threats & a.occupied_co[side] & a.attacks_mask(prev.t)
            )
        ):
            self.add(74, "answers a direct threat from the last move", prev.threats)
        if prev and prev.threats and x.threats and not x.captured and not prev.threats & bit[s]:
            self.add(76, "counterthreat while another unit is attacked", prev.threats | x.threats)
        if (
            x.kind not in (c.PAWN, c.KING)
            and b.is_attacked_by(not side, s)
            and not a.is_attacked_by(not side, t)
        ):
            if prev and prev.threats & bit[s]:
                self.add(79, "newly attacked unit escapes to an unattacked square", bit[prev.t])
        if x.kind == c.PAWN and depth(k, side) == 1 and bit[s] & c.BB_KING_ATTACKS[k]:
            if (
                not a.is_attacked_by(not side, s)
                and file_of(k) not in (3, 4)
                and (b.rooks | b.queens) & b.occupied_co[not side]
            ):
                if all(
                    b.color_at(u) == side or b.is_attacked_by(not side, u)
                    for u in bits(c.BB_KING_ATTACKS[k])
                    if rank(u) != rank(k)
                ):
                    self.add(80, "pawn opens a previously absent forward king exit", bit[k])
        if prev and prev.check and prev.gain < value(b, prev.t) and x.victim != prev.t:
            if any(b.generate_legal_captures(to_mask=bit[prev.t])):
                self.add(81, "declined legal capture of a checking piece", bit[prev.t])
        if x.captured >= 3 and y and y.captured and y.t == t and x.captured == y.captured:
            if b.is_check() or (prev and prev.threats):
                self.add(83, "equal exchange under threat", y.focus, 2)
        if (
            x.captured
            and y
            and (
                y.mate
                or z
                and y.check
                and self.i + 3 < len(self.steps)
                and self.steps[self.i + 3].mate
            )
        ):
            self.add(
                84, "capture followed by opponent's mating sequence", y.focus, 2 if y.mate else 4
            )
        if y and y.captured and not y.check and y.a.is_stalemate():
            self.add(85, "reply by capture leaves stalemate", y.focus, 2, exact=True)
        if not x.check and a.is_stalemate():
            self.add(86, "no legal reply outside check", bit[a.king(not side)], exact=True)

    def endings(self):
        x, y, z = self.now, self.reply, self.follow
        b, a, side, s, t = x.b, x.a, x.side, x.s, x.t
        if a.occupied.bit_count() > 12:
            return
        k, enemy = a.king(side), a.king(not side)
        if (
            not (x.captured or x.check)
            and a.occupied.bit_count() <= 8
            and a.legal_moves.count() in (1, 2)
        ):
            self.add(90, "one or two legal moves outside check, compare a pass", bit[enemy])
            if not b.is_check():
                probe = a.copy(stack=False)
                probe.push(c.Move.null())
                if probe.legal_moves.count() in (1, 2):
                    self.add(
                        91,
                        "both turns have one or two moves, compare outcomes",
                        bit[k] | bit[enemy],
                    )
        if x.kind == c.KING:
            if self.i + 4 < len(self.steps):
                third = self.steps[self.i + 4]
                if (
                    z.kind == third.kind == c.KING
                    and third.t == s
                    and third.a.board_fen() == b.board_fen()
                ):
                    self.add(
                        92,
                        "king returns in three moves with turn reversed",
                        bit[t] | bit[z.t],
                        5,
                        exact=True,
                    )
            if a.pawns and c.square_distance(k, enemy) == 2 and c.square_distance(s, enemy) > 2:
                self.add(93, "king approaches to deny a route between the kings", bit[enemy])
            if a.occupied == a.pawns | a.kings and file_of(s) != file_of(t) and rank(s) != rank(t):
                close = 0
                for p in bits(a.pawns):
                    goal = c.square(file_of(p), 7 if a.color_at(p) else 0)
                    if c.square_distance(s, goal) > c.square_distance(t, goal):
                        close |= bit[p]
                if close & a.occupied_co[side] and close & a.occupied_co[not side]:
                    self.add(94, "diagonal king step approaches both promotion squares", close)
        if x.kind == c.ROOK:
            if (
                x.check
                and rank(t) == rank(enemy)
                and abs(file_of(t) - file_of(enemy)) >= 3
                and a.pawns
            ):
                self.add(95, "distant lateral rook check in reduced material", bit[enemy])
            if (
                b.is_check()
                and 75 in self.events
                and any(
                    depth(p, side) == 7 and c.square_distance(p, k) <= 2
                    for p in bits(a.pawns & a.occupied_co[side])
                )
            ):
                self.add(96, "rook interposes near king sheltering a seventh-rank pawn", bit[k])
        if x.captured and y and z and y.captured and y.t == t and (z.m.promotion or z.mate):
            if b.occupied.bit_count() <= 10 and not b.queens and material(b, side) >= 2:
                self.add(
                    97,
                    "exchange in reduced material opens immediate promotion or mate",
                    y.focus | z.focus,
                    3,
                )

    def finishes(self):
        x = self.now
        if not x.mate:
            return
        for n, focus, evidence in mates(x.a):
            self.add(n, evidence, focus, exact=True)
        king = x.a.king(not x.side)
        self.add(101, "checkmate closes the net on the supplied line", bit[king], exact=True)
        if 114 in self.events and self.i >= 4:
            first, _, offer, reply = self.steps[self.i - 4 : self.i]
            if (
                first.kind == c.KNIGHT
                and first.check
                and offer.kind == c.QUEEN
                and offer.check
                and reply.victim == offer.t
                and reply.captured == 9
                and x.s == first.t
                and first.a.checkers_mask() & ~bit[first.t]
            ):
                return (
                    98,
                    self.i - 4,
                    first.focus | offer.focus | reply.focus | x.focus,
                    "knight discovery, queen offer, smothered mate",
                )
        if x.kind in (c.BISHOP, c.KNIGHT) and self.i >= 2:
            for j in range(self.i - 1, max(0, self.i - 6), -2):
                if self.steps[j].captured == 9 and self.steps[j - 1].kind == c.KNIGHT:
                    if self.steps[j - 1].b.attacks_mask(self.steps[j].s) & bit[self.steps[j - 1].s]:
                        return (
                            99,
                            j - 1,
                            self.steps[j - 1].focus | self.steps[j].focus | x.focus,
                            "knight moves, queen taken, minor piece mates",
                        )


def classify(boards, *, solution=False, include_potential=False):
    """Boards are independent snapshots: the setup position, then one after each move."""
    steps = [Step(before, after.peek(), after) for before, after in zip(boards, boards[1:])]
    repetitions = defaultdict(list)
    for i, board in enumerate(boards):
        key = (
            board.board_fen(),
            board.turn,
            board.castling_rights,
            board.ep_square if board.has_legal_en_passant() else None,
        )
        seen = repetitions[key]
        seen.append(i)
        if len(seen) >= 3:
            x = steps[i - 1]
            yield Event(
                89, i - 1, i, x.side, x.focus, f"same position at plies {seen[-3:]}", "observed"
            )
            for start in (seen[-3], seen[-3] + 1):
                moves = steps[start:i:2]
                if len(moves) >= 3 and all(m.check for m in moves):
                    yield Event(
                        87,
                        start,
                        i,
                        moves[0].side,
                        moves[0].focus,
                        "repeated position with continuous checks",
                        "candidate",
                    )
                elif len(moves) >= 3 and all(m.threats and not m.check for m in moves):
                    yield Event(
                        88,
                        start,
                        i,
                        moves[0].side,
                        moves[0].focus,
                        "repetition with repeated attacks on pieces",
                        "candidate",
                    )
    for i, step in enumerate(steps):
        d = Decision(steps, i, solution)
        d.attacks()
        d.sequence()
        d.sacrifices()
        d.defence()
        d.endings()
        combination = d.finishes()
        if combination:
            n, start, focus, text = combination
            yield Event(n, start, i + 1, step.side, focus, text, "candidate")
        for event in d.events.values():
            if include_potential or event.status != "potential":
                yield event
