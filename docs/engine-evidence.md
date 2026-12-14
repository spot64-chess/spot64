# Engine evidence rules

Every engine search Spot64 stores must follow the rules below, whichever engine produced it. The rules are properties of the result: whether its moves are legal, and whether its scores are well formed and agree with the board. None depends on which move an engine picks or how deep it searches, so an engine of any strength that follows them passes.

The rules apply to engine output at search time. Spot64 does not refuse a search that breaks one, and saved searches are not migrated: readers keep their own handling of bad lines in old rows (the Analysis Board drops them, lesson citations stop at the first bad move). [Analysis engines](engines.md#what-every-stored-line-contains) describes the stored line format.

## The rules

| ID | Rule | Applies |
| --- | --- | --- |
| E1 | The search is tied to the position and variant it searched, and its config records the engine name and the executable's digest. | every engine |
| E2 | When the position has a legal move, at least one line is returned, and every line's PV is a non-empty list of moves, each legal when replayed from the searched position. A null move (`0000`) breaks the rule. In a finished position, no line has a move. | every engine |
| E3 | A line has at most one score kind, `score_cp` or `score_mate`, and it is an integer. | every engine |
| E4 | Scores are from the side to move. Where the side to move is far ahead (a queen and a rook up, with no tactic against it, or a mate in 1), a reported centipawn score is positive; where every move it has allows mate, negative. Both hold with White and with Black to move. | when a score is reported |
| E5 | A reported score agrees with the board. If the side to move is checkmated, it does not win; in stalemate the score is `cp 0`; `mate 0` appears only when the side to move is checkmated; where the side to move has a mate in 1 or is mated in 1, a mate score has its sign; if the PV ends in checkmate, a mate score gives its distance (`mate 2` for a mate on the third ply, `mate -1` when the opponent mates on the second). | when a score is reported |
| E6 | At most the requested number of lines, and no more lines with moves than the position has legal moves. A reported `multipv` is the line's 1-based rank, and no two lines start with the same move. | every engine; more than one line only when it declares MultiPV |
| E7 | `wdl` is three non-negative integers. | when WDL is reported |
| E8 | `depth`, `seldepth` and `nodes` are non-negative integers. | when reported |
| E9 | A field the engine did not send is left out of the stored line, never stored as `null`, and readers treat it as unknown, never as 0 or another default. | every engine and reader |
| E10 | Every line with a score and a fully legal PV reaches the Analysis Board, and its citation replays from the searched position. | every engine |

python-chess leaves out a PV that contains an illegal or unreadable move, so an engine that sends an illegal move breaks E2 as a line with no PV. A null move reaches the stored line and breaks E2 as written.

`spot64.chess.analysis.conformance` checks E1–E3 and E5–E9 on any fresh search (`check_analysis`) or on stored lines with their root (`check_lines`). E4, the decided-position part of E5, and E10 need knowledge of the position or the explanation layer, so the conformance suite checks them.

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

`tests/conformance/test_engine_evidence_contract.py` runs the rule checks on hand-written lines, then the probes against a scripted UCI engine (`tests/fixtures/engines/fake_faulty_uci.py`): once well behaved, where every probe passes, and once per fault, where each fault breaks exactly its rule. It needs no engine:

```sh
uv run pytest -q tests/conformance/test_engine_evidence_contract.py
```
