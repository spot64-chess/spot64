# Player archives written by released versions

Each file here is a player archive exported by the code of a released Spot64 version, from data that release's own lifecycle tests seeded. None is hand-made or edited. `tests/integration/test_player_archive_versions.py` imports each one into a fresh database and checks that exporting again gives the same records.

| Release | Tag | Archive version |
|---|---|---|
| 0.1.0 | `v0.1.0` | 0 (no `archive_version`) |
| 0.2.0 | `v0.2.0` | 0 |
| 0.3.0 | `v0.3.0` | 0 |
| 0.3.2 | `v0.3.2` | 0, lesson opportunities with only `explanation_digest` |
| 0.3.4 | `v0.3.4` | 0, lesson opportunities without `explanation_sentence_proofs` |
| 0.3.5 | `v0.3.5` | 0 |
| 0.3.8 | `v0.3.8` | 1 |
| 0.3.9 | `v0.3.9` | 2 |
| 0.3.11 | `v0.3.11` | 3 |
| 0.3.16 | `v0.3.16` | 5 |

`tests/fixtures/record_player_archives.py` made them: it checks out each release tag in a temporary worktree, runs that release's own tests in its own locked environment with the `player_archive_capture.py` plugin, and keeps the first archive each test file exported. File names are the test files that exported them. Each file also records:

- `release`, `commit` and `test`: where it came from.
- `player_id` and `access_token`: the synthetic test player's, which import needs. They belong to no real player.
- `referenced_rows`: rows outside the archive that its records name by ID (built-in content, transfer positions and other players), copied from the release's test database.

Regenerate with `uv run python tests/fixtures/record_player_archives.py [RELEASE ...]`. A new release is added only when it writes a new archive version, or a shape the existing files do not cover.
