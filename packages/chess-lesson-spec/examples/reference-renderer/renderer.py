"""Reference LessonSpec 1.0 renderer adapter.

Written from SPEC.md and the published fixtures only: it imports nothing from
``chess_lesson_spec``. It is headless; it keeps the state a board renderer would
draw (position, orientation, coordinates, marks, texts) and reports it as an
observation. It draws every command, so it claims the full profile.

Run it with ``spot64-conformance run --renderer <this directory> --profile full``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import chess

type Json = Any
type Observation = dict[str, object]

_SUPPORTED_MINORS = {(0, 1), (0, 2), (1, 0)}
_SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_SQUARE = re.compile(r"[a-h][1-8]")
_UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")
_PIECE = re.compile(r"[PNBRQKpnbrqk]")

# Each command's own fields and their kinds (SPEC.md section 5).
_COMMANDS: dict[str, dict[str, str]] = {
    "highlight_square": {"square": "square"},
    "highlight_region": {"squares": "squares"},
    "highlight_piece": {"square": "square"},
    "dim_irrelevant_pieces": {},
    "draw_arrow": {"origin": "square", "target": "square"},
    "draw_attack_map": {"square": "square"},
    "draw_defence_map": {"square": "square"},
    "show_ghost_piece": {"square": "square", "piece": "piece"},
    "animate_line": {"moves": "texts"},
    "flip_board": {},
    "hide_coordinates": {},
    "temporarily_hide_pieces": {"squares": "squares"},
    "compare_positions": {"fen_a": "text", "fen_b": "text"},
}
_NEEDS_PIECE = {"highlight_piece", "draw_attack_map", "draw_defence_map"}


class Refusal(Exception):
    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


# ---------------------------------------------------------------- validation


def _fail(detail: str) -> Refusal:
    return Refusal("malformed", detail)


def _object(value: Json, required: set[str], optional: set[str], where: str) -> dict[str, Json]:
    if not isinstance(value, dict):
        raise _fail(f"{where} is not an object")
    missing = required - value.keys()
    unknown = value.keys() - required - optional
    if missing:
        raise _fail(f"{where} lacks {sorted(missing)}")
    if unknown:
        raise _fail(f"{where} has unknown fields {sorted(unknown)}")
    return value


def _text(value: Json, where: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str):
        raise _fail(f"{where} is not a string")
    return value


def _integer(value: Json, where: str, *, minimum: int | None = None, nullable: bool = False) -> int:
    if value is None and nullable:
        return 0
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(f"{where} is not an integer")
    if minimum is not None and value < minimum:
        raise _fail(f"{where} is below {minimum}")
    return value


def _number(value: Json, where: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _fail(f"{where} is not a number")


def _array(value: Json, where: str) -> list[Json]:
    if not isinstance(value, list):
        raise _fail(f"{where} is not a list")
    return value


def _choice(value: Json, choices: set[str], where: str) -> str:
    if value not in choices:
        raise _fail(f"{where} must be one of {sorted(choices)}")
    return str(value)


def _square(value: Json, where: str) -> str:
    text = _text(value, where)
    if text is None or _SQUARE.fullmatch(text) is None:
        raise Refusal("invalid_square", f"{where} is not a square")
    return text


def _check_version(lesson: Json) -> tuple[int, int]:
    version = lesson.get("schema_version") if isinstance(lesson, dict) else None
    match = _SEMVER.fullmatch(version) if isinstance(version, str) else None
    if match is None:
        raise _fail("schema_version is not MAJOR.MINOR.PATCH")
    minor = (int(match.group(1)), int(match.group(2)))
    if minor not in _SUPPORTED_MINORS:
        raise Refusal("unsupported_version", f"version {version} is not supported")
    return minor


def _check_command(command: Json, where: str) -> None:
    if not isinstance(command, dict) or not isinstance(command.get("command"), str):
        raise _fail(f"{where} has no command name")
    name = command["command"]
    if name not in _COMMANDS:
        raise Refusal("unknown_command", f"{where} uses unknown command {name!r}")
    fields = _COMMANDS[name]
    _object(command, {"command", "description", *fields}, set(), where)
    description = _text(command["description"], f"{where}.description")
    if not description:
        raise _fail(f"{where}.description is empty")
    for key, kind in fields.items():
        value = command[key]
        if kind == "square":
            _square(value, f"{where}.{key}")
        elif kind == "squares":
            for index, item in enumerate(_array(value, f"{where}.{key}")):
                _square(item, f"{where}.{key}[{index}]")
        elif kind == "piece":
            if not isinstance(value, str) or _PIECE.fullmatch(value) is None:
                raise _fail(f"{where}.piece is not a FEN piece letter")
        elif kind == "texts":
            for index, item in enumerate(_array(value, f"{where}.{key}")):
                _text(item, f"{where}.{key}[{index}]")
        else:
            _text(value, f"{where}.{key}")


def _check_structure(lesson: dict[str, Json]) -> None:
    _object(
        lesson,
        {"schema_version", "lesson_id", "source", "objective", "interaction", "verification"},
        {"diagnosis", "hints", "explanation", "mastery"},
        "lesson",
    )
    _text(lesson["lesson_id"], "lesson_id")
    source = _object(lesson["source"], {"kind", "fen"}, set(), "source")
    _choice(source["kind"], {"player_game", "custom", "external"}, "source.kind")
    _text(source["fen"], "source.fen")
    if lesson.get("diagnosis") is not None:
        diagnosis = _object(
            lesson["diagnosis"],
            {"primary", "confidence"},
            {"secondary", "evidence_refs"},
            "diagnosis",
        )
        _text(diagnosis["primary"], "diagnosis.primary")
        _number(diagnosis["confidence"], "diagnosis.confidence")
        for key in ("secondary", "evidence_refs"):
            for item in _array(diagnosis.get(key, []), f"diagnosis.{key}"):
                _text(item, f"diagnosis.{key}")
    objective = _object(lesson["objective"], {"type", "instruction"}, set(), "objective")
    _text(objective["type"], "objective.type")
    _text(objective["instruction"], "objective.instruction")

    interaction = _object(
        lesson["interaction"],
        {"input", "maximum_attempts"},
        {"accepted_moves", "solution"},
        "interaction",
    )
    if lesson["schema_version"].startswith("1."):
        _choice(interaction["input"], {"move", "none"}, "interaction.input")
    else:
        # Before 1.0 input is any string; every value but none means move.
        _text(interaction["input"], "interaction.input")
    _integer(interaction["maximum_attempts"], "interaction.maximum_attempts", minimum=0)
    for index, accepted in enumerate(_array(interaction.get("accepted_moves", []), "accepted")):
        where = f"interaction.accepted_moves[{index}]"
        move = _object(accepted, {"san"}, {"lan", "reason"}, where)
        _text(move["san"], f"{where}.san")
        _text(move.get("lan"), f"{where}.lan", nullable=True)
        _text(move.get("reason"), f"{where}.reason", nullable=True)
    for index, ply in enumerate(_array(interaction.get("solution", []), "interaction.solution")):
        if not isinstance(ply, str) or _UCI.fullmatch(ply) is None:
            raise _fail(f"interaction.solution[{index}] is not a UCI move")

    for index, hint in enumerate(_array(lesson.get("hints", []), "hints")):
        where = f"hints[{index}]"
        _object(hint, {"level", "kind", "text"}, {"squares", "visualizations"}, where)
        _integer(hint["level"], f"{where}.level", minimum=1)
        _text(hint["kind"], f"{where}.kind")
        _text(hint["text"], f"{where}.text")
        for item in _array(hint.get("squares", []), f"{where}.squares"):
            _square(item, f"{where}.squares")
        for number, command in enumerate(_array(hint.get("visualizations", []), where)):
            _check_command(command, f"{where}.visualizations[{number}]")

    if lesson.get("explanation") is not None:
        explanation = _object(
            lesson["explanation"],
            {"text"},
            {"deterministic_text", "claims", "visualizations"},
            "explanation",
        )
        _text(explanation["text"], "explanation.text")
        if _text(explanation.get("deterministic_text"), "explanation", nullable=True) == "":
            raise _fail("explanation.deterministic_text is empty")
        for index, claim in enumerate(_array(explanation.get("claims", []), "claims")):
            where = f"explanation.claims[{index}]"
            _object(
                claim, {"text", "evidence_ref", "disclosure_level"}, {"line", "certainty"}, where
            )
            for key in ("text", "evidence_ref"):
                if not _text(claim[key], f"{where}.{key}"):
                    raise _fail(f"{where}.{key} is empty")
            _integer(claim["disclosure_level"], f"{where}.disclosure_level", minimum=1)
            _choice(claim.get("certainty", "observed"), {"observed", "likely", "certain"}, where)
            for item in _array(claim.get("line", []), f"{where}.line"):
                _text(item, f"{where}.line")
        for index, command in enumerate(_array(explanation.get("visualizations", []), "viz")):
            _check_command(command, f"explanation.visualizations[{index}]")

    verification = _object(
        lesson["verification"],
        {"status"},
        {"engine", "engine_binary_digest", "nodes", "multipv", "verified_at"},
        "verification",
    )
    status = _choice(
        verification["status"], {"verified", "unverified", "source_verified"}, "status"
    )
    for key in ("engine", "engine_binary_digest", "verified_at"):
        _text(verification.get(key), f"verification.{key}", nullable=True)
    for key in ("nodes", "multipv"):
        _integer(verification.get(key), f"verification.{key}", nullable=True)
    claims_engine = any(
        verification.get(key) is not None
        for key in ("engine", "engine_binary_digest", "nodes", "multipv")
    )
    if status == "source_verified" and claims_engine:
        raise Refusal("inconsistent_verification", "source_verified cannot name an engine")
    if status != "source_verified" and not verification.get("engine"):
        raise Refusal("inconsistent_verification", "engine verification names its engine")

    if lesson.get("mastery") is not None:
        mastery = _object(lesson["mastery"], {"skill_key", "delta"}, set(), "mastery")
        _text(mastery["skill_key"], "mastery.skill_key")
        _number(mastery["delta"], "mastery.delta")

    if source["kind"] == "player_game" and lesson.get("diagnosis") is None:
        raise _fail("a player_game lesson names its diagnosis")
    if status == "source_verified":
        if source["kind"] != "external":
            raise Refusal("inconsistent_verification", "source_verified needs an external source")
        if not interaction.get("solution"):
            raise Refusal("inconsistent_verification", "source_verified needs a solution")
        if interaction.get("accepted_moves") or lesson.get("mastery") is not None:
            raise Refusal("inconsistent_verification", "source_verified claims nothing else")


def _legal_board(fen: str) -> chess.Board:
    try:
        board = chess.Board(fen)
    except ValueError as error:
        raise Refusal("illegal_position", str(error)) from error
    if not board.is_valid():
        raise Refusal("illegal_position", f"{fen} is not a legal position")
    return board


def _play(board: chess.Board, moves: list[str], *, san: bool, where: str) -> None:
    position = board.copy(stack=False)
    for text in moves:
        position.push(_parse_move(position, text, san=san, where=where))


def _parse_move(position: chess.Board, text: str, *, san: bool, where: str) -> chess.Move:
    try:
        move = chess.Move.from_uci(text)
        if move in position.legal_moves:
            return move
    except ValueError:
        pass
    if san:
        try:
            return position.parse_san(text)
        except ValueError:
            pass
    raise Refusal("illegal_move", f"{where}: {text!r} is not legal")


def _check_chess(lesson: dict[str, Json], stable: bool) -> chess.Board:
    board = _legal_board(lesson["source"]["fen"])
    interaction = lesson["interaction"]
    accepted = interaction.get("accepted_moves", [])
    solution = interaction.get("solution", [])
    if interaction["input"] == "none":
        if interaction["maximum_attempts"] != 0 or accepted or solution:
            raise _fail("a lesson without input has no attempts and no answer")
    else:
        if interaction["maximum_attempts"] < 1:
            raise _fail("a move lesson allows at least one attempt")
        if not accepted and not solution:
            raise Refusal("no_answer", "a move lesson needs an answer")
        if stable and accepted and solution:
            raise _fail("a 1.0 move lesson has one kind of answer")
    for move in accepted:
        try:
            parsed = board.parse_san(move["san"])
        except ValueError as error:
            raise Refusal("illegal_move", f"{move['san']!r} is not legal") from error
        if board.san(parsed) != move["san"]:
            raise Refusal("illegal_move", f"{move['san']!r} is not canonical SAN")
        if move.get("lan") is not None and move["lan"] != parsed.uci():
            raise Refusal("illegal_move", "lan and san name different moves")
    if solution:
        _play(board, solution, san=False, where="interaction.solution")
        if len(solution) % 2 == 0:
            raise _fail("a solution ends on a learner move")
    levels = [hint["level"] for hint in lesson.get("hints", [])]
    if levels != sorted(set(levels)):
        raise _fail("hint levels are unique and ascending")
    explanation = lesson.get("explanation")
    commands = [c for hint in lesson.get("hints", []) for c in hint.get("visualizations", [])]
    if explanation is not None:
        commands += explanation.get("visualizations", [])
    for command in commands:
        _check_command_chess(board, command, stable)
    if explanation is not None:
        for claim in explanation.get("claims", []):
            _play(board, claim.get("line", []), san=False, where="claim line")
        if stable and interaction["input"] == "move" and not explanation.get("deterministic_text"):
            raise _fail("a 1.0 move lesson keeps its deterministic_text")
    return board


def _check_command_chess(board: chess.Board, command: dict[str, Json], stable: bool) -> None:
    name = command["command"]
    if name in _NEEDS_PIECE and board.piece_at(chess.parse_square(command["square"])) is None:
        raise Refusal("invalid_square", f"{name} needs a piece on {command['square']}")
    if name == "draw_arrow" and command["origin"] == command["target"]:
        raise _fail("an arrow joins two squares")
    if name in {"highlight_region", "temporarily_hide_pieces"} and not command["squares"]:
        raise _fail(f"{name} needs squares")
    if name == "animate_line":
        if not command["moves"]:
            raise _fail("animate_line needs moves")
        _play(board, command["moves"], san=not stable, where="animate_line")
    if name == "compare_positions":
        _legal_board(command["fen_a"])
        _legal_board(command["fen_b"])


# ---------------------------------------------------------------- rendering


@dataclass
class _Lesson:
    document: dict[str, Json]
    start: chess.Board
    board: chess.Board
    accepted: list[chess.Move]
    solution: list[chess.Move]
    maximum: int
    state: str
    texts: list[str]
    shown: list[dict[str, Json]] = field(default_factory=list)
    line_position: chess.Board | None = None
    wrong: int = 0
    ply: int = 0
    verdict: str | None = None
    reply: str | None = None


_current: _Lesson | None = None


def open_lesson(lesson: dict[str, Json]) -> Observation:
    global _current
    _current = None
    try:
        stable = _check_version(lesson) >= (1, 0)
        _check_structure(lesson)
        board = _check_chess(lesson, stable)
    except Refusal as refusal:
        return {"status": "rejected", "reason": refusal.reason}
    interaction = lesson["interaction"]
    _current = _Lesson(
        document=lesson,
        start=board,
        board=board.copy(stack=False),
        accepted=[board.parse_san(move["san"]) for move in interaction.get("accepted_moves", [])],
        solution=[chess.Move.from_uci(ply) for ply in interaction.get("solution", [])],
        maximum=interaction["maximum_attempts"],
        state="complete" if interaction["input"] == "none" else "active",
        texts=[lesson["objective"]["instruction"]],
    )
    return _observe(_current)


def act(action: dict[str, object]) -> Observation:
    lesson = _current
    if lesson is None:
        raise RuntimeError("No lesson is open")
    lesson.verdict = None
    lesson.reply = None
    document = lesson.document
    match action["do"]:
        case "show_hint":
            hint = next(h for h in document.get("hints", []) if h["level"] == action["level"])
            _show(lesson, [hint["text"]], hint.get("visualizations", []))
        case "show_explanation":
            explanation = document.get("explanation")
            if lesson.state == "active" or explanation is None:
                lesson.verdict = "refused"
            else:
                texts = [explanation["text"]]
                deterministic = explanation.get("deterministic_text")
                if deterministic and deterministic != explanation["text"]:
                    texts.append(deterministic)
                _show(lesson, texts, explanation.get("visualizations", []))
        case "move":
            _move(lesson, str(action["uci"]))
        case "step_line":
            command = lesson.shown[int(str(action["command"]))]
            position = lesson.start.copy(stack=False)
            for text in command["moves"][: int(str(action["ply"]))]:
                position.push(_parse_move(position, text, san=True, where="animate_line"))
            lesson.line_position = position
        case "reset_line":
            lesson.line_position = None
        case other:
            raise ValueError(f"Unknown action {other!r}")
    return _observe(lesson)


def _show(lesson: _Lesson, texts: list[str], commands: list[dict[str, Json]]) -> None:
    lesson.shown = commands
    lesson.texts = texts + [command["description"] for command in commands]
    lesson.line_position = None


def _move(lesson: _Lesson, uci: str) -> None:
    if lesson.state != "active":
        lesson.verdict = "refused"
        return
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        lesson.verdict = "illegal"
        return
    if move not in lesson.board.legal_moves:
        lesson.verdict = "illegal"
        return
    if lesson.solution:
        if move == lesson.solution[lesson.ply]:
            lesson.board.push(move)
            lesson.ply += 1
            if lesson.ply == len(lesson.solution):
                lesson.state = lesson.verdict = "complete"
            else:
                reply = lesson.solution[lesson.ply]
                lesson.board.push(reply)
                lesson.ply += 1
                lesson.reply = reply.uci()
                lesson.verdict = "correct"
            return
    elif move in lesson.accepted:
        lesson.board.push(move)
        lesson.state = lesson.verdict = "complete"
        return
    lesson.wrong += 1
    if lesson.wrong >= lesson.maximum:
        lesson.state = lesson.verdict = "failed"
    else:
        lesson.verdict = "incorrect"


def _observe(lesson: _Lesson) -> Observation:
    names = {command["command"] for command in lesson.shown}
    white_below = lesson.start.turn == chess.WHITE
    if "flip_board" in names:
        white_below = not white_below
    return {
        "status": "open",
        "position": (lesson.line_position or lesson.board).fen(),
        "orientation": "white" if white_below else "black",
        "coordinates": "hide_coordinates" not in names,
        "trust": lesson.document["verification"]["status"],
        "texts": list(lesson.texts),
        "marks": [mark for command in lesson.shown for mark in _marks(lesson, command)],
        "verdict": lesson.verdict,
        "reply": lesson.reply,
        "state": lesson.state,
        "attempts_left": lesson.maximum - lesson.wrong,
    }


def _marks(lesson: _Lesson, command: dict[str, Json]) -> list[dict[str, object]]:
    board = lesson.start
    match command["command"]:
        case "highlight_square":
            return [{"mark": "square", "square": command["square"]}]
        case "highlight_region":
            return [{"mark": "square", "square": square} for square in command["squares"]]
        case "highlight_piece":
            return [{"mark": "piece", "square": command["square"]}]
        case "draw_arrow":
            return [{"mark": "arrow", "from": command["origin"], "to": command["target"]}]
        case "draw_attack_map":
            attacked = board.attacks(chess.parse_square(command["square"]))
            return [{"mark": "attack", "square": chess.square_name(s)} for s in attacked]
        case "draw_defence_map":
            square = chess.parse_square(command["square"])
            colour = board.color_at(square)
            assert colour is not None  # checked when the lesson opened
            defenders = board.attackers(colour, square)
            return [{"mark": "defender", "square": chess.square_name(s)} for s in defenders]
        case "show_ghost_piece":
            return [{"mark": "ghost", "square": command["square"], "piece": command["piece"]}]
        case "temporarily_hide_pieces":
            return [{"mark": "hidden", "square": square} for square in command["squares"]]
        case "compare_positions":
            return [{"mark": "compare", "fens": [command["fen_a"], command["fen_b"]]}]
        case "dim_irrelevant_pieces":
            named = _named_squares(c for c in lesson.shown if c is not command)
            return [
                {"mark": "dim", "square": chess.square_name(square)}
                for square in board.piece_map()
                if chess.square_name(square) not in named
            ]
    return []


def _named_squares(commands: Any) -> set[str]:
    named: set[str] = set()
    for command in commands:
        for key in ("square", "origin", "target"):
            if key in command:
                named.add(command[key])
        named.update(command.get("squares", []))
    return named
