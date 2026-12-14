# Property tests

Run the deterministic checks from the repository root:

```sh
uv run --frozen pytest -q tests/property
```

Without `--hypothesis-profile`, the property tests use deterministic CI settings: 100 examples per test unless a smaller budget is documented, no local example database, and no per-example deadline. These settings don't change the profile of other tests collected in the same run. An explicit profile, including `--hypothesis-profile=default`, takes precedence. The checks build legal positions and engine-shaped lines without an engine process or a language model. They cover Analysis Board explanations, lesson evidence and saved motif proofs, all 14 seeded detectors, and lesson claim validation and replay (including the built-in mate claim).

The grammar validator and saved-lesson replay check different authors. The grammar reads model-written prose and rejects any chess word no rule checks; replay checks a code-written lesson sentence against its saved line and stated scores. Built-in lessons never take the grammar path, so the grammar rejects some built-in lesson sentences that replay accepts, such as "The threat starts with Qb2#." `_TEMPLATE_GRAMMAR` (`tests/property/test_lesson_grounding.py`) pins the grammar's verdict, with its reason, on every sentence of every trusted lesson template: allowed mate, hanging piece, missed check, missed capture, missed direct threat and knight fork. The checks split each lesson with `sentence_ranges`, as saved-lesson replay does, and render each template from evidence the composer builds for fixed positions (`template_search` in `tests/property/strategies.py`), with and without a better move, including the allowed-mate wording for older evidence saved without `before_fen`. They fail when a new built-in sentence appears or a verdict changes, so update the table deliberately.

The board concept checks cover totality, grounding, and rank mirroring with a colour swap. Each property runs 30 CI examples per finder (300 in `explore`). The generators mix general positions and legal moves with positions and continuations for forks, skewers, discovered attacks, trapped and overloaded pieces, and weak-square entries. Position finders run on both colours where applicable; move finders sample one legal move per example. Grounding checks named pieces, who owns the pawns or defends the target, the winning capture of a second target in an overload, and the actual entry ply for a weak-square line. The static-exchange and passed-pawn helpers have no text to ground. When a finder has several valid witnesses (such as two mating rooks), mirroring must preserve the subject and concept but need not pick the same witness.

The intent group is outside this slice: `sacrifice`, `compensation`, `initiative`, `prophylaxis`, `intent_concepts`, `makes_threat`, and `is_forcing`.

Use `explore` for random examples, ten times the example budget and a local example database. If a run fails, use the seed printed by Hypothesis to repeat its generation with the same profile and test selection:

```sh
uv run --frozen pytest -q tests/property --hypothesis-profile=explore
uv run --frozen pytest -q tests/property --hypothesis-profile=explore --hypothesis-seed=12345
```

To keep a shrunk example after the fix, copy its JSON case from the failing test's notes into `tests/fixtures/property_regressions/<property>.jsonl`. Use a unique `name` and keep the FEN, ordered PVs and scores, and the expected outcome. Lesson cases also record the move played and separate searches for the positions before and after it. For a supplied claim, keep its text, evidence reference, and any cited line. Template and SAN checks regenerate text from the saved position and PVs; a `lesson_template` case with `"better": true` also names a better move the retry accepts. The replay test's docstring describes the per-property fields.

Concept cases need only the FEN, finder name, and the applicable UCI move, square, or UCI line and White-relative evaluation. A seed can additionally require a specific concept, entry square, or helper value, or with `"empty": true` that the finder finds nothing, as `weak-square-no-entry-on-fourth-rank` does.

Run `uv run --frozen pytest -q tests/property/test_property_regressions.py -k <name>` to replay the case without random generation. The replay and the generated test use the same check.
