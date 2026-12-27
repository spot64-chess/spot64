"""What a coach lesson says, and that the board shows it."""

import re

import chess
import pytest

from spot64.api.review_coach import lesson_evidence
from spot64.explanations.motifs.lesson import JUDGEMENT, explain_move
from spot64.explanations.motifs.lines import Line, Lines
from spot64.explanations.motifs.motif_rules import NAMES
from spot64.explanations.motifs.telling import Telling, tell
from spot64.explanations.motifs.wording import LESSON, MOTIFS, TONES, fill, listed, motif
from tests.unit.coach_mistakes import MISTAKES, explain, lesson_of

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _balance(board: chess.Board, player: chess.Color) -> int:
    return sum(
        value * (len(board.pieces(kind, player)) - len(board.pieces(kind, not player)))
        for kind, value in VALUE.items()
    )


def test_every_sentence_plays_on_the_board() -> None:
    for entry in MISTAKES:
        told = tell(explain(entry))
        assert told.happened.moves, entry["site"]
        for sentence in told.sentences:
            for line in (sentence.moves, *sentence.choices):
                board = chess.Board(entry["fen"])
                for move in line:
                    assert move in board.legal_moves, (entry["site"], sentence.text)
                    board.push(move)


def test_the_moves_of_a_material_lesson_show_the_material() -> None:
    seen = 0
    for entry in MISTAKES:
        lesson = explain(entry)
        happened = tell(lesson).happened
        if lesson.kind not in ("tactical", "missed tactic") or "mate" in happened.text:
            continue
        seen += 1
        root = chess.Board(entry["fen"])
        board = root.copy()
        for move in happened.moves:
            board.push(move)
        change = _balance(board, root.turn) - _balance(root, root.turn)
        lost = lesson.kind == "tactical"
        assert change <= -1 if lost else change >= 1, (entry["site"], happened.text)
    assert seen > 100


@pytest.mark.parametrize(
    ("game", "text"),
    [
        (
            "hgu2kah6",
            "After Ba4, Qh4+ wins a bishop. That is a fork: one piece attacks two at once. Qe2+ "
            "was best: it avoids this.",
        ),
        (
            "vaa06ch4",
            "After Nd2, Black wins a pawn, starting with d4. You could have played Qh4, g3 or "
            "Rfd1. Qh4 was best: it avoids this.",
        ),
        (
            "r5urywfn",
            "You missed a chance to win a knight for a pawn. The piece had no safe square to go "
            "to. You could have played f3 or h3. f3 was best.",
        ),
        (
            "evvfluof",
            "You missed a strong threat. Rxf6 was best: it threatens to win a pawn.",
        ),
        (
            "xrzn2h4d",
            "After Ba5, b4 threatens to win a bishop. You could have played Bd6, Be7 or Bxc3. Bd6"
            " was best: it avoids this.",
        ),
        (
            "4op0p4eh",
            "After b3, Black has a target: your pawn on c2 that was left behind. The pawns next "
            "to it have moved on, and it can't follow safely. You could have played c3, c4 or "
            "Rb1. c3 was best: it takes that away.",
        ),
        (
            "k2zilf8z",
            "After Bd7, White still has a central pawn on d5 that gives the pieces room. It "
            "stands alone, so it is strong only while the pieces are active. You could have "
            "played Bxd5 or Bxc3+. Bxd5 was best: it takes that away.",
        ),
        (
            "d8qglqec",
            "fxe5 gives up a target: White's pawn on d4 that was left behind. The pawns next to "
            "it have moved on, and it can't follow safely. You could have played Nge7, Qd5 or a5."
            " Nge7 was best: it keeps this.",
        ),
        (
            "fl7asfa0",
            "h3 is not the best move, but the coach finds no clear reason. h4 was best.",
        ),
        (
            "wkc0hzao",
            "Rb2 is a good move. Rec1 is only a little better.",
        ),
        (
            "4gx4mkad",
            "Bxf6 is the best move.",
        ),
    ],
)
def test_the_kinds_of_lesson(game: str, text: str) -> None:
    assert tell(lesson_of(game)).text == text


def test_a_pawn_that_becomes_a_queen_is_not_called_a_lost_queen() -> None:
    told = tell(lesson_of("r2cy55jh"))
    assert told.happened.text == "After Nxb4, White gets a new queen, starting with Bxb5."


def _mate(fen: str, played: str, best: Line, reply: Line) -> Telling:
    lines = Lines(best, reply)
    return tell(explain_move(chess.Board(fen), chess.Move.from_uci(played), lines))


def _line(moves: str, *, cp: int | None = None, mate: int | None = None) -> Line:
    return Line(tuple(chess.Move.from_uci(uci) for uci in moves.split()), cp=cp, mate=mate)


def test_a_mate_is_told_from_both_sides() -> None:
    """1.f3 e5 2.g4 Qh4#, before White's second move and before Black's."""
    white = "rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq e6 0 2"
    told = _mate(white, "g2g4", _line("e2e4 g8f6", cp=-40), _line("d8h4", mate=1))
    assert told.text == "After g4, Qh4# is mate. e4 was best: it stops the mate."
    assert [move.uci() for move in told.happened.moves] == ["g2g4", "d8h4"]

    black = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2"
    told = _mate(black, "d7d5", _line("d8h4", mate=1), _line("e2e3", cp=-150))
    assert told.text == "You missed mate in one move. Qh4# was best: it forces mate."


def test_a_move_in_a_decided_game_is_not_called_good() -> None:
    board, a3 = chess.Board(), chess.Move.from_uci("a2a3")

    def text(best: int, played: int) -> str:
        lines = Lines(_line("e2e4", cp=best), _line("e7e5", cp=-played))
        return tell(explain_move(board, a3, lines)).text

    assert text(-900, -1100) == "a3 changed little: Black was winning already."
    assert text(1100, 900) == "a3 changed little: you are still winning."
    assert text(40, 30) == "a3 is a good move. e4 is only a little better."


def test_a_move_that_mates_is_the_best_move() -> None:
    """The engine names the other mate in one."""
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/1Q2R1K1 w - - 0 1")
    lines = Lines(_line("e1e8", mate=1), Line((), mate=0), None, None)
    told = tell(explain_move(board, chess.Move.from_uci("b1b8"), lines))
    assert told.text == "Qb8# is the best move."


def test_a_lesson_offers_the_good_moves_and_plays_each_of_them() -> None:
    board = chess.Board()
    choices = (_line("e2e4 e7e5", cp=40), _line("d2d4 d7d5", cp=38), _line("g1f3", cp=35))
    lines = Lines(choices[0], _line("e7e5", cp=60), choices=choices)
    lesson = explain_move(board, chess.Move.from_uci("a2a3"), lines)
    offer = next(sentence for sentence in lesson_evidence(lesson, "serious") if sentence.premises)
    assert offer.text == "You could have played e4, d4 or Nf3."
    assert [(move.text, move.moves) for move in offer.premises] == [
        ("e4", ["e2e4", "e7e5"]),
        ("d4", ["d2d4", "d7d5"]),
        ("Nf3", ["g1f3"]),
    ]


def test_a_tone_changes_the_words_and_never_a_fact() -> None:
    """Every tone has every sentence, with the same facts, moves and squares."""

    def facts(template: str) -> set[str]:
        return set(re.findall(r"\{[^}]+\}", template)) - {"{played}", "{Foe}"}

    for tone in TONES:
        assert LESSON[tone].keys() == LESSON["serious"].keys()
        for key, template in LESSON[tone].items():
            assert facts(template) == facts(LESSON["serious"][key]), (tone, key)
    for entry in MISTAKES:
        lesson = explain(entry)
        serious = tell(lesson)
        for tone in TONES[1:]:
            told = tell(lesson, tone)
            assert told.text != serious.text
            assert not re.search(r"[][{}]", told.text), told.text
            for ours, theirs in zip(told.sentences, serious.sentences, strict=True):
                assert (ours.moves, ours.choices) == (theirs.moves, theirs.choices)
                assert set(re.findall(r"\b[a-h][1-8]\b", ours.text)) == set(
                    re.findall(r"\b[a-h][1-8]\b", theirs.text)
                ), (ours.text, theirs.text)


def test_every_motif_that_can_be_a_reason_has_words_for_both_sides() -> None:
    assert MOTIFS.keys() == NAMES.keys() - JUDGEMENT
    board, nowhere = chess.Board(), chess.SquareSet()
    for number in MOTIFS:
        for holder in chess.COLORS:
            for text in motif(number, board, nowhere, holder, chess.WHITE):
                assert text and not re.search(r"[][{}]|  | [.,:]", text), (number, text)


def test_a_missing_fact_makes_the_sentence_shorter() -> None:
    assert fill("a knight[ on {N}] that stays", {"N": "d5"}) == "a knight on d5 that stays"
    assert fill("a knight[ on {N}] that stays", {}) == "a knight that stays"
    with pytest.raises(KeyError):
        fill("a knight on {N}", {})
    assert [listed(names) for names in (["a"], ["a", "b"], ["a", "b", "c"])] == [
        "a",
        "a and b",
        "a, b and c",
    ]
