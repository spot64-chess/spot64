"""Check catalogue binding on recorded games using only fact tokens, not new lesson text."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import chess
import pytest
from pydantic import ValidationError

from benchmarks.narrator.run_benchmark import Position, load_positions
from spot64.chess.analysis.forced_mate import MateLimits, MateVerdict
from spot64.explanations import lesson_teaching
from spot64.explanations.lesson_frames import TeachingGuard, build_lesson_frame_offers
from spot64.explanations.lesson_teaching import (
    LessonTeachingOptions,
    TeachingSentence,
    TeachingVersion,
    lesson_teaching_options,
)


@pytest.fixture(scope="module")
def positions() -> dict[str, Position]:
    file = Path(__file__).resolve().parents[2] / "benchmarks/narrator/positions-v2.json"
    return {
        position.position_id.split("lichess.org/", 1)[1]: position
        for position in load_positions(file)
    }


def _version(
    position: Position,
    guard: TeachingGuard,
    template: str,
    *,
    id_: str = "binding-probe",
    tier: Literal["full", "short"] = "full",
    first: TeachingSentence | None = None,
) -> TeachingVersion:
    sentence = TeachingSentence(guard=guard, template=template)
    return TeachingVersion(
        id=id_,
        revision=1,
        diagnosis=position.code,
        tier=tier,
        sentences=(first, sentence) if first is not None else (sentence,),
    )


def _options(
    position: Position, *versions: TeachingVersion, lesson_key: str = "recorded"
) -> LessonTeachingOptions:
    result = lesson_teaching_options(
        position.diagnosis, position.evidence, position.fen, versions, lesson_key=lesson_key
    )
    assert result is not None
    return result


@pytest.mark.parametrize(
    ("record", "guard", "template", "text", "replay", "primary_plies"),
    [
        (
            "a301qp92:20",
            TeachingGuard.HANGING_EXCHANGE,
            "{played}|{reply}|{victim}|{victim_square}",
            "Nd4|Nxd4|white knight|d4",
            "Nd4 Nxd4",
            2,
        ),
        (
            # The engine's reply line is 15 plies long. The exchange is what counts.
            "fl7asfa0:23",
            TeachingGuard.HANGING_EXCHANGE,
            "{played}|{reply}|{victim}|{victim_square}",
            "Rxd2|Nxd2|black rook|d2",
            "Rxd2 Nxd2",
            2,
        ),
        (
            "8dqmtc5l:26",
            TeachingGuard.ALTERNATIVE_CHECK,
            "{alternative}|{moving_piece}|{destination}|{reply}",
            "Nxf6+|knight|f6|gxf6",
            "Nxf6+ gxf6",
            1,
        ),
        (
            "6x5nq6qd:25",
            TeachingGuard.ALTERNATIVE_CAPTURE,
            "{alternative}|{victim}|{victim_square}",
            "bxc5|white queen|c5",
            "bxc5",
            1,
        ),
        (
            "55a83jiu:49",
            TeachingGuard.DIRECT_THREAT,
            "{played}|{reply}|{victim}|{victim_square}",
            "Qd7|Qxg6+|black pawn|g6",
            "Qd7 Qxg6+",
            2,
        ),
        (
            "wkc0hzao:30",
            TeachingGuard.KNIGHT_FORK,
            "{alternative}|{destination}|{target_count}|{targets}",
            "Nxb6|b6|2|the black queen on d7 and the black rook on a8",
            "Nxb6",
            1,
        ),
        (
            "grcc15yt:30",
            TeachingGuard.MATING_LINE,
            "{played}|{reply}",
            "f4|Rh1+",
            "f4 Rh1+ Kxh1 Qh4+ Kg1 Qh2#",
            6,
        ),
    ],
)
def test_typed_bindings_cite_their_actual_branch(
    positions: dict[str, Position],
    record: str,
    guard: TeachingGuard,
    template: str,
    text: str,
    replay: str,
    primary_plies: int,
) -> None:
    position = positions[record]
    version = _version(position, guard, template)
    result = _options(position, version).default
    (claim,) = result.explanation.claims
    assert claim.text == text
    board = chess.Board(position.fen)
    expected = tuple(board.push_san(san).uci() for san in replay.split())
    assert claim.line == expected
    (evidence,) = result.evidence()
    assert evidence.origin_fen == position.fen
    assert evidence.moves == list(expected[:primary_plies])
    if primary_plies < len(expected):
        assert expected in {tuple(premise.moves) for premise in evidence.premises}


def test_missing_fact_discards_whole_version_and_selects_short_one(
    positions: dict[str, Position],
) -> None:
    position = positions["ufcqmfxx:33"]
    full = _version(
        position,
        TeachingGuard.ALTERNATIVE_CHECK,
        "{alternative}|{victim}",
        id_="full",
        first=TeachingSentence(guard=TeachingGuard.PLAYED, template="{played}"),
    )
    short = _version(position, TeachingGuard.ALTERNATIVE_CHECK, "{alternative}", tier="short")
    options = _options(position, full, short)
    assert [version.id for version in options.versions] == [short.id]
    assert [claim.text for claim in options.default.explanation.claims] == ["Qg5+"]


def test_full_versions_keep_order_and_stable_variety(positions: dict[str, Position]) -> None:
    position = positions["8dqmtc5l:26"]
    first = TeachingSentence(guard=TeachingGuard.PLAYED, template="{played}")
    full = _version(
        position, TeachingGuard.ALTERNATIVE_CHECK, "{alternative}", id_="move-only", first=first
    )
    other = _version(
        position,
        TeachingGuard.ALTERNATIVE_CHECK,
        "{alternative}|{reply}",
        id_="with-reply",
        first=first,
    )
    short = _version(position, TeachingGuard.ALTERNATIVE_CHECK, "{alternative}", tier="short")
    chosen = set()
    for key in ("lesson-1", "lesson-2", "lesson-3", "lesson-4", "lesson-5", "lesson-6"):
        options = _options(position, full, other, short, lesson_key=key)
        reverse = _options(position, short, other, full, lesson_key=key)
        assert options.default.explanation.text == reverse.default.explanation.text
        assert [version.id for version in options.versions] == [full.id, other.id]
        assert options.default.explanation.claims[0].text == "Nh3"
        chosen.add(options.default.explanation.claims[1].text)
    assert chosen == {"Nxf6+", "Nxf6+|gxf6"}


def test_the_fallback_is_a_sentence_of_todays_menu(positions: dict[str, Position]) -> None:
    """A lesson saved with the fallback has no receipt; its reader finds it in the menu."""
    for position in positions.values():
        fallback = _options(position).default
        menu = build_lesson_frame_offers(position.diagnosis, position.evidence, position.fen)
        offered = [(frame.claim, frame.proof) for frame in menu.frames]
        assert (fallback.explanation.claims[0], fallback.proofs[0]) in offered
    # A reply line too long for today's menu gives new wording, but not today's lead.
    long = positions["fl7asfa0:23"]
    assert len(long.evidence[0].payload["proving_line"]) > 8
    assert _options(long).default.explanation.text == "You played Rxd2."


def test_guard_mismatch_uses_only_verified_played_move(positions: dict[str, Position]) -> None:
    position = positions["55a83jiu:49"]
    (evidence,) = position.evidence
    changed = evidence.model_copy(
        update={"payload": {**evidence.payload, "threatened_square": "h6"}}
    )
    version = _version(position, TeachingGuard.DIRECT_THREAT, "{reply}")
    corrupted = Position(
        position.position_id,
        position.game_id,
        position.fen,
        position.code,
        position.diagnosis,
        (changed,),
    )
    options = _options(corrupted, version)
    assert options.versions == ()
    assert options.default.explanation.text == "You played Qd7."
    (proof,) = options.default.evidence()
    assert proof.moves == [chess.Board(position.fen).parse_san("Qd7").uci()]


def test_mate_fallback_does_not_generalize_a_single_recorded_line(
    positions: dict[str, Position],
) -> None:
    position = positions["grcc15yt:30"]
    options = _options(position)
    assert options.default.explanation.text == "You played f4."
    (proof,) = options.default.evidence()
    assert proof.moves == [chess.Board(position.fen).parse_san("f4").uci()]
    for blank in ("line_mate_distance", "mate_distance", "mate_within"):
        with pytest.raises(ValidationError, match="Invalid teaching blank"):
            TeachingSentence(guard=TeachingGuard.MATING_LINE, template=f"{{reply}} {{{blank}}}")


def test_a_forced_mate_needs_a_finished_check(positions: dict[str, Position]) -> None:
    position = positions["grcc15yt:30"]
    forced = _version(position, TeachingGuard.FORCED_MATE, "{played}|{reply}|{mate_within}")
    line = _version(position, TeachingGuard.MATING_LINE, "{reply}", id_="line", tier="short")

    result = _options(position, forced, line)
    assert result.chosen is not None and result.chosen.id == forced.id
    (claim,) = result.default.explanation.claims
    assert claim.text == "f4|Rh1+|3"
    (evidence,) = result.default.evidence()
    mating, checked = evidence.premises
    assert evidence.moves == mating.moves == list(claim.line)
    # The line shows one defence; the check speaks for the others.
    assert checked.moves == list(claim.line[:2])
    assert checked.detail is not None and "Every legal defence was checked" in checked.detail

    def limited(*versions: TeachingVersion, game: chess.Board | None = None) -> str:
        options = lesson_teaching_options(
            position.diagnosis,
            position.evidence,
            position.fen,
            versions,
            lesson_key="recorded",
            game=game,
            mate_limits=MateLimits() if game else MateLimits(positions=1),
        )
        assert options is not None
        return options.default.explanation.text

    # An unfinished check, or a game that reached another position, leaves the line only.
    assert limited(forced, line) == "Rh1+"
    assert limited(forced, line, game=chess.Board()) == "Rh1+"
    assert limited(forced) == "You played f4."


def test_only_an_allowed_mate_can_claim_a_forced_mate(positions: dict[str, Position]) -> None:
    with pytest.raises(ValidationError, match="its own diagnosis guard"):
        _version(positions["a301qp92:20"], TeachingGuard.FORCED_MATE, "{reply}")


def test_no_mate_search_runs_unless_a_version_asks(
    positions: dict[str, Position], monkeypatch: pytest.MonkeyPatch
) -> None:
    def search(*_: object, **__: object) -> MateVerdict:
        raise AssertionError("searched")

    monkeypatch.setattr(lesson_teaching, "check_forced_mate", search)
    position = positions["grcc15yt:30"]
    line = _version(position, TeachingGuard.MATING_LINE, "{reply}")
    assert _options(position, line).default.explanation.text == "Rh1+"
    with pytest.raises(AssertionError, match="searched"):
        _options(position, _version(position, TeachingGuard.FORCED_MATE, "{reply}"))


@pytest.mark.parametrize(
    "template",
    [
        "{played}",
        "{alternative!r}",
        "{alternative.__class__}",
        "{alternative:>5}",
        "{{alternative}}",
        "{missing}",
    ],
)
def test_sentence_refuses_unsafe_or_wrong_branch_blanks(template: str) -> None:
    with pytest.raises(ValidationError, match="blank|literal braces"):
        TeachingSentence(guard=TeachingGuard.ALTERNATIVE_CHECK, template=template)


def test_advice_cannot_take_chess_blanks_and_version_cannot_use_another_guard(
    positions: dict[str, Position],
) -> None:
    with pytest.raises(ValidationError, match="Invalid teaching blank"):
        TeachingSentence(guard=TeachingGuard.ADVICE, template="{played}")
    with pytest.raises(ValidationError, match="its own diagnosis guard"):
        _version(positions["a301qp92:20"], TeachingGuard.ALTERNATIVE_CHECK, "{alternative}")


def test_two_live_revisions_with_one_id_are_ambiguous(positions: dict[str, Position]) -> None:
    position = positions["a301qp92:20"]
    version = _version(position, TeachingGuard.HANGING_EXCHANGE, "{reply}")
    with pytest.raises(ValueError, match="unique active version IDs"):
        _options(position, version, version.model_copy(update={"revision": 2}))
