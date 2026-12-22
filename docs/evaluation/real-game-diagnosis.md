# Real-game diagnosis measurement

This report measures engine-derived diagnosis agreement, not independent coach review or teaching efficacy. Every measurement on this page used Stockfish 19, which Spot64 does not ship; [the gate on the shipped engines](engine-gate.md) is measured separately. Commit IDs cited for original40 and fresh80 refer to the project's private provenance record.

## Method

The source is the [January 2013 Lichess CC0 archive](https://database.lichess.org/standard/lichess_db_standard_rated_2013-01.pgn.zst), compressed SHA256 `aa40b3671fa3cf1072eb182892cd90b0e1e003a4a5943492f64b77e7f3fd1635`. Qualifying games have error-free PGN, both Elo ratings 600–1600 inclusive and at least 20 plies. The recorder verifies the compressed archive, selects qualifying games in source order, and uses Stockfish 19 with one thread, 16 MB hash and a reset before each position. Fast searches use 10,000 nodes; focused reply and independent deep source searches use 1,000,000 nodes, MultiPV 4. The synthetic reference game at the end of `recorded.json` is excluded from real-game precision.

Each registered detector is evaluated in isolation through the production detector and arbitration path, without competing-cause suppression. The reference uses the first deep source and reply PVs, not fast outcomes, composer evidence, detector predicates or Lichess puzzle-theme labels. Support is TP + FP; precision is TP / (TP + FP). The gate requires **precision >= 0.80 and support >= 10**, independently for each declared code and corpus.

Run the recorded-only gate with `uv run python -m spot64.learning.evaluation.real_games --check`. It launches no engine. The three established material/check codes retain their original40 gate; allowed mate uses fresh80, missed capture uses the trust holdout, and tactics and motif codes use their respective holdouts. Saved-input capability markers are not evidence of product trust. Persisted awards and trust-at-award snapshots are immutable; new lessons, observations, credits, patterns and practice targets observe current product trust.

Each row counts correct predictions (TP), incorrect predictions (FP) and missed cases (FN).
For precision, the sample size is the number of predictions for that mistake type.
The report gives a two-sided 95% Wilson score interval for TP successes in TP + FP
binomial trials. It treats predictions as independent, including predictions from the same
game. With zero predictions, both precision and the interval are unavailable. The trust
gate uses the observed precision and support. The interval describes sampling uncertainty.

## Original40 development results

Preregistration commit: `334f70a`. The first 40 qualifying games are stored in `tests/fixtures/real_games/recorded.json` (SHA256 `c7dc5fd62964b3401bccba6087703154ae9872182b3c0c9f49af0e90f68b255d`) and `real_games.pgn` (SHA256 `746f4daa743872e697b8780b3ff8681f51f4b06b730c8498cc3d6b33dd88ef05`).

The initial allowed-mate development measurement used only the first deep source and reply PVs and `score_mate`. A positive reply mate-in-1–3 score, legal reply PV ending with the mover checkmated, and absent or strictly positive source mate score constitute a reference positive; zero or negative source mate scores exclude an already forced mate. A prior avoidable mating threat is not exclusionary. The reference incidence was 11 eligible score pairs, all legally replaying to checkmate. The recorded-only gate passed for the four declared codes at this measurement.

| Code | Precision | Support | TP | FP | FN | Meets trust gate |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `board_awareness.hanging_piece` | 0.896 | 77 | 69 | 8 | 12 | yes |
| `threat_processing.missed_check` | 0.867 | 30 | 26 | 4 | 11 | yes |
| `threat_processing.missed_capture` | 0.862 | 65 | 56 | 9 | 25 | yes |
| `threat_processing.missed_direct_threat` | 0.893 | 121 | 108 | 13 | 25 | yes |
| `tactics.fork.knight` | 1.000 | 5 | 5 | 0 | 5 | no |
| `tactics.pin` | 0.056 | 36 | 2 | 34 | 0 | no |
| `tactics.overloaded_defender` | 0.048 | 84 | 4 | 80 | 0 | no |
| `calculation.stopped_too_early` | 0.342 | 225 | 77 | 148 | 36 | no |
| `opening.delayed_development` | 0.119 | 67 | 8 | 59 | 3 | no |
| `positional.king_safety_neglect` | 0.407 | 81 | 33 | 48 | 12 | no |
| `threat_processing.allowed_mate` | **0.733** | **15** | **11** | **4** | **0** | **no** |

After the source-depth correction, original40 replay produced allowed mate TP 11, FP 0, FN 0 (precision 1.000, support 11). The four other then-established codes retained their gates: hanging piece 69/77; missed check 26/30; missed capture 56/65; missed direct threat 106/118. Confirmed-mate material suppression assertions passed. These are development results, not an independent allowed-mate trust sample. The evidence for the four original false positives is below.

## Fresh80 results

Preregistration commit: `c4490fa`. The checksum-verified archive yielded precisely qualifying ordinals 41–120: 80 games, 5,116 plies, 866 candidate moves. No extension or early stopping occurred. The separate fixture `fresh80_recorded.json` has SHA256 `3bb73c22eca1906da3570a27f119e3948254987af53ec7328d5cfd30792a3539`; `fresh80_real_games.pgn` has SHA256 `858de447e6494b2618711953c77f5319a05246f4c26629de203c454b8c20eb8b`. The original fixtures were not rewritten.

| Code | Precision | Support | TP | FP | FN | Meets numeric gate |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `board_awareness.hanging_piece` | 0.914 | 140 | 128 | 12 | 27 | yes |
| `threat_processing.missed_check` | 0.907 | 75 | 68 | 7 | 21 | yes |
| `threat_processing.missed_capture` | 0.759 | 112 | 85 | 27 | 45 | no |
| `threat_processing.missed_direct_threat` | 0.871 | 225 | 196 | 29 | 55 | yes |
| `tactics.fork.knight` | 0.857 | 7 | 6 | 1 | 6 | no |
| `tactics.pin` | 0.036 | 84 | 3 | 81 | 0 | no |
| `tactics.overloaded_defender` | 0.000 | 140 | 0 | 140 | 0 | no |
| `calculation.stopped_too_early` | 0.309 | 459 | 142 | 317 | 74 | no |
| `opening.delayed_development` | 0.167 | 84 | 14 | 70 | 0 | no |
| `positional.king_safety_neglect` | 0.466 | 189 | 88 | 101 | 36 | no |
| `threat_processing.allowed_mate` | **1.000** | **42** | **42** | **0** | **0** | **yes** |

After #316, a check the learner played is no longer reported as a missed check. Development replay (`real_games --check`) then gives missed check 25 TP, 4 FP, 12 FN on original40 (precision 0.862, support 29) and 68 TP, 6 FP, 21 FN on fresh80 (precision 0.919, support 74). The trust holdout is unchanged at 61/64, and every gate still passes. On original40 the change appears as one more false negative, not one fewer false positive. The deep reference has the same defect: it labels `ui2g2idg:59` a missed check although Black played `Qc2+`, the reference line's own first move. The fresh80 change removes the false positive `am10l4s5:66` (`Nf5+` played). The recorded results above stay as measured.

Allowed mate passes the fresh80 gate (42/42) and confirmed-mate material suppression passed in both corpora. Other fresh80 code rows are descriptive, not new trust decisions. In particular, missed capture's 0.759 precision motivates a separate holdout. After requiring actual omission of the fast capture, fresh80 development replay under the original reference gave 84 TP, 24 FP (precision 0.778, support 108); the original40 capture result remained 56/65.

The corrected detector evidence and allowed-mate reference share the same recorded 1,000,000-node source search. Fresh80 precision cannot detect errors in that shared source-side proof, including the mechanism underlying the original four false positives. The reference's reply-side agreement is not independent evidence of the correctness of the source-side conclusion.

### Original40 and fresh80 missed-capture disagreement attribution

The taxonomy describes missed capture as failing to take a hanging or underdefended enemy piece. Its operational fast evidence requires a legal first-PV capture, a >=200 cp swing and positive local and full-line material gains; the hypothesis does not assert that the move is unique. The independent reference applies the material tests to the first deep source PV, not the fast recommendation. Neither disagreement over the first move nor a finite-PV endpoint proves the fast capture loses.

The following cases precede the played-capture identity correction. Categories are mutually exclusive, in order: I = recommended capture actually played; R = deep search chooses a different first move (including an even exchange); E = same first capture but its deep local exchange is non-positive; L = same profitable local capture but no net gain at the deep PV endpoint. These identify recorded search/label mechanisms, not independent coach judgments.

| Mechanism | Original40 FP | Fresh80 FP |
| --- | ---: | ---: |
| I: player already took the recommended piece | 0 | 3 |
| R: different deep root move | 3 | 8 |
| E: deep recapture/exchange removes local profit | 1 | 3 |
| L: local profit, no net gain at deep PV endpoint | 5 | 13 |
| **Total** | **9** | **27** |

Ply is one-based.

| Corpus | Lichess game / ply | Fast capture → deep move | Cause |
| --- | --- | --- | --- |
| original40 | fiv37vzi / 43 | Rxh7 → Rxh7 | L |
| original40 | 15lzmn9d / 20 | bxc4 → bxc4 | L |
| original40 | 15lzmn9d / 36 | axb5 → axb5 | L |
| original40 | 7hvhc1t7 / 15 | cxb4 → Bxc8 | R |
| original40 | 7hvhc1t7 / 17 | Bxg4 → Bxg4 | E |
| original40 | 8dqmtc5l / 29 | Nxf6 → Bxf6 | R |
| original40 | 8dqmtc5l / 102 | Kxd6 → Qc3 | R |
| original40 | fwbxa5oz / 42 | Nxh5 → Nxh5 | L |
| original40 | m6c8eqiw / 80 | dxe4 → dxe4 | L |
| fresh80 | grcc15yt / 98 | Kxa2 → Kc1 | R |
| fresh80 | cnw6r6h7 / 37 | Rxd6 → Bxb5 | R |
| fresh80 | 3qlyk55t / 13 | gxf5 → Nh3 | R |
| fresh80 | 3qlyk55t / 14 | hxg3 → hxg3 | L |
| fresh80 | vn6b4jr8 / 35 | Rfxd6+ → Rfxd6+ | L |
| fresh80 | vwa8ajti / 66 | Qxc5 → Qxc5 | L |
| fresh80 | vwa8ajti / 75 | Rxd6 → Rxd6 | L |
| fresh80 | g0cm4yme / 49 | bxc3 → bxc3 | L |
| fresh80 | g0cm4yme / 61 | gxf3 → gxf3 | L |
| fresh80 | ancngao7 / 51 | Qxd5 → Qxd5 | E |
| fresh80 | lvgg5cfk / 30 | Bxe4 → Bxe4 | L |
| fresh80 | hgu2kah6 / 83 | Kxg5 → Ke4 | I |
| fresh80 | 09zsd09k / 53 | Kxh8 → Nd4 | I |
| fresh80 | q3p670dv / 21 | dxe6 → dxe6 | E |
| fresh80 | ayxflpm0 / 29 | Bxb7 → Bxb7 | L |
| fresh80 | pihdkfmj / 65 | Rxc5 → Rxc5 | E |
| fresh80 | gdzmxd4k / 74 | Rxh3 → Rxh3 | L |
| fresh80 | ut4hjj1c / 53 | Qxg7 → a4 | R |
| fresh80 | 5v7aj9ul / 65 | bxc6 → bxc6 | L |
| fresh80 | 5v7aj9ul / 66 | Qxf4+ → Re2 | R |
| fresh80 | gtpziea4 / 22 | Nxf5 → Na6 | R |
| fresh80 | 0wav2qbp / 16 | Rxa6 → Rxa6 | L |
| fresh80 | hbzk28yq / 63 | axb5 → axb5 | L |
| fresh80 | hbzk28yq / 64 | bxa4 → b4 | I |
| fresh80 | hbzk28yq / 66 | gxh5 → a3 | R |
| fresh80 | uoit0jvt / 48 | Rxa3 → Rxa3 | L |
| fresh80 | kibzjl88 / 43 | dxc6 → d6 | R |

The identity correction excludes the three I cases without requiring agreement with the deep first move or tuning thresholds against the other disagreements. The remaining mechanisms describe limitations of the finite operational reference.

## Trust holdout

Original40 and fresh80 are development data for missed capture, not evidence for this trust decision. The reference independently requires the deep first capture to have been omitted: if legal replay produces the actual after-position, it withholds the missed-capture label. The original oracle used for original40 and fresh80 is unchanged. The amended `trust_holdout_reference_labels` does not call the composer or detector. The development game `0wav2qbp`, ply 17 (`exf6`), demonstrates why the omission condition matters: the fast capture differs but the deep capture was played.

Select exactly qualifying ordinals 121–200 and verify the complete established Site-ID prefix (original40 and fresh80). Record once at the committed preregistration revision with `uv run python scripts/record_diagnosis_reference.py SOURCE.pgn.zst --trust-holdout`. The recorder captures HEAD, refuses a dirty frozen tree or existing output, and writes `trust_holdout_recorded.json` and `trust_holdout_real_games.pgn`. Pin the full preregistration SHA in `TRUST_HOLDOUT_PREREGISTRATION` before replay. Apply the precision and support gate to missed capture independently; report all code rows and suppression checks. Do not tune, extend, or repeat the selection.

### Trust holdout measured result

Preregistration commit: `f388d968c2eb86d186bd14c61c6ff126e1fc0c49`. The checksum-verified source yielded exactly qualifying ordinals 121–200: 80 games, 4,946 plies, 798 candidate moves, with Stockfish 19, one thread, 16 MB hash and the search limits above. The original40 and fresh80 Site-ID prefixes were verified. One uninterrupted recording run took 4,278 seconds; no hand-selection, extension, early stopping or outcome filtering occurred. These ordinals had been exposed to an earlier measurement of the same detectors, so this recording is not a first look at them.

`trust_holdout_recorded.json` has SHA256 `626d637c96d471bfe03212398b02473f9beb9d7a7e63a943e2372c51f4d106b8`; `trust_holdout_real_games.pgn` has SHA256 `958ee8358bff5d271788225eb03b0977d80921b395cd41d0843fcce3e5e7cd16`.

| Code | Precision | Support | TP | FP | FN | Meets numeric gate |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `board_awareness.hanging_piece` | 0.882 | 127 | 112 | 15 | 30 | yes |
| `threat_processing.missed_check` | 0.953 | 64 | 61 | 3 | 28 | yes |
| `threat_processing.missed_capture` | **0.839** | **93** | **78** | **15** | **29** | **yes** |
| `threat_processing.missed_direct_threat` | 0.826 | 195 | 161 | 34 | 65 | yes |
| `tactics.fork.knight` | 0.750 | 4 | 3 | 1 | 2 | no |
| `tactics.pin` | 0.046 | 65 | 3 | 62 | 1 | no |
| `tactics.overloaded_defender` | 0.020 | 152 | 3 | 149 | 0 | no |
| `calculation.stopped_too_early` | 0.300 | 407 | 122 | 285 | 81 | no |
| `opening.delayed_development` | 0.138 | 80 | 11 | 69 | 3 | no |
| `positional.king_safety_neglect` | 0.349 | 195 | 68 | 127 | 25 | no |
| `threat_processing.allowed_mate` | 1.000 | 36 | 36 | 0 | 0 | yes |

**Decision: missed capture is trusted**, from the trust holdout alone: precision 78/93 = 0.839, support 93, under the omission reference. The other three established codes keep their original40 gates and allowed mate keeps its fresh80 gate; the other rows are descriptive, not trust samples. The `hangingPiece` practice mapping includes missed capture.

## Tactics holdout

Preregister revision `tactics-holdout-v1` in `learning/evaluation/tactics_holdout_protocol.py`. Select exactly qualifying ordinals 201–280, verify the Site-ID prefix through ordinal 200, and freeze the detector, composer, reference and arbitration source bytes by SHA256. Run `uv run python scripts/record_diagnosis_reference.py SOURCE.pgn.zst --tactics-holdout` at the committed preregistration. The recorder captures HEAD, refuses dirty frozen files and existing outputs, and stores `tactics_holdout_recorded.json` and `tactics_holdout_real_games.pgn`. Pin the full preregistration SHA and both artifact digests in `TACTICS_HOLDOUT_MEASUREMENT` before replay.

The candidate threshold remains 150 cp; each motif requires a swing of at least 200 cp. The unchanged deep reference uses only the first separately searched million-node source and reply PVs. A knight fork (not an all-piece fork) requires material gain and a knight attacking two enemies worth at least a minor piece, or the king. A pin requires positive full-line gain, a newly pinned non-king enemy piece, and its capture in the PV. Overload requires positive full-line gain, a non-king defender guarding at least two attacked friendly non-king pieces, and capture of at least two of those pieces in the PV. Geometric pin/overload detector evidence alone is not proof of these stricter reference labels.

Report TP, FP, FN, support, precision and verdict separately for `tactics.fork.knight`, `tactics.pin` and `tactics.overloaded_defender`. No changes to detectors, references, thresholds or selection after measuring; no pooling, extension or repeated recording.

### Tactics holdout measured result

Preregistration commit: `f388d968c2eb86d186bd14c61c6ff126e1fc0c49` (revision `tactics-holdout-v1`). The checksum-verified source yielded exactly qualifying ordinals 201–280: 80 games, 4,493 plies, 787 candidate moves. The Site-ID prefix through ordinal 200 was verified. The single recording run completed all 80 games in 7,846 seconds; the decompressor's broken-pipe message records the intentional stop after the fixed prefix. No detector, reference, threshold or selection changed after the preregistration commit. These ordinals had been exposed to an earlier measurement of the same detectors, so this recording is not a first look at them.

`tactics_holdout_recorded.json` has SHA256 `68a6c2cbe8a8230f844e85265769d4057e9ade88648a4357ecf63ae6d398b50c`; `tactics_holdout_real_games.pgn` has SHA256 `653cbc0d643af543d8fff47ea130146a2705686648024276e8a2721e40040622`.

| Code | TP | FP | FN | Support (TP+FP) | Precision | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `tactics.fork.knight` | 9 | 1 | 5 | 10 | 0.900 | pass; knight fork is trusted |
| `tactics.pin` | 2 | 76 | 2 | 78 | 0.026 | fail; hidden |
| `tactics.overloaded_defender` | 6 | 140 | 0 | 146 | 0.041 | fail; hidden |

The fork result is exactly at the minimum emitted support, not a high-coverage or human-validated claim. No additional games were consumed to raise support, and the gate was not weakened for pin or overloaded defender despite their emitted support. The other codes on this holdout are descriptive: hanging piece 120/130 (0.923), missed check 45/46 (0.978), missed capture 69/83 (0.831), missed direct threat 186/207 (0.899), allowed mate 21/21 (1.000), stopped too early 157/414, delayed development 23/161, king-safety neglect 49/150.

Offline replay pins both fixture digests, the exact preregistration SHA, every frozen protocol field and revision, the game count and disjoint Site identities.

## Motif holdout

The [motif holdout protocol](motif-holdout-protocol.md) preregisters revision `motif-holdout-v1`, including the operational references for `tactics.skewer`, `tactics.discovered_attack` and `tactics.back_rank`. Select exactly qualifying ordinals 361–440; ordinals 281–360 are consumed and excluded. Verify the established Site-ID prefixes through ordinal 280. The source freeze lists SHA256 digests for every frozen implementation file. At preregistration compute those digests from raw file bytes, then commit the freeze and sources before selecting or searching.

Record once with `uv run python scripts/record_diagnosis_reference.py SOURCE.pgn.zst --motif-holdout --preregistration-commit FULL_SHA`. Artifacts are `motif_holdout_recorded.json`, `motif_holdout_real_games.pgn` and `motif_holdout_manifest.json`; their independently pinned measurement identity includes the protocol and freeze hashes. A bounded manifest finalization operation may recover only publication of the same complete digest-bound outputs, never resume or repeat a search. Replay fails closed until `MOTIF_HOLDOUT_MEASUREMENT` is pinned. Report every motif's individual precision, support, TP, FP, FN and verdict; derive trust solely from that declared gate.

### Motif holdout measured result

Preregistration commit: `d1cb51c59dd8f273c319fe356cb2a26ec5f83b4f` (revision `motif-holdout-v1`). The checksum-verified source yielded exactly qualifying ordinals 361–440 after skipping ordinals 281–360: 80 games, 5,223 plies, 729 candidate moves. The Site-ID prefixes through ordinal 280 were verified and no selected identity overlaps an earlier corpus. The single recording run completed all 80 games in 3,861 seconds and published the manifest automatically. These ordinals had been exposed to an earlier measurement of the same detectors, so this recording is not a first look at them.

| Identity | Value |
| --- | --- |
| Preregistration | `d1cb51c59dd8f273c319fe356cb2a26ec5f83b4f` |
| `motif_holdout_recorded.json` SHA256 | `9677855c7e544a489864f03ab58cce0b6ec6fb541adf7f9a9275ee48073b2be1` |
| `motif_holdout_real_games.pgn` SHA256 | `a8c82c5b12f9d1615be8c3c6ba045b10fc5fbfaa37752404c627775b73b01353` |
| `motif_holdout_manifest.json` SHA256 | `21552abc457b2a3fb3707d6150060070a608d8904e7f2d5cf18edf3e7b14c6c7` |
| Protocol SHA256 | `e9ab8ec9e0834fccdd2774c4915a70be113e531c07ac6a80f3bd140f09600b2a` |
| Frozen source manifest SHA256 | `fddba7eb7f921e2982147514398b36918d8c7e150ec5d8cc617d276882309b19` |

| Code | TP | FP | FN | Support (TP+FP) | Precision | 95% Wilson interval | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `tactics.skewer` | 1 | 0 | 1 | 1 | 1.000 | [0.207, 1.000] | Insufficient support |
| `tactics.discovered_attack` | 0 | 0 | 0 | 0 | Unavailable | Unavailable | Insufficient support |
| `tactics.back_rank` | 0 | 0 | 0 | 0 | Unavailable | Unavailable | Insufficient support |

No motif code passes, so none enters current trust, historical trust, recurring Patterns, training lessons or puzzle weak-skill weighting. Knight fork trust from the tactics holdout and its theme mapping are unchanged. A below-gate result does not authorize another sample or rule tuning. These are engine-derived operational-reference results, not human-coach validation or evidence of learning improvement.

## Compensated recaptures: development replay (#358)

New hanging-piece diagnoses exclude a recapture of the piece the learner just moved if that move took a piece of equal or greater material value. This does not excuse leaving a different piece hanging, even if the full line gains material. Saved lessons keep their original reply-exchange proof and are not re-diagnosed.

The five pinned recordings were replayed offline with `uv run --frozen python -m spot64.learning.evaluation.real_games --check`, before the change at `884b38b067c667c07a4bda0764daf89a04995e31` and after applying the recapture rule. The last two hanging-piece rows are not printed by `--check`; they were obtained from `measure` on those same recordings. The reference labels, recordings and trust thresholds are unchanged. This is a development replay, not a new holdout or trust decision. Recall is TP / (TP + FN).

| Corpus | TP / FP / FN before → after | Support before → after | Precision before → after | Recall before → after | Numeric gate |
| --- | --- | --- | --- | --- | --- |
| Original40 | 69 / 8 / 12 → 58 / 8 / 23 | 77 → 66 | 0.896 → 0.879 | 0.852 → 0.716 | pass → pass |
| Fresh80 | 128 / 12 / 27 → 113 / 11 / 42 | 140 → 124 | 0.914 → 0.911 | 0.826 → 0.729 | pass → pass |
| Trust holdout | 112 / 15 / 30 → 99 / 12 / 43 | 127 → 111 | 0.882 → 0.892 | 0.789 → 0.697 | pass → pass |
| Tactics holdout | 120 / 10 / 19 → 103 / 8 / 36 | 130 → 111 | 0.923 → 0.928 | 0.863 → 0.741 | pass → pass |
| Motif holdout | 106 / 9 / 30 → 93 / 9 / 43 | 115 → 102 | 0.922 → 0.912 | 0.779 → 0.684 | pass → pass |

Both runs passed the declared trust gates and confirmed-mate material suppression. No other printed row changed. The unchanged oracle starts after the learner's move and labels 69 of the 75 removed emissions positive. Hanging-piece trust remains based on original40, where no false positives were removed and measured recall fell from 0.852 to 0.716.

Of the 589 original emissions, 39 favoured the learner if the played move was included. The new rule removes 26 of those 39 (3, 5, 6, 9 and 3 by corpus), plus 39 even full lines and 10 that favoured the opponent later in the line. The immediate trade, not the material after later moves, decides whether the recapture is excluded.

| Game / ply | Before FEN | Played move | Recorded reply (UCI) | Full-line net | Hanging-piece verdict |
| --- | --- | --- | --- | ---: | --- |
| [m6c8eqiw](https://lichess.org/m6c8eqiw) / 80 | `r7/4k3/4bp2/3p1Rp1/Pp2P1P1/1P1p4/3R4/5K2 b - - 0 40` | `Bxf5` | `e4f5 e7d6` | +2 | Excluded: bishop took a rook and was recaptured |
| [7dn33ypj](https://lichess.org/7dn33ypj) / 43 | `r7/ppq4Q/3kpp2/2p1n1N1/3b4/2N3P1/PP3P1P/R4RK1 w - - 2 22` | `Qxc7+` | `d6c7 g5e6 c7d7 e6f4 a8h8 c3e4 e5f3 g1g2 h8h2 g2f3` | +3 | Excluded: queen took a queen and was recaptured |
| [wkc0hzao](https://lichess.org/wkc0hzao) / 52 | `1r3rk1/3q1ppp/4p3/1b1nP3/3PQ3/bR2BN2/3N1PPP/1R4K1 b - - 11 26` | `Nxe3` | `e4e3 a3e7 d4d5 e6d5 f3d4 e7c5 d2f3 c5d4 f3d4` | +1 | Excluded: knight took a bishop and was recaptured |
| [8dqmtc5l](https://lichess.org/8dqmtc5l) / 56 | `7k/1p3pp1/3N3p/p2b1B2/6n1/4P1PN/P2P1n1P/6KR b - - 3 28` | `Bxh1` | `h3f2 g4f2 g1f2 h1d5 a2a3 d5c6 e3e4 b7b5` | +2 | Kept: a separate knight hangs on f2 |
| [9eowgcah](https://lichess.org/9eowgcah) / 44 | `1qR2rk1/1p1nbppp/p3p3/8/Q2PNP2/1P2P3/P2B2PP/R5K1 b - - 0 22` | `Rxc8` | `a4d7 c8c7` | +2 | Kept: a separate knight hangs on d7 |
| [ayxflpm0](https://lichess.org/ayxflpm0) / 10 | `rnb1kb1r/pppp1ppp/5q2/4N3/2B1n3/5P2/PPPP2PP/RNBQK2R b KQkq - 0 5` | `Qxe5` | `f3e4 e5e4` | +1 | Kept: a separate knight hangs on e4 |

## Exact original40 allowed-mate false-positive evidence

All PVs below are the exact first recorded UCI PV. Ply is one-based; `move_index` is zero-based. Fast searches use 10,000 nodes; references use 1,000,000 nodes, MultiPV 4. An absent mate score means that the recording has `score_cp` instead. Each deep label below is negative because the mover was already forced-mated before playing the move.

### `8dqmtc5l`, ply 126 (`move_index` 125), Black `63...Ke8`

Game: <https://lichess.org/8dqmtc5l>. Before FEN: `3k4/6K1/4P3/8/4Q3/8/8/8 b - - 2 63`.

- Fast before: `score_mate` absent, `score_cp = -1455`, PV `d8e7 e4g6 e7d6 g6f7 d6e5 e6e7 e5d4 f7f4 d4c5 f4f2 c5b5 e7e8q b5b4`.
- Fast after: `score_mate = +2`, PV `e4a4 e8d8 a4d7`.
- Deep before: `score_mate = -4`, PV `d8c8 e6e7 c8b8 e7e8q b8a7 e8a8 a7b6 e4c6`.
- Deep after: `score_mate = +2`, PV `e4a4 e8d8 a4d7`.

### `iwdxjr8a`, ply 55 (`move_index` 54), White `28.Qxf7`

Game: <https://lichess.org/iwdxjr8a>. Before FEN: `1k1r4/ppp2p1Q/3p4/3P4/4P3/P7/2q2Pr1/3RK3 w - - 0 28`.

- Fast before: `score_mate` absent, `score_cp = -1007`, PV `d1d2 c2c1 e1e2 g2f2 e2f2 c1d2 f2g1 d2d4 g1h2`.
- Fast after: `score_mate = +1`, PV `g2g1`.
- Deep before: `score_mate = -8`, PV `d1d2 c2c4 d2d1 d8e8 a3a4 e8e4 h7e4 c4e4 e1d2 g2f2 d2c3 f2c2 c3b3 e4c4 b3a3 c2a2`.
- Deep after: `score_mate = +1`, PV `g2g1`.

### `0sara2m9`, ply 26 (`move_index` 25), Black `13...Rb8`

Game: <https://lichess.org/0sara2m9>. Before FEN: `r3kbnr/1Q3ppp/p1n1p3/8/2P5/2N1BN2/PP2PPPP/2KR1B1R b kq - 0 13`.

- Fast before: `score_mate` absent, `score_cp = -2176`, PV `c6d4 b7a8 e8e7 f3d4 h7h6 a8a7 e7f6 c3d5 f6g6`.
- Fast after: `score_mate = +1`, PV `b7d7`.
- Deep before: `score_mate = -6`, PV `c6d4 b7a8 e8e7 d1d4 e6e5 a8d8 e7e6 d8d5 e6f5 d5e5 f5g6 e5g5`.
- Deep after: `score_mate = +1`, PV `b7d7`.

### `0sara2m9`, ply 32 (`move_index` 31), Black `16...Ne7`

Game: <https://lichess.org/0sara2m9>. Before FEN: `1Q3bnr/5ppp/p3pk2/8/2P5/2N1BN2/PP2PPPP/2KR1B1R b - - 0 16`.

- Fast before: `score_mate` absent, `score_cp = -2257`, PV `h7h6 b8e5 f6g6 e5e4 f7f5 e4e6 g8f6 f3e5 g6h7 e6f5 h7g8 f5e6 g8h7 f2f4 f8b4 e6f5 h7g8`.
- Fast after: `score_mate = +2`, PV `b8e5 f6g6 e5g5`.
- Deep before: `score_mate = -6`, PV `f8d6 b8d6 h7h6 e3d4 f6g6 d6g3 g6h5 g3h4 h5g6 h4g4 g6h7 g4g7`.
- Deep after: `score_mate = +2`, PV `b8e5 f6g6 e5g5`.

## Compensated recaptures: corrected reference replay (#366)

The corrected hanging-piece reference uses the learner's recorded move and the first deep reply. It withholds the label only if the reply takes the piece that just moved and that move captured a piece worth at least as much as the moving piece was worth before the capture. A different piece left hanging still counts. The reference does not read detector or composer evidence. The missed-capture omission rule still applies only to the trust holdout, and the separate motif reference is unchanged.

The same five pinned corpora were replayed offline with the detector from #367. Run `uv run --frozen python -m spot64.learning.evaluation.real_games --check`; use `measure` on `TACTICS_HOLDOUT_CORPUS` and `MOTIF_HOLDOUT_CORPUS` for the two descriptive rows the CLI does not print. The historical reference functions and the recordings remain unchanged. The old-reference column reproduces the post-fix results from #367 (`ce32a76a325b548da09e48c07a4775e397d1ee29`); the new column records a separate measurement, not a new holdout. The check evaluates the declared precision and support thresholds, not fixed counts.

| Corpus | TP / FP / FN old → corrected | Support | Precision old → corrected | Recall old → corrected | Numeric gate |
| --- | --- | ---: | --- | --- | --- |
| Original40 | 58 / 8 / 23 → 58 / 8 / 10 | 66 | 0.879 → 0.879 | 0.716 → 0.853 | pass → pass |
| Fresh80 | 113 / 11 / 42 → 113 / 11 / 21 | 124 | 0.911 → 0.911 | 0.729 → 0.843 | pass → pass |
| Trust holdout | 99 / 12 / 43 → 99 / 12 / 23 | 111 | 0.892 → 0.892 | 0.697 → 0.811 | pass → pass |
| Tactics holdout | 103 / 8 / 36 → 103 / 8 / 12 | 111 | 0.928 → 0.928 | 0.741 → 0.896 | pass → pass |
| Motif holdout | 93 / 9 / 43 → 93 / 9 / 22 | 102 | 0.912 → 0.912 | 0.684 → 0.809 | pass → pass |

The corrected reference removes 99 false negatives without changing any prediction or other code's counts. No trust decision changes: hanging-piece trust still uses Original40, and the other four rows are descriptive. The declared gates and confirmed-mate material suppression passed. The higher measured recall reflects the reference correction, not a detector change or evidence of better teaching.

## Played checks: corrected reference replay (#326)

The corrected missed-check reference requires the learner to have played a different move from the winning check at the start of the deep line. For example, at move index 59 in <https://lichess.org/ui2g2idg>, Black played `Qc2+` (`a4c2`), the reference line's first move, so the check was not missed. The reference uses the recorded move and deep line, not detector or composer evidence. The recapture correction and the trust holdout's missed-capture rule are unchanged.

The same five pinned corpora were replayed offline with the recapture-corrected reference from `aeb0d33` and with the additional played-check correction. Run `uv run --frozen python -m spot64.learning.evaluation.real_games --check`; use `measure` on `TACTICS_HOLDOUT_CORPUS` and `MOTIF_HOLDOUT_CORPUS` for the two descriptive missed-check rows the CLI does not print. The historical reference functions, recordings and previous results remain unchanged.

| Corpus | TP / FP / FN old → corrected | Support | Precision old → corrected | Recall old → corrected | Numeric gate |
| --- | --- | ---: | --- | --- | --- |
| Original40 | 25 / 4 / 12 → 25 / 4 / 11 | 29 | 0.862 → 0.862 | 0.676 → 0.694 | pass → pass |
| Fresh80 | 68 / 6 / 21 → 68 / 6 / 20 | 74 | 0.919 → 0.919 | 0.764 → 0.773 | pass → pass |
| Trust holdout | 61 / 3 / 28 → 61 / 3 / 24 | 64 | 0.953 → 0.953 | 0.685 → 0.718 | pass → pass |
| Tactics holdout | 45 / 1 / 30 → 45 / 1 / 29 | 46 | 0.978 → 0.978 | 0.600 → 0.608 | pass → pass |
| Motif holdout | 31 / 2 / 14 → 31 / 2 / 13 | 33 | 0.939 → 0.939 | 0.689 → 0.705 | pass → pass |

The corrected reference removes eight false negatives without changing any prediction, other code's counts or trust decision. Missed-check trust still uses Original40; the other four rows are descriptive. The declared gates and confirmed-mate material suppression passed. The higher measured recall reflects the reference correction, not a detector change or evidence of better teaching.
