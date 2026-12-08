# Offline engine and local-model adapter checks

These tests exercise the application adapters with deterministic peers. No engine downloads, Ollama daemon, hosted API keys or GPU are required. With the project's development dependencies already installed, run from the repository root:

```sh
uv run --offline --no-sync pytest -q tests/integration/test_engine_fixture_lifecycle.py tests/integration/test_engine_line_limit.py tests/integration/test_variant_engine.py tests/integration/test_xboard_engine.py tests/unit/test_local_ollama.py tests/integration/test_llm_provider_mocked.py
```

The engine fixtures launch separate Python processes through platform-specific launchers in pytest's temporary directory, and use per-test command logs and environment overrides. The model tests inject in-memory HTTP peers, including streamed response bodies, instead of contacting any daemon or sending real player information.

## Coverage

| Peer | Existing coverage | Additional lifecycle coverage |
| --- | --- | --- |
| Scripted UCI and minimal UCI | Alternate engine's stored-game analysis, cache separation, missing and bounded MultiPV, declared and unsupported variants | Cancel a search and reuse the pool checkout; exit in a search and restart on the next checkout; reject an invalid `bestmove` via the bounded search failure |
| XBoard v2 | Single-line analysis, missing `setboard`, no MultiPV, variant and bot-control capability errors | Cancel an analysis and reuse the checkout; exit and restart on the next checkout |
| Local Ollama | Local catalog selection, no remote alias, strict request and response schema, timeout, byte/context/concurrency limits, cancellation and slot release | Fragmented chat body succeeds; truncated body and invalid structured claim fail; response stream closes for all three and on cancellation during body consumption; the next request can acquire the released slot |

The peers are compatibility doubles, not models or engines whose output measures quality. The local Ollama request deliberately specifies `stream: false`; the test of fragmented HTTP bodies covers transport streaming, not incremental token generation.

## Separate real-engine and quality checks

For a machine with Stockfish installed and configured, the real integration smoke is independent of the fixture command:

```sh
uv run --no-sync pytest -q tests/integration/test_stockfish_pipeline.py::test_stockfish_fast_pass
```

Keep real-engine integrations and the real-model quality checks (see [narrator model evaluation](evaluation/narrator-models.md)) separate. Passing the fixture tests says nothing about playing strength, quality of explanations, available hardware, or real-engine or model performance.
