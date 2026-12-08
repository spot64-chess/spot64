# Offline engine and local-model adapter checks

These tests exercise the application adapters with deterministic peers. No engine downloads, Ollama daemon, hosted API keys or GPU are required. With the project's development dependencies already installed, unset `HTTP_PROXY` and `http_proxy` in the test shell (the existing mocked-provider integration tests assume no HTTP proxy), then run from the repository root:

```sh
uv run --offline --no-sync pytest -q tests/integration/test_engine_fixture_lifecycle.py tests/integration/test_engine_line_limit.py tests/integration/test_variant_engine.py tests/integration/test_xboard_engine.py tests/unit/test_engine_trace.py tests/unit/test_variants_probe.py tests/unit/test_local_ollama.py tests/integration/test_llm_provider_mocked.py
```

The engine fixtures launch separate Python processes through platform-specific launchers in pytest's temporary directory, and use per-test command logs and environment overrides. The model tests inject in-memory HTTP peers, including streamed response bodies, instead of contacting any daemon or sending real player information.

## Coverage

| Peer | Existing coverage | Additional lifecycle coverage |
| --- | --- | --- |
| Minimal UCI (`fake_uci.py`) | Missing and bounded MultiPV, declared and unsupported variants | Cancel a search and reuse the pool checkout; exit in a search and restart on the next checkout; reject an invalid `bestmove` via the bounded search failure |
| Trace UCI (`fake_trace_uci.py`) | Captured trace formats, missing or damaged output, unsupported settings and stalled trace processes | Unchanged |
| Variant UCI (`fake_variant_uci.py`) | Declared and undeclared variants, illegal raw principal variations and parsed-move comparison | Unchanged |
| XBoard v2 | Single-line analysis, missing `setboard`, no MultiPV, variant and bot-control capability errors | Cancel an analysis and reuse the checkout; exit and restart on the next checkout |
| Local Ollama | Local catalog selection, no remote alias, strict request and response schema, timeout, byte/context/concurrency limits, cancellation and slot release | Fragmented chat body succeeds; truncated body and invalid structured claim fail; cancelling during body consumption proves stream closure, and the next request can acquire the released slot |

The peers are compatibility doubles, not models or engines whose output measures quality. The local Ollama request deliberately specifies `stream: false`; the test of fragmented HTTP bodies covers transport streaming, not incremental token generation.

The separate scripted UCI engine (`tests/fixtures/scripted_uci_engine.py`) exercises stored-game analysis and cache separation in `tests/integration/test_second_engine.py`. Its checks are not part of the offline command above: they require `SPOT64_TEST_SECOND_ENGINE` to select an executable, and the cache-separation case also needs real Stockfish.

## Separate real-engine and quality checks

For a machine with Stockfish installed and configured, the real integration smoke is independent of the fixture command:

```sh
uv run --no-sync pytest -q tests/integration/test_stockfish_pipeline.py::test_stockfish_fast_pass
```

Keep real-engine integrations and the real-model quality checks (see [narrator model evaluation](evaluation/narrator-models.md)) separate. Passing the fixture tests says nothing about playing strength, quality of explanations, available hardware, or real-engine or model performance.
