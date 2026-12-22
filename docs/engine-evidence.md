# Engine evidence rules

**Specification:** version 1. It changes only as [Changing a specification](../CONTRIBUTING.md#changing-a-specification) says.

Every engine search Spot64 stores must follow the rules below, whichever engine produced it. The rules are properties of the result: whether its moves are legal, and whether its scores are well formed and agree with the board. None depends on which move an engine picks or how deep it searches, so an engine of any strength that follows them passes.

The rules apply to engine output at search time. Spot64 does not refuse a search that breaks one, and saved searches are not migrated: readers keep their own handling of bad lines in old rows (the Analysis Board drops them, lesson citations stop at the first bad move). [Analysis engines](engines.md#what-every-stored-line-contains) describes the stored line format.

## The rules

| ID | Rule | Applies |
| --- | --- | --- |
| E1 | The result is tied to the position and variant that was asked for, and its config records the engine name, the digest (`sha256:` and 64 hex digits) of the executable that ran, and the number of lines asked for. | every engine |
| E2 | When the position has a legal move, at least one line is returned, and every line's PV is a non-empty list of moves, each legal when replayed from the searched position. A null move (`0000`) breaks the rule. In a finished position, no line has a move. | every engine |
| E3 | A line has at most one score kind, `score_cp` or `score_mate`, and it is an integer. | every engine |
| E4 | Scores are from the side to move. Where the side to move is far ahead (a queen and a rook up, with no tactic against it, or a mate in 1), a reported centipawn score is positive; where every move it has allows mate, negative. Both hold with White and with Black to move. | when a score is reported |
| E5 | A reported score agrees with the board. In a finished position (no legal move: checkmate, stalemate or a variant's own end, such as a king on the hill), the score agrees with python-chess's result: the side that lost does not win, the side that won does not lose, and a draw scores `cp 0`. `mate 0` appears only in a finished position, and there it fits a win or a loss, since UCI has no `mate -0` and Fairy-Stockfish sends `mate 0` for both; where the side to move has a mate in 1 or is mated in 1, a mate score has its sign; if the PV ends in checkmate, a mate score gives its distance (`mate 2` for a mate on the third ply, `mate -1` when the opponent mates on the second). | when a score is reported |
| E6 | At most the requested number of lines, and no more lines with moves than the position has legal moves. A reported `multipv` is the line's 1-based rank, and no two lines start with the same move. | every engine; more than one line only when it declares MultiPV |
| E7 | `wdl` is three non-negative integers. | when WDL is reported |
| E8 | `depth`, `seldepth` and `nodes` are non-negative integers. | when reported |
| E9 | A field the engine did not send is left out of the stored line, never stored as `null`, and readers treat it as unknown, never as 0 or another default. | every engine and reader |
| E10 | Every line with a score and a fully legal PV reaches the Analysis Board as itself, in order, with its moves and score, and its citation names this search, the line's rank, moves and score, and replays from the searched position. | every engine |

The stored lines are what python-chess kept, not what the engine sent, and E2 checks those. python-chess drops a UCI PV that contains an illegal move from that `info` update and logs it, so the line has no PV, or keeps an earlier PV beside the update's new score. The checks read python-chess's log during the search (`unreadable_pvs`) and count each dropped PV against E2. A null move reaches the stored line and breaks E2 as written.

A search for more than one line keeps its lines from one point in the search. python-chess keeps each line's latest report, and an engine that reports each line as it finishes (Caissa does) can be stopped part-way through an iteration, leaving lines from two depths that may start with the same move. Spot64 follows the reports as they arrive and stores the final lines when no two start with the same move; Stockfish reports every line together, so its lines are always stored as python-chess keeps them. Otherwise it stores the latest point in the search where every line was present and none repeated another's first move. If there was no such point, it stores the final lines without the ones that repeat an earlier line's first move, with `multipv` renumbered, so the search returns fewer lines than were asked for. E6 then holds for every engine.

E2 cannot see what python-chess discards without a report. A UCI PV ends silently at the first token that is not written as a move (`d2d4 e7e9` is kept as `d2d4`), and XBoard PVs are kept up to their first illegal move without a report. A pass therefore proves that every stored line is legal, not that every token the engine sent was. The same holds for the other fields: python-chess drops a score, WDL, depth or node count it cannot read. In an engine's first update for a line, E3, E7 and E8 then see that field as not reported; in a later update the line keeps the value from the earlier one, so they check that value instead. python-chess's reports name no search, so a capture covers every search made while it is open; captures cannot overlap, and the suite runs its probes one at a time.

`spot64.chess.analysis.conformance` checks E1–E3 and E5–E9 on any fresh search (`check_analysis`, given the searched position when the caller knows it) or on stored lines with their root (`check_lines`). Without the searched position, E1 can only check that the result names a root. The engine's digest, the lines asked for, E4, the decided-position part of E5, and E10 need the engine profile, the position or the explanation layer, so the conformance suite checks them.

### What every engine must support

An engine must start over UCI or XBoard and return a legal PV for a single-line search limited by nodes. Everything else is optional:

- several lines (MultiPV);
- WDL;
- chess variants (`UCI_Variant`);
- the evaluation trace;
- strength controls (`Skill Level`, `UCI_LimitStrength`);
- XBoard's `setboard`.

An engine that lacks one gets an `EngineCapabilityError` from the feature that needs it, and the suite reports **unsupported**, never a violation. Spot64 reports a search that overruns its deadline the same way (reason `timeout`), so the suite does too.

## The conformance suite

`tests/conformance/engine_probes.py` searches a fixed set of probe positions through Spot64's own adapter, at the review node budget, as game analysis does. Each probe runs with White to move and again on its colour-mirrored copy with Black to move:

| Probe | Lines | What it checks |
| --- | ---: | --- |
| `start` | 4 | Line count, ranks and distinct first moves. |
| `queen-and-rook-up` | 1 | E4: the score is positive for the side to move. |
| `mate-in-1` | 1 | E4/E5: the side to move wins. |
| `mated-in-1` | 1 | E4/E5: the side to move loses (its only move allows mate). |
| `one-legal-move` | 4 | E6: one line with moves, although four were requested. |
| `castling` | 1 | Kiwipete: legal castling and other special moves in the PV. |
| `en-passant-and-promotion` | 4 | Legal en passant and promotions in the PV. |
| `checkmated` | 1 | E2/E5 in a finished position. |
| `stalemate` | 1 | E2/E5 in a drawn finished position. |

A probe ends in one of four states:

| State | Meaning |
| --- | --- |
| pass | The result follows every rule. |
| violation | A rule is broken; the result names each rule, line and reason. |
| unsupported | The engine lacks a capability the probe needs (an `EngineCapabilityError`, with its reason). |
| not reported | The probe checks the score's sign, and the engine sent no score. |

Any other exception fails the test as an error. Optional fields a line left out (score, WDL, depth, seldepth, nodes) are listed with each result, never counted as violations.

### Check an engine

`tests/conformance/test_configured_engine.py` runs every probe against one engine, selected by its profile as a user selects it. `SPOT64_CONFORMANCE_ENGINE_CONFIG` takes the profile's absolute path; without it, the built-in Stockfish profile runs the Stockfish on PATH. A probe that is unsupported or not reported is skipped with its reason (`-rs` prints them); a violation fails with each rule, line and reason. With no engine the tests skip, except in CI, where they fail. CI runs them against Stockfish 18 on Linux, and on macOS when the macOS job runs.

```sh
SPOT64_CONFORMANCE_ENGINE_CONFIG=$PWD/config/engines/compat/linux/lc0.toml \
  uv run pytest -q -rs tests/conformance/test_configured_engine.py
```

The [engine compatibility set](engines.md#engine-compatibility-set) checks every analysis each Spot64 feature searches, as it is made, against E1–E3 and E5–E9 and python-chess's reports of dropped PVs, for every engine in one run. A feature with a broken rule is recorded as `violation`, even when a later search failed. The bot ladder and the Skill Level opponent search only to choose a move, which is never stored as an analysis, so the rules do not cover those searches.

### The rule checks and scripted engines

`tests/conformance/test_engine_evidence_contract.py` runs the rule checks on hand-written lines, then the probes against a scripted UCI engine (`tests/fixtures/engines/fake_faulty_uci.py`): once well behaved, where every probe passes, and once per fault, where each fault breaks exactly its rule. The two faults that repeat a first move pass, because the search keeps lines without the repeat (see [the rules](#the-rules)). It needs no engine:

```sh
uv run pytest -q tests/conformance/test_engine_evidence_contract.py
```

CI runs it with the Python tests on Linux and macOS, and in the Desktop workflow's smoke job on macOS, Windows and Linux, the only Python engine check CI runs on Windows.
