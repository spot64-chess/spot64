# Hand-check positions

```json
{
 "commit": "2ba51dfec0b1da8ad87a52d74953ebf5c604bb8f",
 "config": {
  "expected": {
   "board_awareness.hanging_piece": [
    "Threats"
   ],
   "slow_loss (no tactical diagnosis)": [
    "King",
    "Mobility",
    "Passed pawns",
    "Pawns",
    "Pieces",
    "Space"
   ],
   "tactics.fork.knight": [
    "Threats"
   ],
   "threat_processing.allowed_mate": [
    "King",
    "King threat"
   ],
   "threat_processing.missed_capture": [
    "Threats"
   ],
   "threat_processing.missed_check": [
    "King",
    "King threat"
   ],
   "threat_processing.missed_direct_threat": [
    "Threats"
   ]
  },
  "floor": 0.1,
  "floors": [
   0.1,
   0.15,
   0.2,
   0.25
  ],
  "health": {
   "empty_quantile": 0.2,
   "full_quantile": 0.8,
   "game_from_ply": 10,
   "level_cp": 100,
   "min": 0.1,
   "trouble_cp": -300
  },
  "placeholder_code": "threat_processing.missed_capture",
  "quantiles": [
   0.8,
   0.85,
   0.9,
   0.95,
   0.975
  ],
  "step": 0.05
 },
 "config_sha256": "c24f300a95c71680cdbf33099d74b752f6e55603db2069be73bf0f606bc98b19",
 "dirty": true,
 "engines": {
  "benchmark": {
   "binary_sha256": null,
   "id_name": null,
   "network": null
  },
  "caissa": {
   "binary_sha256": "e6d59548829a81b720b9c45a5a7826da32d1433718850960a68e706ab526c551",
   "id_name": "Caissa 2.0 BMI2",
   "network": {
    "eval-ml-8-152B-spsa.pnn": "ee9f6bbb0ef6cd1f38a13cf095340968c2ad18d0fa1359d493043e61acc829fa"
   }
  },
  "null": {
   "binary_sha256": "e16866e09afd5be00990e69e3ac7b3c0794abcce133a2dd7b99f13570385b73d",
   "id_name": "Stockfish 18",
   "network": {
    "EvalFile": {
     "name": "nn-c288c895ea92.nnue",
     "sha256": "embedded"
    },
    "EvalFileSmall": {
     "name": "nn-37f18f62d772.nnue",
     "sha256": "embedded"
    }
   }
  },
  "slow": {
   "binary_sha256": "e16866e09afd5be00990e69e3ac7b3c0794abcce133a2dd7b99f13570385b73d",
   "id_name": "Stockfish 18",
   "network": {
    "EvalFile": {
     "name": "nn-c288c895ea92.nnue",
     "sha256": "embedded"
    },
    "EvalFileSmall": {
     "name": "nn-37f18f62d772.nnue",
     "sha256": "embedded"
    }
   }
  }
 },
 "inputs": {
  "benchmarks/factor_calibration/games.json": "fddd644245db8d32e5427e0bbbe0127db06194cc43b28e165c8733657619d6e5",
  "benchmarks/factor_calibration/runs/2026-12/positions.json": "9926f950ab576c3966a7f19afb0e4adc59bda7c598adf12644ce74a597a3e732",
  "benchmarks/narrator/positions-caissa.json": "99cf2d83f7db87ab0f1a6f7c26864322f77c685046c9715dd4860fbd139970c4",
  "benchmarks/narrator/positions.json": "5cc440f08f1c9b0abcffffb69ad6652eb15583b40dda585296bcec65dd95afe6"
 },
 "script": "benchmarks/factor_calibration/hand_check.py",
 "script_sha256": "2e46ca682755c51ed6511fddbfade511ed6b1011dcb25722539bdc712d62abac"
}
```

```text
== benchmark fresh80_recorded:https://lichess.org/1ronesu1:56 tactics.fork.knight
   swing -99087 cp, FEN 3k1r2/1Qp1n3/p2pq3/3P1p1r/3NP1p1/7P/PP3P2/1K2RB2 w - - 2 29, played Bxa6
   before: 
      -> 3k1r2/1Qp1n3/p2pq3/3P1p1r/3NP1p1/7P/PP3P2/1K2RB2 w - - 2 29
   played: 29. Bxa6
      -> 3k1r2/1Qp1n3/B2pq3/3P1p1r/3NP1p1/7P/PP3P2/1K2R3 b - - 0 29
   best: 29. Nxe6+
      -> 3k1r2/1Qp1n3/p2pN3/3P1p1r/4P1p1/7P/PP3P2/1K2RB2 b - - 0 29
   fact hanging pieces (before, -0.56): before L138/O0 | played L69/O69 | best L138/O0
   fact pawn storm (before, -0.13): before L-5/O77 | played L-5/O117 | best L-5/O77
== benchmark recorded:https://lichess.org/15lzmn9d:7 threat_processing.missed_direct_threat
   swing -574 cp, FEN rnbqkbnr/p3pppp/2pp4/1p1P4/2P1P3/8/PP3PPP/RNBQKBNR b KQkq - 0 4, played cxd5
   before: 
      -> rnbqkbnr/p3pppp/2pp4/1p1P4/2P1P3/8/PP3PPP/RNBQKBNR b KQkq - 0 4
   played: 4...cxd5 5. Qxd5
      -> rnbqkbnr/p3pppp/3p4/1p1Q4/2P1P3/8/PP3PPP/RNB1KBNR b KQkq - 0 5
   best: 4...bxc4 5. Bxc4
      -> rnbqkbnr/p3pppp/2pp4/3P4/2B1P3/8/PP3PPP/RNBQK1NR b KQkq - 0 5
   fact king safety (before, -1.41): before L-86/O-102 | played L-91/O184 | best L-101/O-110
   fact king attack (before, -1.1): before L40/O0 | played L43/O230 | best L33/O0
   fact hanging pieces (before, -0.67): before L0/O0 | played L0/O138 | best L0/O0
   fact king safety (best, -1.38): before L-86/O-102 | played L-91/O184 | best L-101/O-110
   fact king attack (best, -1.07): before L40/O0 | played L43/O230 | best L33/O0
   fact hanging pieces (best, -0.67): before L0/O0 | played L0/O138 | best L0/O0
== benchmark recorded:https://lichess.org/55a83jiu:49 threat_processing.missed_direct_threat
   swing -432 cp, FEN r5k1/2p5/p1qp1Qp1/8/2P1P3/8/P5PP/2R3K1 b - - 1 25, played Qd7
   before: 
      -> r5k1/2p5/p1qp1Qp1/8/2P1P3/8/P5PP/2R3K1 b - - 1 25
   played: 25...Qd7 26. Qxg6+ Qg7 27. Qxg7+ Kxg7
      -> r7/2p3k1/p2p4/8/2P1P3/8/P5PP/2R3K1 w - - 0 28
   best: 25...Qxe4
      -> r5k1/2p5/p2p1Qp1/8/2P1q3/8/P5PP/2R3K1 w - - 0 26
   fact passed pawn rank (before, -0.27): before L0/O0 | played L0/O20 | best L0/O0
   fact passed pawns (before, -0.23): before L0/O0 | played L0/O9 | best L0/O0
   fact king distance to pawns (before, -0.1): before L0/O0 | played L0/O0 | best L0/O0
   fact passed pawn rank (best, -0.27): before L0/O0 | played L0/O20 | best L0/O0
   fact passed pawns (best, -0.23): before L0/O0 | played L0/O9 | best L0/O0
   fact king distance to pawns (best, -0.1): before L0/O0 | played L0/O0 | best L0/O0
== benchmark recorded:https://lichess.org/6x5nq6qd:57 threat_processing.missed_direct_threat
   swing -369 cp, FEN 7Q/2p1kp2/3p3p/2r1p1p1/8/6P1/P2R1P1P/5RK1 b - - 1 29, played d5
   before: 
      -> 7Q/2p1kp2/3p3p/2r1p1p1/8/6P1/P2R1P1P/5RK1 b - - 1 29
   played: 29...d5 30. Qxe5+ Kd7
      -> 8/2pk1p2/7p/2rpQ1p1/8/6P1/P2R1P1P/5RK1 w - - 1 31
   best: 29...Kd7 30. Qxh6
      -> 8/2pk1p2/3p3Q/2r1p1p1/8/6P1/P2R1P1P/5RK1 b - - 0 30
   fact king attack (before, -0.58): before L0/O368 | played L0/O849 | best L0/O440
   fact king attack (best, -0.49): before L0/O368 | played L0/O849 | best L0/O440
== benchmark recorded:https://lichess.org/7rzcutsf:5 threat_processing.missed_direct_threat
   swing -201 cp, FEN rnbqkbnr/pp2pppp/3p4/2p5/2PP1B2/8/PP2PPPP/RN1QKBNR b KQkq - 1 3, played g6
   before: 
      -> rnbqkbnr/pp2pppp/3p4/2p5/2PP1B2/8/PP2PPPP/RN1QKBNR b KQkq - 1 3
   played: 3...g6 4. dxc5 Qa5+ 5. Nc3 dxc5
      -> rnb1kbnr/pp2pp1p/6p1/q1p5/2P2B2/2N5/PP2PPPP/R2QKBNR w KQkq - 0 6
   best: 3...cxd4
      -> rnbqkbnr/pp2pppp/3p4/8/2Pp1B2/8/PP2PPPP/RN1QKBNR w KQkq - 0 4
   fact piece placement (before, -0.42): before L-107/O-117 | played L-169/O-93 | best L-83/O-90
   fact weak queen (before, -0.27): before L0/O0 | played L-56/O0 | best L0/O0
   fact pawn storm (before, -0.15): before L56/O56 | played L26/O56 | best L56/O56
   fact piece placement (best, -0.4): before L-107/O-117 | played L-169/O-93 | best L-83/O-90
   fact weak queen (best, -0.27): before L0/O0 | played L-56/O0 | best L0/O0
   fact pawn storm (best, -0.15): before L56/O56 | played L26/O56 | best L56/O56
== benchmark recorded:https://lichess.org/8ok6jtv5:32 board_awareness.hanging_piece
   swing -308 cp, FEN r1b3k1/pp1p2b1/2n1p1rp/4Bp1q/3P2n1/2P2N2/PP2BPPP/RN1Q1RK1 w - - 13 17, played Bxg7
   before: 
      -> r1b3k1/pp1p2b1/2n1p1rp/4Bp1q/3P2n1/2P2N2/PP2BPPP/RN1Q1RK1 w - - 13 17
   played: 17. Bxg7 Rxg7
      -> r1b3k1/pp1p2r1/2n1p2p/5p1q/3P2n1/2P2N2/PP2BPPP/RN1Q1RK1 w - - 0 18
   best: 17. Bg3
      -> r1b3k1/pp1p2b1/2n1p1rp/5p1q/3P2n1/2P2NB1/PP2BPPP/RN1Q1RK1 b - - 14 17
   fact mobility (before, -0.36): before L163/O5 | played L100/O13 | best L155/O5
== benchmark recorded:https://lichess.org/a301qp92:21 threat_processing.missed_capture
   swing -557 cp, FEN r1bq1rk1/pp3ppp/2nb1n2/8/B2Np3/8/PPP2PPP/RNBQR1K1 b - - 1 11, played Qc7
   before: 
      -> r1bq1rk1/pp3ppp/2nb1n2/8/B2Np3/8/PPP2PPP/RNBQR1K1 b - - 1 11
   played: 11...Qc7
      -> r1b2rk1/ppq2ppp/2nb1n2/8/B2Np3/8/PPP2PPP/RNBQR1K1 w - - 2 12
   best: 11...Nxd4
      -> r1bq1rk1/pp3ppp/3b1n2/8/B2np3/8/PPP2PPP/RNBQR1K1 w - - 0 12
   fact king safety (best, -2.05): before L66/O-102 | played L63/O-102 | best L477/O-110
   fact king attack (best, -1.93): before L136/O0 | played L133/O0 | best L531/O0
== benchmark recorded:https://lichess.org/fl7asfa0:23 board_awareness.hanging_piece
   swing -302 cp, FEN 3q1rk1/p1p2ppp/Q2pbn2/2b1p1B1/4P3/2PP1N2/Pr1N1PPP/R4RK1 b - - 1 12, played Rxd2
   before: 
      -> 3q1rk1/p1p2ppp/Q2pbn2/2b1p1B1/4P3/2PP1N2/Pr1N1PPP/R4RK1 b - - 1 12
   played: 12...Rxd2 13. Nxd2
      -> 3q1rk1/p1p2ppp/Q2pbn2/2b1p1B1/4P3/2PP4/P2N1PPP/R4RK1 b - - 0 13
   best: 12...h6
      -> 3q1rk1/p1p2pp1/Q2pbn1p/2b1p1B1/4P3/2PP1N2/Pr1N1PPP/R4RK1 w - - 0 13
   fact threats (before, -0.75): before L334/O155 | played L164/O134 | best L466/O155
   fact slider on the queen (before, -0.61): before L180/O0 | played L60/O0 | best L180/O0
   fact piece placement (before, -0.37): before L-76/O-53 | played L-124/O-28 | best L-76/O-57
   fact threats (best, -1.38): before L334/O155 | played L164/O134 | best L466/O155
   fact safe pawn threats (best, -0.83): before L0/O0 | played L0/O0 | best L173/O0
   fact slider on the queen (best, -0.61): before L180/O0 | played L60/O0 | best L180/O0
== benchmark recorded:https://lichess.org/mntamgdj:7 board_awareness.hanging_piece
   swing -466 cp, FEN rnbqk2r/pppp1ppp/5n2/2b1p1B1/2B1P3/3P4/PPP2PPP/RN1QK1NR b KQkq - 2 4, played Bxf2+
   before: 
      -> rnbqk2r/pppp1ppp/5n2/2b1p1B1/2B1P3/3P4/PPP2PPP/RN1QK1NR b KQkq - 2 4
   played: 4...Bxf2+ 5. Kxf2 Nxe4+ 6. dxe4 Qxg5
      -> rnb1k2r/pppp1ppp/8/4p1q1/2B1P3/8/PPP2KPP/RN1Q2NR w kq - 0 7
   best: 4...c6
      -> rnbqk2r/pp1p1ppp/2p2n2/2b1p1B1/2B1P3/3P4/PPP2PPP/RN1QK1NR w KQkq - 0 5
   fact pawn storm (before, -0.28): before L56/O56 | played L-1/O64 | best L56/O56
   fact knight on the queen (before, -0.15): before L0/O0 | played L0/O32 | best L0/O0
   fact pawn push threats (best, -0.47): before L48/O0 | played L0/O0 | best L96/O0
   fact pawn storm (best, -0.28): before L56/O56 | played L-1/O64 | best L56/O56
   fact knight on the queen (best, -0.15): before L0/O0 | played L0/O32 | best L0/O0
== benchmark recorded:https://lichess.org/y3m3quag:35 threat_processing.missed_check
   swing -532 cp, FEN 2kr2nr/pp3ppp/2p1p3/8/3qP3/1QN2K2/PP3PPP/7R b - - 1 18, played Qf6+
   before: 
      -> 2kr2nr/pp3ppp/2p1p3/8/3qP3/1QN2K2/PP3PPP/7R b - - 1 18
   played: 18...Qf6+ 19. Ke2
      -> 2kr2nr/pp3ppp/2p1pq2/8/4P3/1QN5/PP2KPPP/7R b - - 3 19
   best: 18...Qd3+
      -> 2kr2nr/pp3ppp/2p1p3/8/4P3/1QNq1K2/PP3PPP/7R w - - 2 19
   fact king safety (before, -2.83): before L1326/O41 | played L362/O44 | best L164/O43
   fact king attack (before, -2.68): before L1195/O12 | played L283/O15 | best L25/O14
   fact pawn shelter (before, -0.25): before L100/O-50 | played L11/O-50 | best L100/O-50
== slow lichess:6GO42oZu:22 slow_loss (no tactical diagnosis)
   swing -68 cp, FEN r3k1nr/ppp2ppp/1bnPb1q1/3Q4/2B5/B1P2N2/P4PPP/RN3RK1 w kq - 1 12, played Qd3
   before: 
      -> r3k1nr/ppp2ppp/1bnPb1q1/3Q4/2B5/B1P2N2/P4PPP/RN3RK1 w kq - 1 12
   played: 12. Qd3 Qxd3 13. Bxd3
      -> r3k1nr/ppp2ppp/1bnPb3/8/8/B1PB1N2/P4PPP/RN3RK1 b kq - 0 13
   best: 12. Qb5 Bxc4 13. Qxc4 cxd6
      -> r3k1nr/pp3ppp/1bnp2q1/8/2Q5/B1P2N2/P4PPP/RN3RK1 w kq - 0 14
   fact passed pawns (before, -0.48): before L195/O0 | played L135/O0 | best L0/O0
   fact passed pawn blockade (before, -0.29): before L60/O0 | played L0/O0 | best L0/O0
   fact king proximity to passed pawns (before, -0.22): before L0/O0 | played L0/O0 | best L0/O0
   fact king attack (best, -4.26): before L26/O150 | played L0/O0 | best L990/O86
   fact king safety (best, -4.2): before L-4/O88 | played L-86/O-118 | best L920/O8
   fact king proximity to passed pawns (best, -0.22): before L0/O0 | played L0/O0 | best L0/O0
== slow lichess:8scydVYc:37 slow_loss (no tactical diagnosis)
   swing -77 cp, FEN r3r1k1/ppR2ppp/4b3/3pP3/8/3K1N2/PP3PPP/4R3 b - - 2 19, played b6
   before: 
      -> r3r1k1/ppR2ppp/4b3/3pP3/8/3K1N2/PP3PPP/4R3 b - - 2 19
   played: 19...b6
      -> r3r1k1/p1R2ppp/1p2b3/3pP3/8/3K1N2/PP3PPP/4R3 w - - 0 20
   best: 19...Rac8
      -> 2r1r1k1/ppR2ppp/4b3/3pP3/8/3K1N2/PP3PPP/4R3 w - - 3 20
   fact rook on an open file (best, -0.16): before L19/O48 | played L19/O48 | best L67/O48
== slow lichess:JS7wagnf:31 slow_loss (no tactical diagnosis)
   swing -78 cp, FEN r2qk2r/3bbp2/p1p1p3/3n3p/Q2PN1p1/6B1/PP2BPPP/R4RK1 b kq - 3 16, played f5
   before: 
      -> r2qk2r/3bbp2/p1p1p3/3n3p/Q2PN1p1/6B1/PP2BPPP/R4RK1 b kq - 3 16
   played: 16...f5
      -> r2qk2r/3bb3/p1p1p3/3n1p1p/Q2PN1p1/6B1/PP2BPPP/R4RK1 w kq - 0 17
   best: 16...c5
      -> r2qk2r/3bbp2/p3p3/2pn3p/Q2PN1p1/6B1/PP2BPPP/R4RK1 w kq - 0 17
   fact pawn shelter (before, -0.37): before L-222/O-109 | played L-222/O-32 | best L-222/O-109
   fact minor piece threats (best, -0.37): before L0/O5 | played L0/O5 | best L79/O10
   fact pawn shelter (best, -0.37): before L-222/O-109 | played L-222/O-32 | best L-222/O-109
== slow lichess:N3F2hq58:35 slow_loss (no tactical diagnosis)
   swing -42 cp, FEN r1b2rk1/pp1n2p1/4pp1p/3pP2P/5PP1/2N5/PPP5/2K1RBR1 b - - 3 18, played a6
   before: 
      -> r1b2rk1/pp1n2p1/4pp1p/3pP2P/5PP1/2N5/PPP5/2K1RBR1 b - - 3 18
   played: 18...a6
      -> r1b2rk1/1p1n2p1/p3pp1p/3pP2P/5PP1/2N5/PPP5/2K1RBR1 w - - 0 19
   best: 18...Nc5
      -> r1b2rk1/pp4p1/4pp1p/2npP2P/5PP1/2N5/PPP5/2K1RBR1 w - - 4 19
   fact outposts (best, -0.12): before L0/O0 | played L0/O0 | best L31/O0
== slow lichess:UQLHfBx3:24 slow_loss (no tactical diagnosis)
   swing -69 cp, FEN r2q1rk1/pppbn1b1/3p1ppp/3Pp3/4P2N/2P1B3/PP1N1PPP/R2QK2R w KQ - 4 13, played h3
   before: 
      -> r2q1rk1/pppbn1b1/3p1ppp/3Pp3/4P2N/2P1B3/PP1N1PPP/R2QK2R w KQ - 4 13
   played: 13. h3
      -> r2q1rk1/pppbn1b1/3p1ppp/3Pp3/4P2N/2P1B2P/PP1N1PP1/R2QK2R b KQ - 0 13
   best: 13. g4
      -> r2q1rk1/pppbn1b1/3p1ppp/3Pp3/4P1PN/2P1B3/PP1N1P1P/R2QK2R b KQ - 0 13
   fact space (best, -0.1): before L192/O112 | played L192/O112 | best L243/O141
   fact pawn storm (best, -0.1): before L56/O13 | played L51/O13 | best L73/O13
== slow lichess:Vetlg2yk:57 slow_loss (no tactical diagnosis)
   swing -100 cp, FEN 1rr5/1p2kpp1/pR2p1bp/P2p4/3P4/R1P2P2/1P4PP/5BK1 b - - 6 29, played Kd7
   before: 
      -> 1rr5/1p2kpp1/pR2p1bp/P2p4/3P4/R1P2P2/1P4PP/5BK1 b - - 6 29
   played: 29...Kd7
      -> 1rr5/1p1k1pp1/pR2p1bp/P2p4/3P4/R1P2P2/1P4PP/5BK1 w - - 7 30
   best: 29...Bc2
      -> 1rr5/1p2kpp1/pR2p2p/P2p4/3P4/R1P2P2/1Pb3PP/5BK1 w - - 7 30
   fact pawn shelter (before, -0.1): before L-170/O1 | played L-170/O86 | best L-170/O1
   fact pawn shelter (best, -0.1): before L-170/O1 | played L-170/O86 | best L-170/O1
== slow lichess:ZzASDeMz:23 slow_loss (no tactical diagnosis)
   swing -112 cp, FEN r3kb1r/1bq2pp1/p1nppn1p/1p6/3NPPP1/P1NBBQ2/1PP4P/2KR3R b kq - 5 12, played Na5
   before: 
      -> r3kb1r/1bq2pp1/p1nppn1p/1p6/3NPPP1/P1NBBQ2/1PP4P/2KR3R b kq - 5 12
   played: 12...Na5
      -> r3kb1r/1bq2pp1/p2ppn1p/np6/3NPPP1/P1NBBQ2/1PP4P/2KR3R w kq - 6 13
   best: 12...b4 13. axb4 Nxb4
      -> r3kb1r/1bq2pp1/p2ppn1p/8/1n1NPPP1/2NBBQ2/1PP4P/2KR3R w kq - 0 14
   fact minor piece threats (best, -0.37): before L62/O57 | played L10/O0 | best L87/O0
== slow lichess:e1dRPYZ5:33 slow_loss (no tactical diagnosis)
   swing -87 cp, FEN r1q2rk1/p1Q1bppp/1p6/8/3P4/4PN2/P4PPP/2R2RK1 b - - 0 17, played Qe6
   before: 
      -> r1q2rk1/p1Q1bppp/1p6/8/3P4/4PN2/P4PPP/2R2RK1 b - - 0 17
   played: 17...Qe6
      -> r4rk1/p1Q1bppp/1p2q3/8/3P4/4PN2/P4PPP/2R2RK1 w - - 1 18
   best: 17...Ba3
      -> r1q2rk1/p1Q2ppp/1p6/8/3P4/b3PN2/P4PPP/2R2RK1 w - - 1 18
   fact minor piece threats (best, -0.47): before L0/O0 | played L0/O0 | best L88/O0
== slow lichess:gxeABQRi:39 slow_loss (no tactical diagnosis)
   swing -198 cp, FEN 4rrk1/1p2q1b1/p1ppp1p1/P5Np/1P1P2nP/2P3B1/5PP1/R2QR1K1 b - - 3 20, played Qf6
   before: 
      -> 4rrk1/1p2q1b1/p1ppp1p1/P5Np/1P1P2nP/2P3B1/5PP1/R2QR1K1 b - - 3 20
   played: 20...Qf6
      -> 4rrk1/1p4b1/p1pppqp1/P5Np/1P1P2nP/2P3B1/5PP1/R2QR1K1 w - - 4 21
   best: 20...Qd7
      -> 4rrk1/1p1q2b1/p1ppp1p1/P5Np/1P1P2nP/2P3B1/5PP1/R2QR1K1 w - - 4 21
   fact knight on the queen (before, -0.15): before L16/O0 | played L16/O32 | best L16/O0
   fact threats (best, -0.65): before L73/O219 | played L66/O292 | best L73/O152
   fact knight on the queen (best, -0.15): before L16/O0 | played L16/O32 | best L16/O0
== slow lichess:hFKp2oGC:40 slow_loss (no tactical diagnosis)
   swing -63 cp, FEN r4rk1/p4ppp/bnp5/q2p4/3Pp3/P1P1P3/4NPPP/1RQ1KB1R w K - 2 21, played Nf4
   before: 
      -> r4rk1/p4ppp/bnp5/q2p4/3Pp3/P1P1P3/4NPPP/1RQ1KB1R w K - 2 21
   played: 21. Nf4 Bxf1 22. Kxf1
      -> r4rk1/p4ppp/1np5/q2p4/3PpN2/P1P1P3/5PPP/1RQ2K1R b - - 0 22
   best: 21. Ng3
      -> r4rk1/p4ppp/bnp5/q2p4/3Pp3/P1P1P1N1/5PPP/1RQ1KB1R b K - 3 21
   fact piece placement (before, -0.79): before L22/O-68 | played L-70/O13 | best L-4/O-68
   fact pawn shelter (before, -0.37): before L-222/O-222 | played L-222/O-112 | best L-222/O-222
   fact king protectors (before, -0.24): before L-14/O-76 | played L-24/O-40 | best L-22/O-76
   fact piece placement (best, -0.67): before L22/O-68 | played L-70/O13 | best L-4/O-68
   fact pawn shelter (best, -0.37): before L-222/O-222 | played L-222/O-112 | best L-222/O-222
   fact pawns on the bishop's colour (best, -0.21): before L-9/O-45 | played L0/O0 | best L-9/O-45
```
