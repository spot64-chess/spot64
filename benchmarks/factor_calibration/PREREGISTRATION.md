# Factor calibration run of 2026-12 (issue #7): preregistered method

This file states the method before any recording. The run records new calibration positions in this repository, refits `FACTOR_CONFIG` and `HEALTH_SCALE` in `src/spot64/explanations/factor_facts.py`, and hand-checks 20 positions. The method is the one of the ported study (`docs/evaluation/factor-calibration.md`); this run adds full provenance and a resumable recording.

## Inputs

| Input | Path | SHA-256 |
|---|---|---|
| Slow-loss games (20 games, 60 candidates, 189 null candidates) | `benchmarks/factor_calibration/games.json` | `fddd644245db8d32e5427e0bbbe0127db06194cc43b28e165c8733657619d6e5` |
| Narrator benchmark set (`benchmark`) | `benchmarks/narrator/positions.json` | `5cc440f08f1c9b0abcffffb69ad6652eb15583b40dda585296bcec65dd95afe6` |
| Caissa set (`caissa`) | `benchmarks/narrator/positions-caissa.json` | `99cf2d83f7db87ab0f1a6f7c26864322f77c685046c9715dd4860fbd139970c4` |

No game is added or removed. No new download is made.

## Engine and limits

| Item | Value |
|---|---|
| Binary | `~/.local/bin/stockfish`, Stockfish 18, SHA-256 `e16866e09afd5be00990e69e3ac7b3c0794abcce133a2dd7b99f13570385b73d`, both networks embedded |
| Search limit | 1,000,000 nodes per search, MultiPV 4 |
| Resources | 1 thread, 16 MB hash, a fresh process per search, at most 16 searches at a time |
| Searches per candidate | 2: before the move and after it |
| Wall time | no time limit; the search deadline is one day, so a pause (SIGSTOP) never ends a search |

## Selection

- `slow`: a candidate is kept when the Stockfish swing is at least 40 cp.
- `null`: a null candidate is kept when the swing is within ±25 cp and the played move is not Stockfish's best move.
- Each kept position goes through `compose_candidate_evidence`, every registered detector and `arbitrate_diagnoses`, as the analysis job does.

## Fitting rule

- Thresholds: for each group, the smallest multiple of 0.05 pawns, at least the floor, that at most a share `1 - q` of the absolute null changes reach. All parts are pooled for the part default; a part above the default gets its own value.
- `q` is the value in 0.8, 0.85, 0.9, 0.95, 0.975 with the largest separation (mistakes with a fact minus null moves with a fact; first on a tie). The floor is 0.10; 0.15, 0.20 and 0.25 are reported for comparison.
- Health scale: `full` is the 80th percentile of the healthy values, `empty` the 20th percentile of the values in trouble, rounded outward to 0.05 and at least 0.10 from 0. Healthy: level positions (±100 cp) and quiet null points. Trouble: -300 cp or less and the `played` point of slow mistakes.
- The code of this rule is `benchmarks/factor_calibration/calibrate.py` at the preregistration commit.

## Hand check

`hand_check.py` picks 10 evenly spaced positions with a fact from the `benchmark` set and 10 from the `slow` set. Each fact gets one verdict: **cause** (it names the reason the engine line shows), **secondary** (true on the board, another reason decides) or **noise** (it does not explain the line).

## Decision rule

- If `calibrate.py --check` passes on the new records, the constants stay.
- If it fails, the fitted values replace `FACTOR_CONFIG` or `HEALTH_SCALE` in a separate commit, with the report as evidence.

## Outputs

All in `benchmarks/factor_calibration/runs/2026-12/`, recorded from a clean committed tree:

| File | Content |
|---|---|
| `positions.json` | the `slow` and `null` positions; `provenance` (commit, dirty flag, script, games and config SHA-256) and `engine` (binary SHA-256, networks) |
| `calibrate.json` | the fit, the health scale, the report tables and the facts per position; `provenance` with the commit, the input, config and engine digests |
| `hand-check.md` | the 20 hand-check positions, with the same `provenance` |

Expectation stated before the run: the binary is the one of the ported study, so the positions and the fit are expected to match the ported records except for detector rule labels. Every difference is reported.
