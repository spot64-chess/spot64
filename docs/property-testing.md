# Property tests

Run the deterministic checks from the repository root:

```sh
uv run --frozen pytest -q tests/property
```

The default `ci` profile derives its examples from the tests, uses no local example database, and has no per-example deadline. The Analysis Board checks build legal positions and engine-shaped lines without an engine process or a language model.

Use `explore` for random examples, ten times the example budget and a local example database. If a run fails, use the seed printed by Hypothesis to repeat its generation with the same profile and test selection:

```sh
uv run --frozen pytest -q tests/property --hypothesis-profile=explore
uv run --frozen pytest -q tests/property --hypothesis-profile=explore --hypothesis-seed=12345
```

To keep a shrunk example after the fix, copy its JSON case from the failing test's notes into `tests/fixtures/property_regressions/<property>.jsonl`. Use a unique `name` and keep the FEN, ordered PVs and scores, and the expected outcome. For a supplied claim, keep its text, evidence reference, and any cited line. Template and SAN checks regenerate text from the saved position and PVs; the replay test's docstring describes the per-property fields.

Run `uv run --frozen pytest -q tests/property/test_property_regressions.py -k <name>` to replay the case without random generation. The replay and the generated test use the same check.
