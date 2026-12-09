# Ported records

These records were made before the project moved to this repository. The commits, file digests, branches and paths they name belong to the earlier repository, so they are not in this history and may differ from the files here. No measurement changed. A changed digest below means edits of these kinds only: the project's name, paths, ticket references, a credit line for the Stockfish Evaluation Guide in `sf11_comparison.md`, and in the same file the medians and the wording of one skip reason.

| File | SHA-256 before | SHA-256 here |
| --- | --- | --- |
| `benchmarks/factor_calibration/positions.json` | `94e254150f8ebedeed2026ee9dbc3a775d6522b9fd6c865450228748cb6dd87b` | `202224a5e17be7f2b9fd43832e7f27a12379fa4014c859b876cb8dd1b2fba7c4` |
| `tests/fixtures/factors/positions.json` | `f0002e5bbd16e78ae9185191049ed00f8bc99e81cc25af58a34ae4490979eac5` | the same |
| `tests/fixtures/factors/seg_reference.json.gz` | `cff6d03c668854b4d5b4327e1773a10512d7053d626841e436f379a78567ea3e` | the same |
| `tests/fixtures/factors/sf11_comparison.json` | `a9b92a7e0af0a3647b2dd03a865dc31b09a33626412bebaf2fb82e8e8d31379d` | the same |
| `tests/fixtures/factors/sf11_comparison.md` | `4d5195fe16a52fabdb5f867b27c3ae187ff4b5aca05a480fb87662cf9f267f93` | `6e4eac991d2c0539ff4494e744ca4db7f80bc93b87b3d753804e7d873e507bf6` |
| `tests/fixtures/factors/sf11_trace.json` | `56a6a5465464808c95cadb45cdecbdb3bb7583162cb27bb28101488ebb271f28` | `4fe0514a043c22bcec4fd049225eca0d2ccac5bc1870a0c96b855097b78d2a62` (recollected for #9; the traces are the same) |

The ported `tests/fixtures/factors/sf11_trace.json` recorded the name of the engine, but no commit, date, binary digest or positions digest. #9 collected it again with that provenance; the per-position traces did not change. The Stockfish 11 binary in `tests/fixtures/engine_traces/README.md` (SHA-256 `4d3ae69a83fe356e9a20e33bbbebbec839e7f122e9048d4a182c0a21f1049474`) reproduces the per-position traces. Fresh trace files also record the collector's commit, working tree state, eval command, and SHA-256 digests of the script, binary and positions.

The narrator positions sets that the fit reads were rebuilt here after the measurement. The report tables come out the same from them.

The calibration positions do not name the commit of their run: `provenance` in the file says what was added later.
