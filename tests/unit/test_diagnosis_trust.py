from __future__ import annotations

import pytest

from spot64.learning.diagnosis import trust

CODE = "threat_processing.missed_capture"


@pytest.mark.parametrize(
    "engine,provisional",
    [
        ("Passed 2", False),
        # A build of the same version, as UCI names give it.
        ("Passed 2 ARM NEON", False),
        ("Failed 1", True),
        # Another version has no result, however close its name is.
        ("Passed 2.1", True),
        ("Passed 20", True),
        ("passed 2", True),
        ("Passed", True),
        ("Never measured", True),
        ("", True),
        (None, True),
    ],
)
def test_a_diagnosis_is_provisional_without_a_passing_result_on_its_engine(
    monkeypatch: pytest.MonkeyPatch, engine: str | None, provisional: bool
) -> None:
    monkeypatch.setattr(
        trust, "PASSED_ON", {"Passed 2": frozenset({CODE}), "Failed 1": frozenset({"other"})}
    )
    assert trust.is_provisional(CODE, engine) is provisional


def test_no_engine_passes_a_type_that_is_not_shown() -> None:
    assert all(codes <= trust.TRUSTED_CODES for codes in trust.PASSED_ON.values())
