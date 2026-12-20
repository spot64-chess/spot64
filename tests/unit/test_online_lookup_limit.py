"""The process-wide cap on running online exact-result lookups."""

from __future__ import annotations

from contextlib import ExitStack

import pytest

from spot64.api.online_lookup_limit import MAX_RUNNING, LookupLimitReached, OnlineLookupLimit


def test_the_process_runs_at_most_its_cap_of_lookups_across_players() -> None:
    limit = OnlineLookupLimit(clock=lambda: 0.0)
    with ExitStack() as running:
        for index in range(MAX_RUNNING):
            running.enter_context(limit.slot(f"player-{index}"))
        with pytest.raises(LookupLimitReached), limit.slot("one-more"):
            pass
    # Every slot is free again once the lookups end.
    with limit.slot("one-more"):
        pass
