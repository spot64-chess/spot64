# Spot64 roadmap

Roadmap version 7 · 2026-12-26 · baseline Spot64 0.2.0

This roadmap describes how Spot64 is expected to grow. It is a growth plan, not a release schedule: waves order the work by dependency and carry no dates. Each item is written so that one person can pick it up, study the code involved, plan the work and take it to completion. A visual version with a filterable feature explorer is in [roadmap.html](roadmap.html); GitHub shows that file as source, so open it from a checkout or from the project's pages site.

## Contents

1. [Vision](#1-vision)
2. [Principles every item keeps](#2-principles-every-item-keeps)
3. [Architecture](#3-architecture)
4. [Workflow](#4-workflow)
5. [Waves](#5-waves)
6. [Feature checklist](#6-feature-checklist)
7. [How to pick up an item](#7-how-to-pick-up-an-item)
8. [Outside this plan](#8-outside-this-plan)
9. [Earlier item IDs](#9-earlier-item-ids)
10. [Roadmap changes](#10-roadmap-changes)

## 1. Vision

Spot64 is a free, open-source chess coach that runs on the player's own computer. A player's own games are the curriculum: each game is analysed by a chess engine, the evidence is stored, recurring mistakes are diagnosed, and the mistakes that pass a planned measurement become lessons whose answers are checked and whose reviews are scheduled. Spot64 grows along that loop. Every feature in this roadmap brings more games and positions into the loop, makes the evidence richer or easier for anyone to check, widens what can be diagnosed, explains positions with claims that trace back to evidence, adds ways to practise that record their attempts, measures learning honestly, or carries a player's work into documented formats, other devices and other tools.

## 2. Principles every item keeps

1. **The engine and the board decide chess facts.** Language models only word them, and a deterministic explanation always exists.
2. **Nothing leaves the player's machine without an explicit action,** and declining never reduces function.
3. **A new diagnosis reaches players only after it passes a measurement planned in advance.** Today that gate is precision of at least 0.80 with at least 10 supporting cases. The next version asks for the lower end of the 95% interval to reach 0.80 (P3.M1.F01).
4. **Statistics show sample sizes, intervals and "not enough data" states.** No claim that training raises a rating without a study designed to show it.
5. **Everything a player or author creates exports to a documented, versioned format.** 
6. **The code, data, content and model weights the project produces are open.** 

## 3. Architecture

Spot64 is one desktop application today: a shell starts a local server bound to the loopback address, the client talks to it over the local interface, and all player data lives in one database on the player's machine. The plan keeps that local core and adds provider contracts, optional open data packs and more than one surface around it.

```mermaid
flowchart TB
    classDef today fill:#ffffff,stroke:#333333,color:#111111
    classDef planned fill:#e3fff0,stroke:#176246,color:#111111
    classDef waiting fill:#ffffff,stroke:#a63732,color:#111111,stroke-dasharray: 5 4
    subgraph surfaces["Surfaces"]
        desk["Desktop app"]:::today
        comp["Phone or tablet companion on the local network<br/>P7.M3.F01"]:::planned
        tools["Other local tools through a stable interface<br/>P6.M2.F01"]:::planned
    end
    subgraph core["Learning loop"]
        loop["Analysis, diagnosis, lessons, scheduling"]:::today
        expl["Explanations from fact sheets, with evidence links<br/>P4.M1.F02, P4.M2.F01"]:::today
        report["Trainer report and study plan<br/>P3.M3.F01, P5.M1.F01"]:::planned
    end
    subgraph providers["Providers"]
        eng["Any configured analysis engine, exact endings<br/>P1.M1.F01, P1.M1.F04"]:::today
        llm["Optional local language model"]:::today
        human["Human-move model<br/>P1.M1.F05"]:::waiting
        plug["Plugins and third-party detectors<br/>P6.M2.F02, P6.M2.F03"]:::planned
    end
    subgraph data["Data on the player's machine and optional open packs"]
        db["Local database and versioned archive<br/>P6.M1.F01"]:::today
        bench["Public benchmarks and labelled corpus<br/>P3.M1.F01, P3.M1.F02"]:::planned
        stats["Rating-band statistics pack<br/>P3.M4.F03"]:::planned
        packs["Course packs and community index<br/>P6.M1.F03, P6.M3.F02"]:::planned
    end
    desk --> loop
    comp --> loop
    tools --> loop
    loop --> eng
    loop --> plug
    loop -.-> human
    expl -.-> llm
    loop --> db
    plug -.-> bench
    report -.-> stats
    report -.-> packs
```

White boxes exist today, green boxes are planned, and the dashed red box waits on a decision. Dashed arrows are optional components or downloads the player starts. Item IDs refer to the feature checklist.

## 4. Workflow

The loop a game follows today, from left to right, with the main planned additions to each stage below it.

```mermaid
flowchart LR
    classDef planned fill:#e3fff0,stroke:#176246,color:#111111
    wIn["Play, or import games"]
    wAn["Analyse every move, flag large swings"]
    wEv["Store evidence with its position"]
    wDx["Diagnose: only trusted mistake types continue"]
    wEx["Explain: template first, checked wording if used"]
    wLe["Serve a lesson with three hint levels"]
    wVe["Verify the answer on the server"]
    wUp["Update mastery and the review schedule"]
    wIn --> wAn
    wAn --> wEv
    wEv --> wDx
    wDx --> wEx
    wEx --> wLe
    wLe --> wVe
    wVe --> wUp
    wInp0["Bulk file import, saved accounts<br/>P2.M1.F01, P2.M1.F02"]:::planned
    wIn -.- wInp0
    wAnp0["Background analysis queue, expected score<br/>P1.M2.F02, P1.M1.F03"]:::planned
    wAn -.- wAnp0
    wEvp0["Replayable evidence check<br/>P1.M2.F03"]:::planned
    wEv -.- wEvp0
    wDxp0["Public benchmark, more trusted types<br/>P3.M1.F01, P3.M2.F01"]:::planned
    wDx -.- wDxp0
    wExp0["Grounded claim text, explain any position<br/>P4.M1.F01, P4.M2.F02"]:::planned
    wEx -.- wExp0
    wLep0["Daily and weekly plan<br/>P5.M1.F01"]:::planned
    wLe -.- wLep0
    wUpp0["Transfer probes, results dashboard<br/>P5.M6.F01, P5.M6.F03"]:::planned
    wUp -.- wUpp0
```

## 5. Waves

Waves order the work by dependency and by how much can be done at once: no feature starts before the features it requires are finished. They are not release dates. A feature marked Ready can be picked up at any time, whatever wave it sits in.

| Wave | Theme | When it is complete | Items |
|---:|---|---|---|
| 1 | Reproducible measurement and verifiable builds | Evaluation results sit beside their methods, independent coaches have reviewed the diagnoses blind, releases publish attestations and a component list, every screen is checked in the build and signed off after a first-time reader has gone through it, and the full server test suite runs on all three operating systems. | P3.M1.F03, P3.M1.F04, P7.M1.F01, P7.M5.F01, P7.M5.F02, P7.M6.F16 |
| 2 | An experimental coach and tests anyone can check | Players can switch on the experimental coach in Game Review. It stays off by default. Anyone can re-run the diagnosis benchmark, and unseen positions test whether training carries over. | P3.M1.F01, P4.M1.F06, P5.M6.F01 |
| 3 | Lessons with a choice of tone and checked facts | Lessons say why a move was a mistake in the chosen tone. A blind test decides whether the new coach becomes the default. Chess statements trace to checked facts, losses use expected score, and stored analysis follows written rules. | P1.M1.F03, P1.M3.F01, P4.M1.F01, P4.M1.F05 |
| 4 | Clearer diagnoses, analysis in the background and verifiable releases | Diagnosis names and coverage are clear. Background analysis makes room for work the player is waiting for, and stored analysis follows a retention policy. The Windows installer carries a publisher signature, and licences, project marks and specification changes have documented rules. | P1.M2.F01, P1.M2.F02, P3.M2.F04, P6.M4.F01, P7.M1.F04 |
| Later | Not yet placed in a wave | Ordered by dependency only | 62 items |

### The longest dependency chain

These items form the longest chain of required dependencies still to be built. A delay to any of them delays everything after it in the chain.

```mermaid
flowchart LR
    classDef crit fill:#ffe8d6,stroke:#c2410c,color:#111111,stroke-width:2px
    P4_M1_F01["P4.M1.F01<br/>Grounded claim text"]:::crit
    P4_M3_F01["P4.M3.F01<br/>Narrator benchmark"]:::crit
    P4_M3_F04["P4.M3.F04<br/>Open narrator model with its recipe"]:::crit
    P4_M1_F01 --> P4_M3_F01
    P4_M3_F01 --> P4_M3_F04
```

### Items that unblock the most work

| Item | Unblocks directly | Unblocks in total | Status |
|---|---:|---:|---|
| P1.M1.F01 Full engine output from any configured engine | 9 | 33 | Done |
| P1.M1.F02 Line provenance and replay | 6 | 17 | Done |
| P1.M2.F02 Background analysis queue | 4 | 14 | Ready |
| P1.M1.F03 Expected score as the common unit | 5 | 12 | Ready |
| P7.M6.F01 Four text sizes | 6 | 12 | Done |
| P4.M1.F02 Fact sheets | 7 | 11 | Done |
| P3.M1.F04 Independent blind review of diagnoses | 2 | 10 | Ready |
| P6.M1.F05 Concept ontology | 4 | 9 | Done |
| P7.M6.F02 Words about the next move | 4 | 9 | Done |
| P3.M1.F01 Public diagnosis benchmark | 6 | 8 | Ready |

## 6. Feature checklist

One line per feature: `ID Title: outcome · Depends on · Size`. A dependency marked (required) must be finished before the feature can start; one marked (helpful) makes the work easier but does not hold it up. Sizes: **S** about one week of focused work; **M** about three weeks; **L** about six weeks; **XL** about twelve weeks. A box is ticked when the feature is merged and released.

### P1 · Evidence core

Engine output, stored evidence and the checks that keep both correct.

#### P1.M1 · Engine contract

What the app asks of an analysis engine and what it stores from the answer.

- [x] **P1.M1.F01** Full engine output from any configured engine: Every stored line keeps its complete variation, score, depth, node count and line index, whichever engine the profile selects, so later features can cite exactly what the engine found. · Depends on: none · Size: M
- [x] **P1.M1.F02** Line provenance and replay: Each stored line records the position it starts from and the search that produced it, and the validator replays it from there, so any line can be cited and checked. · Depends on: P1.M1.F01 (required) · Size: M
- [ ] **P1.M1.F03** Expected score as the common unit: Review, hints, accuracy and reports express a loss as expected score instead of raw engine units, using the engine's own win, draw and loss estimate where it reports one. · Depends on: P1.M1.F01 (required) · Size: M
- [x] **P1.M1.F04** Exact endgame results: An optional tablebase download gives review, drills and detectors the exact result of positions with few pieces. · Depends on: none · Size: M
- [ ] **P1.M1.F05** Human-move model provider: An optional pack supplies how often players in a rating band choose each move, for opponents and difficulty estimates. · Depends on: none · Size: L · Waiting on a decision: a licence for the model weights

#### P1.M2 · Evidence store and scale

Keeping stored analysis bounded, resumable and re-checkable as game counts grow.

- [ ] **P1.M2.F01** Evidence retention and compaction: Stored engine output follows a configurable retention policy, so the database stays bounded after large imports. · Depends on: none · Size: M
- [ ] **P1.M2.F02** Background analysis queue: A resumable queue with priorities, progress, pause and cancel analyses thousands of games in the background without slowing play. · Depends on: none · Size: M
- [ ] **P1.M2.F03** Replayable evidence check: One command re-runs any stored diagnosis from its recorded engine identity, options and limits, and reports whether the result still agrees. · Depends on: P1.M1.F01 (required), P1.M1.F02 (required) · Size: M

#### P1.M3 · Correctness

Written invariants and automated tests that make the deterministic core hard to get wrong.

- [ ] **P1.M3.F01** Evidence invariants and conformance suite: The rules every stored analysis must satisfy are written down and shipped as a test suite that any engine profile or build can be run against. · Depends on: P1.M1.F01 (required), P1.M1.F02 (helpful) · Size: M
- [x] **P1.M3.F02** Generated-input tests for the validator and detectors: Randomly generated positions, lines and claims exercise the explanation validator and every detector, so whole classes of error are caught before release. · Depends on: none · Size: M
- [ ] **P1.M3.F03** Cross-engine and cross-platform agreement checks: The same positions run through several engines on all three operating systems, and a report shows where verdicts differ. · Depends on: P1.M1.F01 (required), P1.M3.F01 (helpful) · Size: M

### P2 · Review and analysis

Bringing games in, studying a position and reviewing a finished game.

#### P2.M1 · Game intake

More ways to bring games in, and to find them again.

- [ ] **P2.M1.F01** Bulk game file import: One file with hundreds or thousands of games imports with duplicate detection and visible background progress. · Depends on: P1.M2.F01 (required), P1.M2.F02 (required) · Size: M
- [ ] **P2.M1.F02** Saved accounts and incremental sync: Saved online usernames fetch only new games on request, beyond today's limit of 50 games per import. · Depends on: P1.M2.F02 (helpful) · Size: M
- [ ] **P2.M1.F03** Game library and position search: Games filter by opening, result, date, opponent, source and lesson status, and a position search finds every own game that reached it. · Depends on: none · Size: L

#### P2.M2 · Analysis board

Deeper engine detail on any position.

- [ ] **P2.M2.F01** Deep lines and continuous analysis: Lines show at full length with per-line detail, and analysis keeps deepening inside a visible budget until paused. · Depends on: P1.M1.F01 (required) · Size: M
- [ ] **P2.M2.F02** Threats, exact endings and export with lines: A toggle shows what the opponent threatens, small endings show their exact result, and a saved game file carries engine lines and evaluations. · Depends on: P1.M1.F01 (required), P1.M1.F04 (helpful) · Size: M

#### P2.M3 · Reviewing a game

What a player takes away from one reviewed game.

- [ ] **P2.M3.F01** Move labels with published definitions: Every move label has a written definition, including labels for strong moves such as the only move that holds. · Depends on: P1.M1.F03 (helpful) · Size: M
- [ ] **P2.M3.F02** Game takeaways: Each reviewed game ends with a short summary of what decided it, the top lesson and a link to practise it, with optional narration. · Depends on: P4.M1.F02 (helpful) · Size: M
- [ ] **P2.M3.F03** Guided walk-through and annotate-first review: Step through a game stopping only on chosen kinds of move, or mark the critical moments yourself before the engine's view is shown. · Depends on: P2.M3.F01 (helpful) · Size: M

### P3 · Diagnosis and player model

Finding recurring mistakes, measuring how well they are found, and modelling what a player knows.

#### P3.M1 · Measurement

Public measurements that decide which diagnoses players may see.

- [ ] **P3.M1.F01** Public diagnosis benchmark: A published, versioned benchmark with fixed positions, protocols and precision per mistake type that anyone can re-run with one command. · Depends on: P3.M1.F04 (helpful) · Size: M
- [ ] **P3.M1.F02** Open labelled corpus: A reproducible pipeline samples public-domain games by rating band, analyses them deeply and publishes verified labelled positions with a data card. · Depends on: P3.M1.F01 (required), P1.M2.F02 (required) · Size: L
- [ ] **P3.M1.F03** Evaluation records on the main branch: The engine, narrator and factor studies are re-run and their result tables published beside their methods. · Depends on: none · Size: M
- [ ] **P3.M1.F04** Independent blind review of diagnoses: Two independent chess coaches name the main cause of real mistakes without seeing Spot64's label, and the agreement is published. · Depends on: none · Size: S

#### P3.M2 · Detectors

Widening the set of mistake types that become lessons.

- [ ] **P3.M2.F01** More trusted tactical patterns: Pins, skewers, discovered attacks, back-rank weaknesses and overloaded defenders become lessons once each passes the planned measurement. · Depends on: P3.M1.F01 (required), P3.M1.F02 (helpful) · Size: L
- [ ] **P3.M2.F02** Further tactical detectors: Double attack, removing the defender, deflection, trapped piece, in-between move, missed defence and promotion tactics gain detectors, each held to the same gate. · Depends on: P3.M1.F02 (required) · Size: L
- [ ] **P3.M2.F03** Diagnosis beyond tactics: Unpunished opponent mistakes, failed conversions and time-pressure collapses get working definitions and their own gates. · Depends on: P1.M1.F03 (required), P3.M1.F01 (required) · Size: L
- [ ] **P3.M2.F04** Diagnosis names, order and coverage: Each diagnosis has a name that says what happened, a declared order decides which one is shown, and a game says how many of its big mistakes Spot64 could explain. · Depends on: P3.M1.F04 (helpful) · Size: S
- [ ] **P3.M2.F05** Exact endgame mistakes: A move that changes the exact result of a small endgame is diagnosed as such, with the proof beside it. · Depends on: P1.M1.F04 (required), P3.M1.F01 (required) · Size: M

#### P3.M3 · Trainer report

A report across all of a player's games.

- [x] **P3.M3.F01** Recurring-weakness report: Recurring errors across all imported games show counts, rates, intervals and not-enough-data states, each linked to practice. · Depends on: P2.M1.F01 (helpful) · Size: M
- [ ] **P3.M3.F02** Focus areas by cost, context and time: Focus areas rank by expected score lost and split by position type, advantage state and time use, with the change since the last report. · Depends on: P3.M3.F01 (required), P1.M1.F03 (required) · Size: L

#### P3.M4 · Skill model

What a player has mastered, with uncertainty and peer context.

- [x] **P3.M4.F01** Mastery map with uncertainty: Mastery per concept shows with intervals, split by where the evidence came from, and recognises strong decisions as well as mistakes. · Depends on: P6.M1.F05 (required), P3.M3.F01 (helpful) · Size: M
- [ ] **P3.M4.F02** Knowledge tracing and calibrated priors: Mastery estimates account for slips and lucky guesses, handle items that test several concepts, and start from rating-band priors. · Depends on: P3.M4.F01 (required), P3.M4.F03 (helpful) · Size: L
- [ ] **P3.M4.F03** Rating-band statistics pack: A downloadable aggregate of move frequencies, results and error rates by rating band gives peer context with no data leaving the machine. · Depends on: P1.M2.F02 (helpful), P1.M1.F03 (helpful) · Size: L
- [ ] **P3.M4.F04** Calibrated lesson difficulty: Lessons from a player's own games get a difficulty rating with uncertainty and are sequenced by it. · Depends on: none · Size: L

### P4 · Explanations

Explaining positions in words, with every claim traceable to evidence.

#### P4.M1 · Grounding

The checks between engine facts and generated wording.

- [ ] **P4.M1.F01** Grounded claim text: Every piece, square, move, evaluation and material statement in generated wording is checked against the evidence or the board. · Depends on: none · Size: M
- [x] **P4.M1.F02** Fact sheets: The wording model receives a structured fact sheet for each move, with an explicit size budget, instead of raw engine text. · Depends on: P1.M1.F01 (required), P1.M1.F02 (required) · Size: M
- [x] **P4.M1.F03** Explanation source and acceptance rate: Each explanation records where its wording came from and why a fallback happened, and the acceptance rate shows in Settings. · Depends on: none · Size: S
- [ ] **P4.M1.F04** Verified concept facts: Deterministic, engine-checked facts about piece roles, lasting threats, pawn structure and king safety are available to explanations. · Depends on: P6.M1.F05 (required), P1.M1.F02 (required) · Size: L
- [ ] **P4.M1.F05** Lessons that say why: A lesson shows what happened, what you could have played, which move was best and why. Pick the tone you like and get the same checked chess facts. · Depends on: P4.M1.F02 (required), P4.M1.F06 (helpful) · Size: M
- [ ] **P4.M1.F06** A coach that names the reason for a mistake: Game Review says what made your move worse than the best move and plays the line that shows it. · Depends on: none · Size: L

#### P4.M2 · Explanation surfaces

Where a player meets explanations.

- [x] **P4.M2.F01** Evidence behind every sentence: Each sentence of an explanation links to its evidence, and cited lines play on the board. · Depends on: P4.M1.F01 (helpful) · Size: M
- [ ] **P4.M2.F02** Explain any position: On the Analysis Board a player asks for an explanation that compares the top engine lines. · Depends on: P4.M1.F01 (required), P4.M1.F02 (required) · Size: M
- [ ] **P4.M2.F03** Why not my move: Every lesson shows the refutation of the move that was played next to the best line. · Depends on: P1.M1.F02 (required), P4.M1.F02 (helpful) · Size: M
- [ ] **P4.M2.F04** Ask the coach: Free-form questions about a position are answered only through engine and board lookups, checked, and refused when they cannot be grounded. · Depends on: P4.M1.F01 (required), P4.M1.F02 (required), P4.M3.F02 (required) · Size: L
- [ ] **P4.M2.F05** Read-aloud: Checked explanations, moves and positions are spoken using the operating system's voice. · Depends on: none · Size: M

#### P4.M3 · Models and runtime

Choosing, measuring and running the optional local language model.

- [ ] **P4.M3.F01** Narrator benchmark: A public fixed benchmark reports how often generated wording passes the checks, false statements per explanation, how often it helps a player, notation correctness and speed. · Depends on: P4.M1.F01 (required), P4.M1.F02 (required) · Size: M
- [ ] **P4.M3.F02** Recommended models by hardware tier: Settings recommends a tested model for the machine's class, from measured speed and memory on each tier. · Depends on: P4.M3.F01 (required) · Size: M
- [ ] **P4.M3.F03** Built-in model runtime: Spot64 downloads and runs a recommended model itself, with no separate runtime to install. · Depends on: P4.M3.F02 (required) · Size: L
- [ ] **P4.M3.F04** Open narrator model with its recipe: An open-weights narrator trained on evidence-to-explanation pairs is published with its training recipe and benchmark score. · Depends on: P4.M3.F01 (required) · Size: XL · Waiting on a decision: results of the narrator benchmark

### P5 · Training and practice

Ways to practise, each of which records its attempts, and honest measurement of learning.

#### P5.M1 · Plan and curriculum

What to work on today, this week and next.

- [ ] **P5.M1.F01** Daily and weekly plan: A time-boxed session mixes due reviews, weakness drills, new material and play, gives a reason for each item, and rolls up into weekly targets with no backlog penalty. · Depends on: none · Size: L
- [ ] **P5.M1.F02** Plan from report and curriculum: The plan draws from cost-ranked focus areas and curriculum units. · Depends on: P5.M1.F01 (required), P3.M3.F02 (required), P5.M1.F03 (helpful) · Size: M
- [x] **P5.M1.F03** Foundations path with checkpoint tests: Concept units with introductions, guided examples and mixed tests on unseen positions form a path for developing players, and a diagnosed weakness opens its unit. · Depends on: P6.M1.F03 (required), P6.M1.F05 (required) · Size: XL

#### P5.M2 · Practice modes

Puzzle, calculation and visualisation practice.

- [ ] **P5.M2.F01** Custom puzzle sets, timed runs and repeat cycles: Sets are built by rating range, theme, missed and unseen, can run against the clock with a separate score, and can repeat as fixed cycles with accuracy and time per cycle. · Depends on: none · Size: L
- [ ] **P5.M2.F02** Board-vision and calculation drills: Timed square and route drills, solving from an earlier position or with pieces hidden, listing forcing moves first, and predicting moves in model games. · Depends on: none · Size: L
- [ ] **P5.M2.F03** Commit-your-line trainer: The player enters the whole variation before any feedback, and the app names what went wrong: a missed reply, a wrong evaluation or a visualisation slip. · Depends on: P1.M1.F02 (required) · Size: L

#### P5.M3 · Endgames

Exact endgame practice.

- [ ] **P5.M3.F01** Endgame trainer: Basic mates, pawn endings and rook endings are graded exactly and played out against perfect defence, with a separate endgame rating, and proved endgame errors from own games become lessons. · Depends on: P1.M1.F04 (required), P3.M2.F03 (helpful) · Size: L

#### P5.M4 · Openings

Building, checking and practising a repertoire.

- [ ] **P5.M4.F01** Repertoire editor: Moves are added, edited and annotated on the board across several repertoires, with one review state per position whatever the move order, and import and export of common file formats. · Depends on: none · Size: L
- [ ] **P5.M4.F02** Deviation cost and real-game credit: Deviations in own games rank by expected score lost, and a correct repertoire move in a real game counts as a review. · Depends on: P1.M1.F03 (required) · Size: M
- [ ] **P5.M4.F03** Coverage by how often lines occur: Gaps in a repertoire rank by how often opponents at the player's level reach them, with candidate moves to fill each gap. · Depends on: P3.M4.F03 (required), P5.M4.F01 (required) · Size: L
- [ ] **P5.M4.F04** Opening reference and model games: Any position shows move popularity and results at the player's rating band beside the player's own record, with plans and curated model games. · Depends on: P3.M4.F03 (required) · Size: L

#### P5.M5 · Play

Playing against the app as practice.

- [ ] **P5.M5.F01** Play and spar from any position: A game starts from the Analysis Board, a pasted position, a repertoire line or a themed library of starting positions, at any time control. · Depends on: P3.M4.F03 (helpful) · Size: M
- [ ] **P5.M5.F02** In-game coach with deeper evidence: Coaching at critical moments during a game uses fuller engine evidence than today's quick single line. · Depends on: P1.M1.F01 (required), P4.M1.F02 (required) · Size: M
- [ ] **P5.M5.F03** Human-like opponents and practical difficulty: Opponents with measured strength play and pace like people at a chosen rating, and review shows how often players at that level find each missed move. · Depends on: P1.M1.F05 (required) · Size: L

#### P5.M6 · Measuring learning

Separating recall, transfer and results in real games.

- [ ] **P5.M6.F01** Blind transfer probes: Fresh, unprompted positions for each trained concept are mixed with safe positions to measure whether learning transfers. · Depends on: none · Size: M
- [ ] **P5.M6.F02** Personal review schedule: Scheduler settings fit the player's own review history, with a chosen retention target and a workload forecast. · Depends on: none · Size: M
- [ ] **P5.M6.F03** Learning results dashboard: Trained recall, fresh transfer, recurrence in real games and rating show as separate results. · Depends on: P5.M6.F01 (required) · Size: M

### P6 · Open formats and ecosystem

Documented formats and interfaces that let other people build on a player's data and on the project's content.

#### P6.M1 · Formats

Versioned, documented formats for everything a player or author creates.

- [x] **P6.M1.F01** Versioned player archive: The export archive carries a format name and schema version with a published schema, and earlier archives keep importing. · Depends on: none · Size: M
- [x] **P6.M1.F02** Lesson specification 1.0: A public specification, schema, conformance fixtures and versioning policy let other boards and tools render Spot64 lessons. · Depends on: none · Size: M
- [x] **P6.M1.F03** Course pack format: Packs carry chapters, prose pages, branching solutions with several accepted answers, concept IDs, prerequisites and a licence per asset. · Depends on: P6.M1.F02 (required), P6.M1.F05 (required) · Size: L
- [x] **P6.M1.F04** Portable training record: Review logs, attempts and schedules export and import in a documented schema. · Depends on: P6.M1.F01 (required) · Size: M
- [x] **P6.M1.F05** Concept ontology: A public, versioned concept graph gives every concept an ID, a definition, prerequisites and a mapping to diagnosis codes and puzzle themes. · Depends on: none · Size: M

#### P6.M2 · Interfaces

Stable ways for other software to connect.

- [ ] **P6.M2.F01** Stable local API: A versioned, contract-tested local interface with scoped tokens lets other tools on the same machine use a player's data. · Depends on: P6.M2.F04 (helpful) · Size: M
- [ ] **P6.M2.F02** External plugin loading: The existing provider kinds load from installed packages, off by default and limited in what they may do. · Depends on: none · Size: M
- [ ] **P6.M2.F03** Third-party detectors held to the benchmark: Detector packages written by others load as plugins and reach trusted status only by passing the public benchmark. · Depends on: P3.M1.F01 (required), P6.M2.F02 (required) · Size: M
- [x] **P6.M2.F04** Client types generated from the server schema: The client's data types are generated from the server's published schema, so the two cannot drift apart. · Depends on: none · Size: S

#### P6.M3 · Community content

Writing, sharing and assigning lesson content.

- [ ] **P6.M3.F01** Pack and course editor: Packs are written inside the app with live engine verification. · Depends on: P6.M1.F03 (required) · Size: L
- [ ] **P6.M3.F02** Community pack index: A signed, reviewed index of packs is browsable in the app behind an explicit network boundary. · Depends on: P6.M1.F03 (required), P6.M4.F01 (required) · Size: M
- [ ] **P6.M3.F03** Coach assignments and workspace: A coach builds a pack from a student's coach packet, results return as a result packet, and many students are tracked from imported packets with no server. · Depends on: P6.M1.F03 (required), P6.M1.F04 (required) · Size: L

#### P6.M4 · Project foundations

Licences, marks and the openness of shipped models and data.

- [ ] **P6.M4.F01** Licence manifest, marks policy and specification process: A licence manifest per asset type, a policy for the project's name and marks, and a written process for changing a specification. · Depends on: none · Size: S
- [ ] **P6.M4.F02** Open models and data with recipes: Every shipped model and dataset has open weights or files, a card describing it, the script that produced it and a score on the public benchmarks. · Depends on: P4.M3.F01 (required), P3.M1.F01 (required) · Size: M

### P7 · Platform and delivery

The player interface, releases, performance, devices, languages and the quality gates behind them.

#### P7.M1 · Releases and distribution

How builds reach players and how they can be verified.

- [ ] **P7.M1.F01** Release pipeline: channels, attestations and component list: The Stable and Preview channels are complete, and every release publishes build attestations and a list of its components, with a documented reproducible build. · Depends on: none · Size: M
- [ ] **P7.M1.F02** Signed macOS installer: The macOS installer carries an operating-system signature and is notarised. · Depends on: none · Size: M · Waiting on a decision: funding for a paid signing account
- [ ] **P7.M1.F03** More build targets and package channels: Builds for more processor types and listings in common package managers. · Depends on: P7.M1.F02 (helpful), P7.M1.F04 (helpful) · Size: M
- [ ] **P7.M1.F04** Signed Windows installer: The Windows installer and app carry a publisher signature from a free signing service for open-source projects. · Depends on: none · Size: S

#### P7.M2 · Performance

Measured speed and memory on every supported machine class.

- [ ] **P7.M2.F01** Performance baseline on every platform: Start-up time, analysis throughput and memory use are measured on each supported operating system and tracked from release to release, and engine settings tune themselves to the machine. · Depends on: none · Size: M
- [ ] **P7.M2.F02** Graphics-processor paths for local models and network engines: Local model and neural-engine workloads use the machine's graphics processor on each operating system where one is present, with the measured gain published. · Depends on: P7.M2.F01 (required) · Size: L

#### P7.M3 · Devices

More than one device and more than one learner.

- [ ] **P7.M3.F01** Local-network companion: A phone or tablet on the same network pairs with the desktop install, installs to the home screen and keeps an offline queue of due reviews. · Depends on: none · Size: L
- [ ] **P7.M3.F02** Account-free sync: Two installs sync through a folder the player chooses, encrypted end to end. · Depends on: P6.M1.F01 (required), P6.M1.F04 (required) · Size: L
- [ ] **P7.M3.F03** Native phone and tablet app: A phone and tablet app on the same principles: data stays on the device, analysis runs on the device, no account. · Depends on: P6.M1.F01 (helpful) · Size: XL
- [ ] **P7.M3.F04** Several learners on one install: Several learners share one install through a profile switcher. · Depends on: none · Size: M

#### P7.M4 · Language, access and presentation

Translations, accessibility and how the board looks.

- [ ] **P7.M4.F01** Translations: Interface text and notation are translatable, explanations follow the interface language, and community translations have a workflow. · Depends on: none · Size: L
- [ ] **P7.M4.F02** Accessibility acceptance: Every screen is audited against a published accessibility standard, screen-reader acceptance is recorded, and forced-colours mode works. · Depends on: none · Size: M
- [x] **P7.M4.F03** Board and piece presentation: Tournament-standard boards and piece sets, with wood, marble and granite boards, look the same in every window. · Depends on: none · Size: S

#### P7.M5 · Quality gates

Automated checks that keep every screen and platform consistent.

- [ ] **P7.M5.F01** Interface checks on the real window and in the build: Every screen is photographed and checked for contrast, keyboard access and layout in the build pipeline, and the desktop window can be driven by a test. · Depends on: none · Size: M
- [ ] **P7.M5.F02** Test coverage and platform lanes: Test coverage is measured with a floor, and the full server test suite runs on all three operating systems. · Depends on: none · Size: S
- [ ] **P7.M5.F03** Faster checks and a smaller download: Contributors wait less for checks and players get a smaller download without losing anything they use. · Depends on: none · Size: M

#### P7.M6 · A clear path to the board

A player on their own machine can get straight to the board, play a move or learn from the last one.

- [x] **P7.M6.F01** Four text sizes: A move, verdict or action stands out from a note, with the same four sizes on every screen. · Depends on: none · Size: S
- [x] **P7.M6.F02** Words about the next move: The player sees pieces, squares, moves and actions instead of internal records or repeated rules. · Depends on: none · Size: M
- [x] **P7.M6.F03** First launch on the board: One player can start a game on the first launch without choosing a name or level first. · Depends on: P7.M6.F01 (required), P7.M6.F02 (required) · Size: M
- [x] **P7.M6.F04** One level of navigation: At most six places in one list tell the player where they are and where to go next. · Depends on: P7.M6.F01 (required), P7.M6.F02 (required) · Size: S
- [x] **P7.M6.F05** Game review on one screen: The player sees the board, moves, graph and first mistake together and tries the position on the same board. · Depends on: P7.M6.F04 (required) · Size: M
- [x] **P7.M6.F06** Play with the board and clock: Play opens on the move, clock and three main actions, with assistance only when the player asks. · Depends on: P7.M6.F04 (required), P7.M6.F03 (required) · Size: M
- [x] **P7.M6.F07** A board and a task in Puzzles and Train: The player sees whose move it is or what to find and can act without reading a page of rules. · Depends on: P7.M6.F04 (required) · Size: M
- [x] **P7.M6.F08** One landing page: The latest game, today's lesson, today's puzzle and progress each have one place and a direct action. · Depends on: P7.M6.F04 (required), P7.M6.F03 (required) · Size: M
- [x] **P7.M6.F09** Short settings with links to documents: Each setting is a control with at most one note, and standards and licences are available from one About link. · Depends on: P7.M6.F01 (required), P7.M6.F02 (required) · Size: M
- [x] **P7.M6.F10** Classic pieces and a wooden board by default: A player without saved choices sees classic Staunton pieces on wood on every board; existing choices stay put. · Depends on: P7.M6.F01 (required) · Size: S
- [x] **P7.M6.F11** A board that feels like a real set: A piece follows the hand, the board shows what happened and familiar controls work the same way everywhere. · Depends on: P7.M6.F10 (required) · Size: M
- [x] **P7.M6.F12** Fast launch, screen changes and review: The board, bot and review respond without waiting text or content jumping into place late. · Depends on: none · Size: M
- [x] **P7.M6.F13** A rich board on a quiet table: The pieces and moves draw the eye; the surrounding screens share the same quiet controls in light and dark. · Depends on: P7.M6.F01 (required) · Size: M
- [x] **P7.M6.F14** Show the mistake on the board: The player sees the move played and the better move, plays the proving line and retries on the same board. · Depends on: P7.M6.F05 (required), P7.M6.F11 (required) · Size: M
- [x] **P7.M6.F15** A desktop app that behaves like one: The window comes back where the player left it, and updates and optional content stay out of the way. · Depends on: P7.M6.F12 (required) · Size: M
- [ ] **P7.M6.F16** Sign off every screen and state: A new player can reach a move, review and lesson without a hurdle, and the result is visible in before and after evidence. · Depends on: P7.M6.F01 (required), P7.M6.F02 (required), P7.M6.F03 (required), P7.M6.F04 (required), P7.M6.F05 (required), P7.M6.F06 (required), P7.M6.F07 (required), P7.M6.F08 (required), P7.M6.F09 (required), P7.M6.F10 (required), P7.M6.F11 (required), P7.M6.F12 (required), P7.M6.F13 (required), P7.M6.F14 (required), P7.M6.F15 (required) · Size: S

## 7. How to pick up an item

1. **Choose an item.** Start with one marked Ready in the feature explorer, or one whose required dependencies are all ticked. Items waiting on a decision are not open to pick up.
2. **Claim it through an issue.** Comment on the item's issue or open one titled with its ID, for example `[P2.M3.F03] Guided walk-through`, so work is not duplicated.
3. **Do your own analysis.** Trace the code path the item touches at a pinned commit, with file and line references, and list what exists and what is missing.
4. **Write your own design in the issue.** State the outcome, the scope and what is out of scope, acceptance criteria phrased as "Done when", how you will verify it, and the risks. The scope and acceptance criteria in the feature explorer are a starting point, not a specification. Check the design against the principles.
5. **Build and verify.** Follow `CONTRIBUTING.md`: sign-off, disposable data while developing, the engineering guardrails, `scripts/check.sh`, and updated user and architecture documentation.
6. **Link the feature ID in the pull request.** Put the ID in the pull request description and link the issue. When the work is merged and released, the item's box in this roadmap is ticked.

## 8. Outside this plan

These are outside the plan. Each would need a service hosted by the project or a change to the principles above.

- Online play between people, tournaments and leaderboards.
- An engine service or an account service hosted by the project. Sync between devices is planned without accounts (P7.M3.F02).
- Paid tiers that gate features, or any closed component.
- A language model that judges chess positions on its own.
- Identifying players or making fair-play judgements.
- Rewards for activity alone. Recognition follows demonstrated skill (P3.M4.F01).

## 9. Earlier item IDs

Version 1 of this roadmap used a different ID scheme. Earlier IDs are never reused: each one maps to the feature that now carries its scope, or is marked as set aside.

| Earlier ID | Now |
|---|---|
| A1.1 | P2.M2.F01 Deep lines and continuous analysis |
| A1.2 | P2.M2.F02 Threats, exact endings and export with lines |
| A1.3 | P2.M2.F01 Deep lines and continuous analysis |
| A1.4 | P2.M2.F02 Threats, exact endings and export with lines |
| A1.5 | P2.M2.F02 Threats, exact endings and export with lines |
| A2.1 | P2.M3.F01 Move labels with published definitions |
| A2.2 | P2.M3.F02 Game takeaways |
| A2.3 | P5.M5.F03 Human-like opponents and practical difficulty |
| A2.4 | P2.M3.F03 Guided walk-through and annotate-first review |
| A2.5 | P2.M3.F03 Guided walk-through and annotate-first review |
| A3.1 | P2.M1.F01 Bulk game file import |
| A3.2 | P2.M1.F02 Saved accounts and incremental sync |
| A3.3 | P2.M1.F03 Game library and position search |
| A3.4 | P2.M1.F03 Game library and position search |
| A3.5 | Set aside: a browser extension is a second product to maintain |
| A3.6 | P5.M4.F01 Repertoire editor |
| A3.7 | Set aside: research-grade recognition work |
| A3.8 | Set aside: touches every detector and lesson |
| A4.1 | P5.M4.F04 Opening reference and model games |
| A4.2 | P5.M4.F04 Opening reference and model games |
| D1.1 | P3.M3.F01 Recurring-weakness report |
| D1.2 | P3.M3.F02 Focus areas by cost, context and time |
| D1.3 | P3.M3.F02 Focus areas by cost, context and time |
| D1.4 | P3.M2.F02 Further tactical detectors |
| D1.5 | P3.M3.F02 Focus areas by cost, context and time |
| D1.6 | P3.M3.F01 Recurring-weakness report |
| D2.1 | P3.M4.F01 Mastery map with uncertainty |
| D2.2 | P3.M4.F02 Knowledge tracing and calibrated priors |
| D2.3 | P3.M4.F02 Knowledge tracing and calibrated priors |
| D3.1 | P3.M3.F02 Focus areas by cost, context and time |
| D3.2 | P3.M3.F02 Focus areas by cost, context and time |
| D4.1 | P3.M4.F03 Rating-band statistics pack |
| D4.2 | Set aside: low value beside the rating-band pack |
| D5.1 | Set aside: needs a calibration study design |
| D5.2 | Set aside: depends on the personal model |
| D6.1 | Set aside: outside the learning loop |
| D6.2 | Set aside: depends on the opponent dossier |
| F1.1 | P1.M1.F01 Full engine output from any configured engine |
| F1.2 | P1.M1.F02 Line provenance and replay |
| F1.3 | P1.M1.F03 Expected score as the common unit |
| F1.4 | P1.M2.F03 Replayable evidence check |
| F1.5 | P1.M2.F01 Evidence retention and compaction |
| F1.6 | P1.M2.F02 Background analysis queue |
| F1.7 | P1.M1.F04 Exact endgame results |
| F1.8 | P1.M1.F05 Human-move model provider |
| F2.1 | P3.M1.F01 Public diagnosis benchmark |
| F2.2 | P3.M1.F02 Open labelled corpus |
| F2.3 | P3.M2.F01 More trusted tactical patterns |
| F2.4 | P3.M2.F02 Further tactical detectors |
| F2.5 | P3.M2.F03 Diagnosis beyond tactics |
| F2.6 | P3.M2.F03 Diagnosis beyond tactics |
| F2.7 | P6.M2.F03 Third-party detectors held to the benchmark |
| F2.8 | Set aside: needs a volunteer network the project does not have |
| F3.1 | P6.M1.F01 Versioned player archive |
| F3.2 | P6.M1.F02 Lesson specification 1.0 |
| F3.3 | P6.M1.F03 Course pack format |
| F3.4 | P6.M1.F04 Portable training record |
| F3.5 | P6.M2.F02 External plugin loading |
| F3.6 | P6.M2.F01 Stable local API |
| F3.7 | P6.M1.F05 Concept ontology |
| F4.1 | P6.M4.F01 Licence manifest, marks policy and specification process |
| F4.2 | P6.M4.F01 Licence manifest, marks policy and specification process |
| F4.3 | P7.M1.F01 Release pipeline: channels, attestations and component list |
| F4.4 | P7.M1.F02 Signed macOS installer |
| F4.5 | Set aside: a funding decision, not a feature |
| F4.6 | P6.M4.F01 Licence manifest, marks policy and specification process |
| F5.1 | P3.M4.F04 Calibrated lesson difficulty |
| F5.2 | P3.M4.F03 Rating-band statistics pack |
| F5.3 | Set aside: needs a privacy review before design |
| F5.4 | P6.M4.F02 Open models and data with recipes |
| N1.1 | P4.M1.F01 Grounded claim text |
| N1.2 | P4.M1.F02 Fact sheets |
| N1.3 | P4.M1.F03 Explanation source and acceptance rate |
| N1.4 | P4.M1.F02 Fact sheets |
| N2.1 | P4.M2.F01 Evidence behind every sentence |
| N2.2 | P4.M2.F02 Explain any position |
| N2.3 | P2.M3.F02 Game takeaways |
| N2.4 | P4.M2.F04 Ask the coach |
| N2.5 | P3.M3.F02 Focus areas by cost, context and time |
| N3.1 | P4.M3.F01 Narrator benchmark |
| N3.2 | P4.M3.F02 Recommended models by hardware tier |
| N3.3 | P4.M3.F04 Open narrator model with its recipe |
| N3.4 | P4.M3.F03 Built-in model runtime |
| N4.1 | P4.M1.F04 Verified concept facts |
| N4.2 | P4.M2.F03 Why not my move |
| N4.3 | Set aside: depends on two unscheduled large items |
| N5.1 | P4.M2.F05 Read-aloud |
| N5.2 | Set aside: speech recognition is outside current capacity |
| N5.3 | Set aside: depends on spoken input |
| N5.4 | P7.M4.F01 Translations |
| O1.1 | P5.M4.F01 Repertoire editor |
| O1.2 | P5.M4.F01 Repertoire editor |
| O1.3 | P5.M4.F01 Repertoire editor |
| O1.4 | P5.M4.F01 Repertoire editor |
| O2.1 | P5.M4.F03 Coverage by how often lines occur |
| O2.2 | P5.M4.F02 Deviation cost and real-game credit |
| O2.3 | P5.M4.F02 Deviation cost and real-game credit |
| O2.4 | P5.M4.F03 Coverage by how often lines occur |
| O3.1 | P5.M5.F01 Play and spar from any position |
| O3.2 | P5.M4.F04 Opening reference and model games |
| P1.1 | P5.M5.F03 Human-like opponents and practical difficulty |
| P1.2 | P5.M5.F03 Human-like opponents and practical difficulty |
| P1.3 | P5.M5.F03 Human-like opponents and practical difficulty |
| P2.1 | Set aside: low value beside measured strength |
| P2.2 | Set aside: conflicts with rated practice until designed |
| P2.3 | Set aside: depends on the personal model |
| P3.1 | P5.M5.F01 Play and spar from any position |
| P3.2 | P5.M5.F01 Play and spar from any position |
| P3.3 | P5.M5.F02 In-game coach with deeper evidence |
| P3.4 | P5.M5.F01 Play and spar from any position |
| P4.1 | Set aside: needs test hardware |
| P4.2 | Set aside: depends on board adapters |
| T1.1 | P5.M1.F01 Daily and weekly plan |
| T1.2 | P5.M1.F01 Daily and weekly plan |
| T1.3 | P5.M1.F02 Plan from report and curriculum |
| T2.1 | P5.M1.F03 Foundations path with checkpoint tests |
| T2.2 | P5.M1.F03 Foundations path with checkpoint tests |
| T2.3 | P5.M1.F03 Foundations path with checkpoint tests |
| T3.1 | P5.M3.F01 Endgame trainer |
| T3.2 | P5.M3.F01 Endgame trainer |
| T3.3 | P5.M3.F01 Endgame trainer |
| T4.1 | P5.M2.F02 Board-vision and calculation drills |
| T4.2 | P5.M2.F02 Board-vision and calculation drills |
| T4.3 | P5.M2.F02 Board-vision and calculation drills |
| T4.4 | P5.M2.F03 Commit-your-line trainer |
| T4.5 | P5.M2.F02 Board-vision and calculation drills |
| T5.1 | P5.M2.F01 Custom puzzle sets, timed runs and repeat cycles |
| T5.2 | P5.M2.F01 Custom puzzle sets, timed runs and repeat cycles |
| T5.3 | P5.M2.F01 Custom puzzle sets, timed runs and repeat cycles |
| T5.4 | P3.M4.F04 Calibrated lesson difficulty |
| T6.1 | P5.M6.F01 Blind transfer probes |
| T6.2 | Set aside: has a study design now; waits for sound transfer probes (P5.M6.F01), a privacy review and enough players to give an answer |
| T6.3 | P5.M6.F02 Personal review schedule |
| T6.4 | P5.M6.F03 Learning results dashboard |
| T7.1 | P3.M4.F01 Mastery map with uncertainty |
| T7.2 | P3.M4.F01 Mastery map with uncertainty |
| X1.1 | P7.M3.F01 Local-network companion |
| X1.2 | P7.M3.F01 Local-network companion |
| X1.3 | P7.M3.F02 Account-free sync |
| X1.4 | P7.M3.F03 Native phone and tablet app |
| X2.1 | P7.M4.F01 Translations |
| X2.2 | P7.M4.F01 Translations |
| X3.1 | P7.M4.F02 Accessibility acceptance |
| X3.2 | P4.M2.F05 Read-aloud |
| X4.1 | P7.M3.F04 Several learners on one install |
| X4.2 | P6.M3.F03 Coach assignments and workspace |
| X4.3 | P6.M3.F03 Coach assignments and workspace |
| X4.4 | Set aside: outside current capacity |
| X5.1 | P6.M3.F01 Pack and course editor |
| X5.2 | P6.M3.F02 Community pack index |
| X5.3 | Set aside: needs a community first |
| X6.1 | P7.M4.F03 Board and piece presentation |
| X6.2 | P7.M4.F03 Board and piece presentation |
| X6.3 | Set aside: presentation only |
| X7.1 | P7.M1.F03 More build targets and package channels |
| X7.2 | P7.M1.F03 More build targets and package channels |

## 10. Roadmap changes

| Version | Date | Change |
|---|---|---|
| 1 | 2026-11-26 | First public roadmap: 156 items in 8 areas, baseline Spot64 0.1.0. |
| 2 | 2026-12-05 | Regrouped into 7 pillars, 28 modules and 89 features with new IDs; 133 earlier items merged into them and 23 set aside. Each feature gained scope, acceptance criteria, risk and a place in the dependency graph. Baseline Spot64 0.2.0. |
| 3 | 2026-12-22 | Revised after an outside review. Error rates in real games, the mastery map and transfer probes move forward; bulk import, external plugins and the stable local API move back. Four features added, 93 in all: an independent blind review of diagnoses, clearer diagnosis names and coverage, exact endgame mistakes, and a signed Windows installer. The benchmark gains a stricter gate and results per analysis engine and rating band. |
| 4 | 2026-12-23 | One feature added, 94 in all: lessons that say why a move fails, in teaching text written by a person and filled with checked facts. It goes ahead of the other wave 3 work, so further tactical patterns move to wave 4 and the background analysis queue moves past it. The narrator benchmark also reports how often an explanation helps a player. |
| 5 | 2026-12-25 | Added a module for reaching the board and understanding the last move with fewer steps. Clearer screen text and faster screens start in wave 1. First launch and navigation follow in wave 2 alongside lessons that say why. Some evidence and storage work moves beyond the four waves. |
| 6 | 2026-12-26 | The path to the board is finished except for its sign-off, which joins wave 1. The diagnosis benchmark, the mastery map and the transfer probes return to wave 2, and checked wording, expected score and the evidence rules to wave 3. More tactical patterns, evidence retention and the licence rules are in wave 4. The background analysis queue stays beyond the four waves. |
| 7 | 2026-12-26 | The mastery map is done. A coach that names why a move was a mistake comes first, followed by lessons with a choice of tone. The new coach stays off by default until it passes a blind test. Faster checks and a smaller download come later. |
