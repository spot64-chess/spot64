"""Frozen allowlist measured by the real-game precision reports.

Promote only with precision >= 0.80 and support (TP + FP) >= 10. CI checks
these declared codes, rather than silently shrinking trust on a regression.
Allowed mate is gated on fresh80 and missed capture on the trust holdout;
the three other established codes retain the original40 gate. Tactics and
motif codes use their respective holdout gates.
Search evidence is engine-derived, not independently reviewed coaching truth.

The gate is a property of the engine too. ``PASSED_ON`` names, for each engine with a
measurement of its own, the types that passed on it. A trusted type found with any other
engine is still shown, as provisional.
"""

TRUSTED_CODES: frozenset[str] = frozenset(
    {
        "board_awareness.hanging_piece",
        "threat_processing.missed_check",
        "threat_processing.missed_capture",
        "threat_processing.missed_direct_threat",
        "threat_processing.allowed_mate",
        "tactics.fork.knight",
    }
)

# By the start of the engine's UCI name; builds of one version share a result. Stockfish 19
# recorded the gates above. docs/evaluation/engine-gate.md measured the shipped engines, and
# tests/unit/test_engine_gate.py keeps their rows equal to its recordings.
PASSED_ON: dict[str, frozenset[str]] = {
    "Stockfish 19": TRUSTED_CODES,
    "Stockfish 18": TRUSTED_CODES,
    "Caissa 2.0": TRUSTED_CODES,
}


def is_provisional(code: str, engine_name: object) -> bool:
    """Whether ``code`` has no passing result on the engine with this UCI name."""
    if not isinstance(engine_name, str):
        return True
    return not any(
        code in codes and f"{engine_name} ".startswith(f"{engine} ")
        for engine, codes in PASSED_ON.items()
    )


# Archive validation checks eligibility at award, not the current product policy.
# Never shrink this history on demotion: persisted awards/credits are immutable.
HISTORICALLY_TRUSTED_CODES: frozenset[str] = frozenset(
    {
        "board_awareness.hanging_piece",
        "threat_processing.missed_check",
        "threat_processing.missed_capture",
        "threat_processing.missed_direct_threat",
        "threat_processing.allowed_mate",
        "tactics.fork.knight",
    }
)
