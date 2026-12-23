"""A saved teaching version keeps its own evidence, or shows none.

The versions hold only fact tokens and a placeholder, not lesson text.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import chess
import pytest
from chess_lesson_spec import Explanation

from benchmarks.narrator.run_benchmark import Position, load_positions
from spot64.chess.analysis import forced_mate
from spot64.chess.analysis.models import explanation_digest
from spot64.explanations.citations import (
    LineCitation,
    lesson_citations,
    supports_lesson_replay,
)
from spot64.explanations.lesson_frame_proofs import mate_check_premise
from spot64.explanations.lesson_frames import TEACHING_GUARDS, TeachingGuard
from spot64.explanations.lesson_receipts import (
    RECEIPT_KEY,
    TeachingReceipt,
    _receipt_digest,
    needs_teaching_receipt,
    read_teaching_receipt,
    save_teaching_receipt,
)
from spot64.explanations.lesson_teaching import (
    RenderedTeachingVersion,
    TeachingSentence,
    TeachingVersion,
    lesson_teaching_options,
)
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.learning.evidence.models import Evidence

_CHECK = "8dqmtc5l:26"
_MATE = "grcc15yt:30"
_RECORDS = ("a301qp92:20", _CHECK, "6x5nq6qd:25", "55a83jiu:49", "wkc0hzao:30", _MATE)
_PLAYED_GUARDS = {
    TeachingGuard.HANGING_EXCHANGE,
    TeachingGuard.DIRECT_THREAT,
    TeachingGuard.MATING_LINE,
    TeachingGuard.FORCED_MATE,
}


@pytest.fixture(scope="module")
def positions() -> dict[str, Position]:
    file = Path(__file__).resolve().parents[2] / "benchmarks/narrator/positions-v2.json"
    return {
        position.position_id.split("lichess.org/", 1)[1]: position
        for position in load_positions(file)
    }


def _render(
    position: Position,
    *,
    revision: int = 1,
    mark: str = "",
    guard: TeachingGuard | None = None,
) -> RenderedTeachingVersion:
    guard = guard or TEACHING_GUARDS[position.code]
    template = "{reply}" if guard in _PLAYED_GUARDS else "{alternative}|{reply}"
    version = TeachingVersion(
        id="receipt-probe",
        revision=revision,
        diagnosis=position.code,
        tier="full",
        sentences=(
            TeachingSentence(guard=TeachingGuard.PLAYED, template="{played}" + mark),
            TeachingSentence(guard=guard, template=template + mark),
            TeachingSentence(guard=TeachingGuard.ADVICE, template="Placeholder." + mark),
        ),
    )
    options = lesson_teaching_options(
        position.diagnosis, position.evidence, position.fen, (version,), lesson_key="recorded"
    )
    assert options is not None and options.chosen is not None
    assert options.default == options.chosen.frames
    return options.chosen


class _Saved:
    """A lesson after a JSON round trip, with the searches its evidence names."""

    def __init__(self, position: Position, guard: TeachingGuard | None = None) -> None:
        self.version = _render(position, guard=guard)
        self.board = chess.Board(position.fen)
        (original,) = position.evidence
        item = Evidence.model_validate(original.model_dump())
        self.digest: str | None = save_teaching_receipt(self.version, item)
        assert RECEIPT_KEY not in original.payload
        self.evidence = [Evidence.model_validate_json(item.model_dump_json())]
        self.explanation = Explanation.model_validate_json(
            self.version.frames.explanation.model_dump_json()
        )
        self.verified: Sequence[LineCitation] = lesson_citations(self.evidence[0], self.board)

    @property
    def receipt(self) -> dict[str, Any]:
        receipt: dict[str, Any] = self.evidence[0].payload[RECEIPT_KEY]
        return receipt

    def sign(self) -> None:
        """Match the digest to an edited receipt, so only the evidence can refuse it."""
        self.digest = _receipt_digest(
            TeachingReceipt.model_validate(self.receipt), self.explanation
        )

    def read(self) -> list[SentenceEvidence] | None:
        return read_teaching_receipt(
            self.explanation,
            self.digest,
            self.evidence,
            {self.evidence[0].evidence_id: self.verified},
            self.board,
        )


@pytest.mark.parametrize("record", _RECORDS)
def test_receipt_restores_each_sentence_and_its_line(
    positions: dict[str, Position], record: str
) -> None:
    saved = _Saved(positions[record])
    assert needs_teaching_receipt(saved.digest, saved.evidence)
    shown = saved.read()
    assert shown == saved.version.frames.evidence()
    assert shown is not None
    assert [sentence.kind for sentence in shown] == ["line", "line", "advice"]


def test_a_later_revision_does_not_change_a_saved_lesson(positions: dict[str, Position]) -> None:
    saved = _Saved(positions[_CHECK])
    revised = _render(positions[_CHECK], revision=2, mark=" (2)")
    shown = saved.read()
    assert shown is not None
    assert [sentence.text for sentence in shown] != [
        claim.text for claim in revised.frames.explanation.claims
    ]
    assert (saved.receipt["version_id"], saved.receipt["revision"]) == ("receipt-probe", 1)
    # The old receipt does not vouch for the new words either.
    saved.explanation = revised.frames.explanation
    assert saved.read() is None


def test_receipt_names_one_of_two_searches_with_the_same_moves(
    positions: dict[str, Position],
) -> None:
    saved = _Saved(positions[_CHECK])
    fast = next(c for c in saved.verified if c.analysis_field == "fast_analysis_id")
    other = replace(fast, analysis_field="mate_source_analysis_id", analysis_id="other-search")
    line = saved.explanation.claims[1].line
    assert other.replays(saved.board, line)

    saved.verified = [*saved.verified, other]
    # The moves alone can't tell the two searches apart. The receipt can.
    assert not supports_lesson_replay(
        tuple(saved.verified), saved.board, saved.evidence[0], line, candidates=(fast, other)
    )
    assert saved.read() == saved.version.frames.evidence()

    # Without the named search, the other one must not stand in for it.
    saved.verified = [c for c in saved.verified if c.analysis_field != "fast_analysis_id"]
    assert any(c.replays(saved.board, line) for c in saved.verified)
    assert saved.read() is None


def _set(path: tuple[str | int, ...], value: object) -> Callable[[_Saved], None]:
    def edit(saved: _Saved) -> None:
        target: Any = saved.receipt
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return edit


def _drop_receipt(saved: _Saved) -> None:
    del saved.evidence[0].payload[RECEIPT_KEY]


def _plain_digest(saved: _Saved) -> None:
    saved.digest = explanation_digest(saved.explanation)


def _no_digest(saved: _Saved) -> None:
    saved.digest = None


def _second_receipt(saved: _Saved) -> None:
    saved.evidence.append(saved.evidence[0].model_copy(update={"evidence_id": "copy"}, deep=True))


def _edited_words(saved: _Saved) -> None:
    claims = saved.explanation.claims
    claims[0] = claims[0].model_copy(update={"text": "e4"})


def _edited_line(saved: _Saved) -> None:
    claims = saved.explanation.claims
    claims[1] = claims[1].model_copy(update={"line": claims[1].line[:1]})


@pytest.mark.parametrize(
    "edit",
    [
        _drop_receipt,
        _plain_digest,
        _no_digest,
        _second_receipt,
        _edited_words,
        _edited_line,
        _set(("revision",), 2),
        _set(("format",), 2),
        _set(("unknown",), 1),
        _set(("sentences",), []),
        _set(("sentences", 1, "text"), "e4"),
        _set(("sentences", 1, "premises", 0, "premise", "moment"), "unknown"),
        _set(("sentences", 1, "premises", 0, "search"), None),
    ],
)
def test_missing_or_edited_receipt_shows_no_evidence(
    positions: dict[str, Position], edit: Callable[[_Saved], None]
) -> None:
    saved = _Saved(positions[_CHECK])
    edit(saved)
    # Still a teaching lesson: the older reader must not guess at its evidence.
    assert needs_teaching_receipt(saved.digest, saved.evidence)
    assert saved.read() is None


def _other_rank(saved: _Saved) -> None:
    _set(("sentences", 1, "premises", 0, "search", "rank"), 1)(saved)


def _other_id(saved: _Saved) -> None:
    _set(("sentences", 1, "premises", 0, "search", "analysis_id"), "other-search")(saved)


def _other_field(saved: _Saved) -> None:
    _set(("sentences", 1, "premises", 0, "search", "field"), "reply_analysis_id")(saved)


def _other_position(saved: _Saved) -> None:
    saved.receipt["origin_fen"] = chess.STARTING_FEN


def _other_evidence(saved: _Saved) -> None:
    saved.receipt["evidence_id"] = "another"


def _illegal_moves(saved: _Saved) -> None:
    premise = saved.receipt["sentences"][0]["premises"][0]["premise"]
    premise["moves"] = ["a1a1"]
    claims = saved.explanation.claims
    claims[0] = claims[0].model_copy(update={"line": ("a1a1",)})


def _relinked_evidence(saved: _Saved) -> None:
    saved.evidence[0].payload["fast_analysis_id"] = "other-search"


def _unverified_searches(saved: _Saved) -> None:
    saved.verified = ()


@pytest.mark.parametrize(
    "edit",
    [
        _other_rank,
        _other_id,
        _other_field,
        _other_position,
        _other_evidence,
        _illegal_moves,
        _relinked_evidence,
        _unverified_searches,
    ],
)
def test_a_matching_digest_does_not_replace_the_search_checks(
    positions: dict[str, Position], edit: Callable[[_Saved], None]
) -> None:
    saved = _Saved(positions[_CHECK])
    edit(saved)
    saved.sign()
    assert saved.read() is None


def test_a_forced_mate_is_restored_without_searching_again(
    positions: dict[str, Position], monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = _Saved(positions[_MATE], TeachingGuard.FORCED_MATE)

    def search(*_: object, **__: object) -> None:
        raise AssertionError("Showing a lesson must not search")

    monkeypatch.setattr(forced_mate, "_Search", search)
    shown = saved.read()
    assert shown == saved.version.frames.evidence()
    assert shown is not None
    assert [premise.text for premise in shown[1].premises] == [
        "The mating line",
        "Every defence checked",
    ]


def _shorter_claim(premises: list[Any]) -> None:
    premises[1]["premise"]["detail"] = premises[1]["premise"]["detail"].replace("3", "2")


def _another_reply(premises: list[Any]) -> None:
    premises[1]["premise"]["moves"] = premises[1]["premise"]["moves"][:1]


def _cut_line(premises: list[Any]) -> None:
    moves = premises[0]["premise"]["moves"][:4]
    premises[0]["premise"]["moves"] = moves
    premises[1]["premise"] = mate_check_premise(tuple(moves)).model_dump(mode="json")


@pytest.mark.parametrize("edit", [_shorter_claim, _another_reply, _cut_line])
def test_a_mate_check_has_to_fit_its_line(
    positions: dict[str, Position], edit: Callable[[list[Any]], None]
) -> None:
    saved = _Saved(positions[_MATE], TeachingGuard.FORCED_MATE)
    edit(saved.receipt["sentences"][1]["premises"])
    line = tuple(saved.receipt["sentences"][1]["premises"][0]["premise"]["moves"])
    claims = saved.explanation.claims
    claims[1] = claims[1].model_copy(update={"line": line})
    saved.sign()
    assert saved.read() is None


def test_receipt_needs_a_named_search_and_an_unused_evidence_row(
    positions: dict[str, Position],
) -> None:
    position = positions[_CHECK]
    version = _render(position)
    unnamed = Evidence.model_validate(copy.deepcopy(position.evidence[0].model_dump()))
    del unnamed.payload["fast_analysis_id"]
    with pytest.raises(ValueError, match="does not name the search in fast_analysis_id"):
        save_teaching_receipt(version, unnamed)
    assert RECEIPT_KEY not in unnamed.payload

    item = Evidence.model_validate(position.evidence[0].model_dump())
    digest = save_teaching_receipt(version, item)
    assert save_teaching_receipt(version, item) == digest
    before = json.dumps(item.payload)
    with pytest.raises(ValueError, match="another lesson's receipt"):
        save_teaching_receipt(_render(position, revision=2), item)
    assert json.dumps(item.payload) == before
    with pytest.raises(ValueError, match="evidence its claims cite"):
        save_teaching_receipt(version, item.model_copy(update={"evidence_id": "another"}))
