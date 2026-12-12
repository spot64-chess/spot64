from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

import chess
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim

from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.evidence.composer import allowed_mate_line, hanging_piece_proof
from spot64.learning.evidence.models import Evidence
from spot64.learning.evidence.support import validated_motif_line


class ExplanationTemplateError(ValueError):
    """Raised when a diagnosis cannot be rendered from a grounded template.

    A missing template for a taxonomy code, missing evidence, or a required
    payload field that the evidence composer failed to populate is a defect
    to surface loudly, never a reason to render a generic fallback sentence.
    """


_AFTER_MOVE_FIELDS = frozenset({"threat_move", "incoming_threat"})
# Render-time key, never stored: the UCI moves the lesson's retry accepts.
ACCEPTED_MOVES_FIELD = "accepted_moves"


def _piece_name(symbol: str) -> str:
    return chess.piece_name(chess.Piece.from_symbol(symbol).piece_type)


def _field(payload: Mapping[str, Any], field: str, code: str) -> Any:
    value = payload.get(field)
    if value is None:
        raise ExplanationTemplateError(
            f"Evidence for taxonomy code {code!r} is missing required field {field!r}"
        )
    return value


def _move(payload: Mapping[str, Any], field: str, code: str) -> str:
    """A stored move in the notation players read.

    The composer stores engine moves as UCI. ``threat_move`` and
    ``incoming_threat`` are replies, so they are read on the position after
    the played move; the others on the position before it. A move that does
    not parse there (older evidence written in SAN) is shown as stored.
    """
    move = _field(payload, field, code)
    fen = payload.get("after_fen" if field in _AFTER_MOVE_FIELDS else "before_fen")
    if not isinstance(move, str) or not isinstance(fen, str):
        return str(move)
    try:
        board = chess.Board(fen)
        parsed = chess.Move.from_uci(move)
    except ValueError:
        return move
    return board.san(parsed) if parsed in board.legal_moves else move


# The single engine moves a template names, as the composer stores them (UCI).
_STORED_MOVE_FIELDS = ("best_move", "threat_move", "pinning_move", "incoming_threat")


def name_stored_moves(text: str, payloads: Iterable[Mapping[str, Any]]) -> str:
    """Show the evidence's stored UCI moves in ``text`` in algebraic notation.

    Lessons saved before the templates named moves in algebraic notation keep
    their text, so it can still read "c2c3" for Kxc3. Each stored move that
    appears in the text as a whole word is shown as its SAN on the position it
    belongs to. Moves that do not replay there, and all other words, stay as
    they are.
    """
    for payload in payloads:
        for field in _STORED_MOVE_FIELDS:
            move = payload.get(field)
            if not isinstance(move, str) or move not in text:
                continue
            name = _move(payload, field, "")
            if name != move:
                text = re.sub(rf"(?<![\w-]){re.escape(move)}(?![\w-])", name, text)
    return text


def better_move_sentences(
    payload: Mapping[str, Any], board: chess.Board | None = None
) -> tuple[tuple[str, str], ...]:
    """Each "better move" sentence the evidence can ground, with its UCI move.

    The deep mate-source search comes first, then the stored fast line. Only a
    legal move from the position before the played move, other than the
    played move, is named. Saved-replay checks use this list to recognise the
    sentence; the renderer also gates it on the retry's accepted moves.
    ``board`` replaces the stored ``before_fen`` when the caller has the
    verified position.
    """
    fen = board.fen() if board is not None else payload.get("before_fen")
    if not isinstance(fen, str):
        return ()
    candidates: list[object] = []
    deep = payload.get("mate_source_multipv")
    if isinstance(deep, list) and deep and isinstance(deep[0], Mapping):
        deep_line = deep[0].get("pv")
        if isinstance(deep_line, list) and deep_line:
            candidates.append(deep_line[0])
    fast = payload.get("fast_line")
    if isinstance(fast, list) and fast:
        candidates.append(fast[0])
    try:
        board = chess.Board(fen)
        played = board.parse_san(str(payload.get("played_move")))
    except ValueError:
        return ()
    sentences: list[tuple[str, str]] = []
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        try:
            move = chess.Move.from_uci(candidate)
        except ValueError:
            continue
        if move in board.legal_moves and move != played:
            sentences.append((candidate, f" A better move was {board.san(move)}."))
    return tuple(sentences)


def _better_move_sentence(payload: Mapping[str, Any]) -> str:
    """Name the engine's first move from the position before the played move.

    A move is named only if the lesson's retry accepts it (``accepted_moves``,
    UCI, from the deep source search): the fast line can disagree with it.
    Without accepted moves, or for an illegal or played move, no move is named.
    """
    accepted = payload.get(ACCEPTED_MOVES_FIELD)
    if not isinstance(accepted, (list, tuple, frozenset, set)):
        return ""
    for candidate, sentence in better_move_sentences(payload):
        if candidate in accepted:
            return sentence
    return ""


def _target_list_description(targets: Sequence[Mapping[str, Any]]) -> str:
    return ", ".join(f"{_piece_name(target['piece'])} on {target['square']}" for target in targets)


HANGING_PIECE_ADVICE = "Before moving, check what can be taken."


def _hanging_piece_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    square = _field(payload, "hanging_square", code)
    piece = _piece_name(_field(payload, "hanging_piece", code))
    line = _field(payload, "proving_line", code)
    fen = _field(payload, "after_fen", code)
    if not isinstance(line, list) or not all(isinstance(move, str) for move in line):
        raise ExplanationTemplateError("Hanging-piece claim has no legal proving line")
    try:
        board = chess.Board(fen)
    except ValueError as error:
        raise ExplanationTemplateError("Hanging-piece claim has no valid position") from error
    proof = hanging_piece_proof(board, not board.turn, line)
    if (
        proof is None
        or proof["hanging_square"] != square
        or proof["hanging_piece"] != payload["hanging_piece"]
    ):
        raise ExplanationTemplateError("The engine line does not win the named hanging piece")
    return (
        f"After {played_move}, your opponent can take your {piece} on {square} "
        f"and come out ahead after the captures.{_better_move_sentence(payload)} "
        f"{HANGING_PIECE_ADVICE}"
    )


def _missed_check_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    best_move = _move(payload, "best_move", code)
    return (
        f"You played {played_move}. Look for {best_move} instead: it gives check "
        "and your opponent has to answer it."
    )


def _missed_capture_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    best_move = _move(payload, "best_move", code)
    captured_square = _field(payload, "captured_square", code)
    captured_piece = _piece_name(_field(payload, "captured_piece", code))
    return (
        f"Instead of {played_move}, {best_move} captures the {captured_piece} on {captured_square}."
    )


def _missed_direct_threat_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    threat_move = _move(payload, "threat_move", code)
    threatened_square = _field(payload, "threatened_square", code)
    threatened_piece = _piece_name(_field(payload, "threatened_piece", code))
    return (
        f"After {played_move}, your opponent can play {threat_move} "
        f"to capture your {threatened_piece} on {threatened_square}."
        f"{_better_move_sentence(payload)}"
    )


def played_mate_sentence(played_move: str, mate_in: int) -> str:
    return f"After {played_move}, you allow the opponent a forced mate in {mate_in}."


def _allowed_mate_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    mate_in = _field(payload, "mate_in", code)
    line = allowed_mate_line(payload)
    if line is None:
        raise ExplanationTemplateError("The engine line does not prove the claimed checkmate")
    # Older evidence can prove mate from the reply position alone. Keep its
    # verified SAN continuation in the form the lesson reader already opens.
    if payload.get("before_fen") is None:
        threat = f"The engine's mating line is: {' '.join(line)}."
    else:
        threat = f"The threat starts with {line[0]}."
    better = _better_move_sentence(payload)
    advice = better or " Look for a move that keeps your king safe."
    return f"{played_mate_sentence(played_move, mate_in)} {threat}{advice}"


_FORK_COUNTS = {2: "two", 3: "three", 4: "four"}


def _knight_fork_text(payload: Mapping[str, Any], code: str, *, legacy_count: bool = False) -> str:
    played_move = _field(payload, "played_move", code)
    best_move = _move(payload, "best_move", code)
    fork_square = _field(payload, "fork_square", code)
    targets = _field(payload, "targets", code)
    count = "two" if legacy_count else _FORK_COUNTS.get(len(targets))
    fork = f"forks {count} pieces" if count else "makes a fork"
    description = _target_list_description(targets)
    return (
        f"Playing {best_move} {fork} on {fork_square}: it attacks "
        f"{description}, but you played {played_move} instead."
    )


def legacy_knight_fork_text(payload: Mapping[str, Any]) -> str:
    """Match a saved lesson from before the template counted its targets."""
    return _knight_fork_text(payload, "tactics.fork.knight", legacy_count=True)


def _pin_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    pinning_move = _move(payload, "pinning_move", code)
    pinned_square = _field(payload, "pinned_square", code)
    pinned_piece = _piece_name(_field(payload, "pinned_piece", code))
    return (
        f"Playing {pinning_move} pins the opponent's {pinned_piece} on "
        f"{pinned_square}, but you played {played_move} instead."
    )


def _overloaded_defender_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    defender_square = _field(payload, "defender_square", code)
    defender_piece = _piece_name(_field(payload, "defender_piece", code))
    defended_targets = _field(payload, "defended_targets", code)
    description = _target_list_description(defended_targets)
    return (
        f"Your {defender_piece} on {defender_square} has too much to defend: "
        f"{description}. After {played_move}, your opponent's best line uses this."
    )


def _motif_text(payload: Mapping[str, Any], code: str) -> str:
    line = validated_motif_line(code, payload)
    if line is None:
        raise ExplanationTemplateError("The source PV does not prove the named motif")
    best = line[0]
    board = chess.Board(payload["before_fen"])
    played_text = board.san(board.parse_san(payload["played_move"]))
    if code == "tactics.skewer":
        return (
            f"Instead of {played_text}, {best} skewers the "
            f"{_piece_name(payload['front_piece'])} on {payload['front_square']}; "
            f"its retreat exposes the {_piece_name(payload['target_piece'])} on "
            f"{payload['target_square']}, and the engine line wins it after the exchanges."
        )
    if code == "tactics.discovered_attack":
        return (
            f"Instead of {played_text}, {best} uncovers your "
            f"{_piece_name(payload['slider_piece'])} on {payload['slider_square']} "
            f"against the {_piece_name(payload['target_piece'])} on "
            f"{payload['target_square']}. The engine line proves material gain or mate."
        )
    return (
        f"Instead of {played_text}, {best} starts a back-rank mate in {payload['mate_in']}. "
        f"The king on {payload['king_square']} is boxed in by its own pieces on "
        f"{', '.join(payload['blocker_squares'])}. Line: {' '.join(line)}."
    )


def _stopped_calculation_early_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    sequence_plies = _field(payload, "sequence_plies", code)
    focused_line = _field(payload, "focused_line", code)
    line = " ".join(focused_line)
    return (
        f"After {played_move}, the critical line runs {sequence_plies} plies "
        f"deep ({line}), and you stopped calculating before its conclusion."
    )


def _delayed_development_text(payload: Mapping[str, Any], code: str) -> str:
    pawn_moves = _field(payload, "pawn_moves", code)
    minor_pieces_developed = _field(payload, "minor_pieces_developed", code)
    tempo_loss = _field(payload, "tempo_loss", code)
    return (
        f"Your opening moved pawns {pawn_moves} times while developing only "
        f"{minor_pieces_developed} minor piece(s), costing {tempo_loss:.1f} "
        "tempo relative to a normal developing plan."
    )


def _king_safety_neglect_text(payload: Mapping[str, Any], code: str) -> str:
    played_move = _field(payload, "played_move", code)
    incoming_threat = _move(payload, "incoming_threat", code)
    return (
        f"After {played_move}, your opponent's best line starts with "
        f"{incoming_threat}, which exposes your king."
    )


_TEMPLATES: dict[str, Callable[[Mapping[str, Any], str], str]] = {
    "board_awareness.hanging_piece": _hanging_piece_text,
    "threat_processing.missed_check": _missed_check_text,
    "threat_processing.missed_capture": _missed_capture_text,
    "threat_processing.missed_direct_threat": _missed_direct_threat_text,
    "tactics.fork.knight": _knight_fork_text,
    "tactics.pin": _pin_text,
    "tactics.overloaded_defender": _overloaded_defender_text,
    "tactics.skewer": _motif_text,
    "tactics.discovered_attack": _motif_text,
    "tactics.back_rank": _motif_text,
    "calculation.stopped_too_early": _stopped_calculation_early_text,
    "opening.delayed_development": _delayed_development_text,
    "positional.king_safety_neglect": _king_safety_neglect_text,
    "threat_processing.allowed_mate": _allowed_mate_text,
}


def render_template_text(code: str, payload: Mapping[str, Any]) -> str:
    render = _TEMPLATES.get(code)
    if render is None:
        raise ExplanationTemplateError(f"No grounded template is registered for {code!r}")
    return render(payload, code)


def _matched_evidence(diagnosis: Diagnosis, evidence: Sequence[Evidence]) -> Evidence:
    by_id = {item.evidence_id: item for item in evidence}
    for evidence_id in diagnosis.evidence_refs:
        matched = by_id.get(evidence_id)
        if matched is not None:
            return matched
    raise ExplanationTemplateError(
        f"No evidence for taxonomy code {diagnosis.primary!r} matches its "
        f"evidence_refs {tuple(diagnosis.evidence_refs)!r}"
    )


class TemplateExplanationProvider:
    """Deterministic, evidence-grounded explanation floor for every seeded code.

    Every seeded taxonomy code has a template that interpolates only fields
    the evidence composer actually populates. A code without a registered
    template, or evidence missing a field its template requires, raises
    ``ExplanationTemplateError`` rather than rendering a generic sentence.
    """

    async def explain(
        self,
        diagnosis: Diagnosis,
        evidence: Sequence[Evidence],
        *,
        accepted_moves: Collection[chess.Move] | None = None,
    ) -> Explanation:
        """Render the template; ``accepted_moves`` gates the "better move" sentence."""
        if diagnosis.primary not in TRUSTED_CODES:
            raise ExplanationTemplateError(f"Untrusted detector diagnosis: {diagnosis.primary!r}")
        if diagnosis.secondary:
            raise ExplanationTemplateError("A diagnosed explanation must have exactly one cause")
        matched = _matched_evidence(diagnosis, evidence)
        payload: Mapping[str, Any] = matched.payload
        if accepted_moves is not None:
            payload = {
                **payload,
                ACCEPTED_MOVES_FIELD: frozenset(move.uci() for move in accepted_moves),
            }
        text = render_template_text(diagnosis.primary, payload)
        if (
            diagnosis.primary == "threat_processing.allowed_mate"
            and payload.get("before_fen") is not None
        ):
            try:
                before = chess.Board(payload["before_fen"])
                played = before.push_san(payload["played_move"])
            except ValueError as error:
                raise ExplanationTemplateError("The played move cannot be replayed") from error
            if before != chess.Board(payload["after_fen"]):
                raise ExplanationTemplateError("The played move does not reach the mating line")
            claim = ExplanationClaim(
                text=text,
                evidence_ref=matched.evidence_id,
                line=(played.uci(), *payload["mating_line"]),
                disclosure_level=3,
            )
            return Explanation(text=text, deterministic_text=text, claims=[claim])
        return Explanation(text=text, deterministic_text=text, visualizations=[])
