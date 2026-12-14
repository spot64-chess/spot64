# Conformance tests

Contracts that any implementation must meet, independent of one engine or model.

| File | Contract |
| --- | --- |
| `test_lesson_contract.py`, `test_lesson_spec_fixtures.py` | The lesson specification and its fixtures. |
| `test_explanation_coverage.py` | Every taxonomy code names grounded evidence. |
| `test_engine_evidence_contract.py` | The [engine evidence rules](../../docs/engine-evidence.md) catch each kind of bad engine output, with scripted engines only. |
| `test_configured_engine.py` | A configured engine follows the engine evidence rules on every probe position (`engine_probes.py`). |

Check an engine against the evidence rules by its profile's absolute path; without the variable, the Stockfish on PATH is checked:

```sh
SPOT64_CONFORMANCE_ENGINE_CONFIG=/absolute/path/to/profile.toml \
  uv run pytest -q -rs tests/conformance/test_configured_engine.py
```

`-rs` prints each skipped probe's reason: `unsupported` (the engine lacks a capability the probe needs) or `not reported` (the probe checks the score's sign and the engine sent no score). A failure names each broken rule, line and reason.
