# Narrator pipeline: how engine variations reach the explanation LLM

The narrator is optional. For lessons, the model, local Ollama, operator Ollama or an operator's hosted model, chooses and orders complete sentences that Spot64 has checked against the engine and detector evidence; no model writes lesson prose. The Analysis Board and Game Review keep their existing wording paths. If a model's reply fails its checks, Spot64 keeps the built-in wording.

Paths are relative to the repository root.

## 1. Flow overview

```mermaid
flowchart TD
    SF["Stockfish UCI process"] --> AD["StockfishAdapter.analyze_position / PooledStockfishAdapter.analyze_position<br/>providers/stockfish/adapter.py, pool.py<br/>keeps pv + score only"]
    AD --> EA["EngineAnalysis.raw_result<br/>chess/analysis/models.py"]
    EA --> FP["FastPassOrchestrator.run_fast_pass<br/>MultiPV 1, REVIEW_NODES=10 000"]
    EA --> FO["FocusedPassOrchestrator.run_focused_pass<br/>after-position, MultiPV 4, 1 000 000 nodes"]
    EA --> MS["mate source search<br/>before-position, MultiPV 4, 1 000 000 nodes<br/>only if needs_mate_source"]
    FP --> CE["compose_candidate_evidence<br/>learning/evidence/composer.py"]
    FO --> CE
    MS --> CE
    CE --> DX["detectors + arbitrate_diagnoses<br/>learning/diagnosis/arbitration.py"]
    DX --> DG["Diagnosis(primary, evidence_refs)"]
    DG --> RE["resolve_explanation<br/>explanations/assembly.py"]
    CE --> RE
    RE --> TP["TemplateExplanationProvider.explain<br/>always computed first"]
    RE --> NF["build_narrator_facts<br/>explanations/facts.py<br/>JSON, schemas/narrator-facts.schema.json"]
    NF -->|"NarratorFactsError"| TP
    NF -->|"owner grant or operator config"| FM["Offer checked lesson sentences<br/>lesson_frames.py"]
    FM --> LO["Ollama or the hosted model chooses sentence IDs"]
    GR["OwnerExplanationSettings<br/>explanations/settings.py<br/>api/explanation_settings.py"] --> LO
    LO --> RF["render_lesson_frame_choice"]
    RF -->|"accepted"| EX["Explanation(text, claims)"]
    RF -->|"invalid choice"| TP
    LO -->|"LLMProviderError"| TP
    TP --> EX2["Explanation(text, claims=[])"]
    EX --> FH["fill_lesson_hints overwrites explanation.visualizations<br/>from lesson source analysis"]
    EX2 --> FH
    FH --> DB["PersistedLessonOpportunity.lesson_spec"]
    DB --> API["GET /v1/games/{id}/learning-opportunities<br/>GET /v1/learning/session<br/>POST /v1/play-sessions/{id}/moves (critical_interruption)"]
    API --> UI["CriticalMomentReview.tsx, DailyTrainingScreen.tsx,<br/>OwnedGameReview.tsx: render explanation.text"]
```

## 2. Engine analysis (`src/spot64/providers/stockfish/`)

Both adapters run `chess.engine` `analyse(board, limit, multipv=multipv)` and reduce each info dict to two fields:

| Source | Kept | Form |
|---|---|---|
| `StockfishAdapter.analyze_position` (`adapter.py:76-124`) | `pv` | list of UCI strings, full length as Stockfish reports it |
| same | `score` | `score_cp` or `score_mate`, relative to the side to move (`info["score"].pov(board.turn)`) |
| `PooledStockfishAdapter.analyze_position` (`pool.py:127-178`) | same two fields | same |

Dropped by both adapters (not copied into `raw_result`): `depth`, `seldepth`, `nodes`, `nps`, `time`, `hashfull`, `tbhits`, the `multipv` index, `lowerbound`/`upperbound` flags, `currmove`, `refutation`, `string`. WDL is not produced: neither adapter sets `UCI_ShowWDL`.

`EngineAnalysis.config` (`chess/analysis/models.py:21-29`) records the engine identity and the *requested* limits (`nodes`, `depth`, `time_ms`, `multipv`), not the depth reached. The adapter does not cut PV length. Every later cut happens downstream.

`PoolBoundAdapter` (`pool.py:235-260`) and `BatchAnalysisAdapter` (`chess/analysis/reuse.py:34`) produce the same `raw_result` shape. `BatchAnalysisAdapter` reuses saved rows keyed by FEN and config.

## 3. Analysis jobs and the focused pass (`src/spot64/chess/analysis/`)

`resolve_explanation` has three callers. Each one feeds `compose_candidate_evidence` different engine budgets:

| Caller | Fast pass (`fast_analysis`, `reply_analysis`) | `focused_analysis` | Mate source | LLM provider | Time budget around the LLM |
|---|---|---|---|---|---|
| `run_analysis_for_game` (`jobs.py:91`) | `FastPassConfig(nodes=REVIEW_NODES)`; `REVIEW_NODES = 10_000` (`review.py:12`), MultiPV 1 | `FocusedPassConfig(nodes=1_000_000, multipv=4)` on the **after** position (`jobs.py:150-158`) | 1 000 000 nodes, MultiPV 4, before position (`jobs.py:195-198`) | operator config, else `read_local_explanation_provider` (`jobs.py:332-337`) | Local Ollama: `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS`, default 180 s for generation; operator: `llm.timeout_seconds` per request, default 180 s |
| `analyse_command` (`cli/analyse.py:26`) | `FastPassConfig(nodes=10000)` (`analyse.py:48`), MultiPV 1 | `analyze_position(candidate.fen, nodes=1_000_000, multipv=4)` (`analyse.py:84`) | same as above (`analyse.py:86-90`) | operator config only; no `local_provider` (`analyse.py:153`) | as above |
| `prepare_coach_interruption` (`coach_interruption.py:146`), called from `play_session_service.py:449,686` | `analyze_interactive(nodes=COACH_DIAGNOSTIC_NODES)`, 10 000 nodes, MultiPV 1 (`coach_interruption.py:205-210`) | **`after_analysis` reused**: 10 000 nodes, MultiPV 1 (`coach_interruption.py:250`) | as above (`coach_interruption.py:237-241`) | operator config, else local grant (`_resolve_coach_explanation`, `coach_interruption.py:130-143`) | `COACH_EXPLANATION_TIMEOUT_SECONDS = 0.25` for consent read plus generation; on `TimeoutError`, template |

`run_analysis_for_game` with the batch pool also scores every position along each prepared lesson's verified lines (10 000 nodes, MultiPV 1) before resolving its explanation (section 5, "Evaluations along lines").

`FastPassOrchestrator.run_fast_pass` (`orchestration.py:144`) flags a candidate when the mover's swing exceeds `swing_threshold_cp` (150). `FocusedPassOrchestrator.run_focused_pass` (`orchestration.py:224`) searches `candidate.fen`, the position **after** the mistake, with the opponent to move.

The lesson source search `analyze_lesson_source` (`learning/exercises/sound_moves.py:57`) runs 1 000 000 nodes at MultiPV 2, 4, then 8 on the before-position. It builds the accepted-move set and the hints (`fill_lesson_hints`). It is **not** passed to `resolve_explanation`, so it never reaches the LLM.

## 4. Evidence composition (`src/spot64/learning/evidence/composer.py`)

`compose_candidate_evidence` (`composer.py:331-607`) builds a `provenance` dict (`composer.py:355-373`). Every evidence item it emits copies that dict into its payload. Engine-derived provenance fields:

| Payload field | Content | Origin position |
|---|---|---|
| `fast_line` | full `pv` of `fast_analysis.raw_result[0]` (`_pv_line`, `composer.py:56`) | before |
| `proving_line` | full `pv` of `reply_analysis.raw_result[0]` | after |
| `source_score_mate` | `score_mate` of `fast_analysis.raw_result[0]` | before |
| `focused_multipv` | the whole `focused_analysis.raw_result` list: every MultiPV entry with full `pv` and `score_cp`/`score_mate` | after |
| `focused_line` | full `pv` of `focused_analysis.raw_result[0]` only | after |
| `fast_score_cp` / `fast_score_mate` | best-line score of `fast_analysis` (side to move = learner); `None` when not reported | before |
| `reply_score_cp` / `reply_score_mate` | best-line score of `reply_analysis` (side to move = opponent); `None` when not reported | after |
| `swing_cp`, `analysis_depth`, `before_fen`, `after_fen`, `played_move` (SAN) | scalars | — |
| `fast_analysis_id`, `reply_analysis_id`, `focused_analysis_id`, `diagnosis_rule_version`, `diagnosis_capabilities` | identifiers | — |

When evidence lacks the four fast and reply score keys, the line pass (`line_evaluations`, section 5) scores those positions if it runs; otherwise the narrator facts mark those evaluations `unknown`.

`line_evaluations` is added to each evidence item a lesson references, after the lesson is chosen and before its explanation is resolved. Each entry is `{fen, score_cp, score_mate, analysis_id}`: one 10 000-node MultiPV 1 search (`LINE_NODES`) of a position along the item's verified lines, scores from the side to move of `fen`. The search is also stored as an `EngineAnalysis` row of the game.

Per-kind additions (all at `composer.py`):

| Evidence | Extra engine fields |
|---|---|
| allowed mate (`composer.py:399-425`) | `mate_source_config` (engine identity and limits), `mate_source_multipv` (four before-position lines with scores), `before_score_mate`, `before_score_cp`, `after_score_mate`, `mate_in`, `mating_line` (= `proving_line`) |
| hanging piece (`composer.py:426-436`) | `hanging_square`, `hanging_piece`, `material_gain`, `exchange_gain` |
| missed check / capture (`composer.py:443-486`) | single move `best_move` = `fast_line[0]` |
| knight fork / pin / overload (`composer.py:487-504`) | `best_move`; pin adds `pinning_move` (= `best_move`) |
| missed direct threat (`composer.py:512-539`) | single move `threat_move` = `proving_line[0]` |
| king safety (`composer.py:540-553`) | single move `incoming_threat` = `proving_line[0]` |
| calculation hypothesis (`composer.py:556-571`) | `sequence_plies` = `len(proving_line)` |
| motifs (`composer.py:588-606`, `motifs.py:66`) | motif squares and pieces; back rank adds `mating_line` |

Only codes in `TRUSTED_CODES` (`learning/diagnosis/trust.py:12-21`) reach an explanation: hanging piece, missed check, missed capture, missed direct threat, allowed mate, knight fork. `arbitrate_diagnoses` (`arbitration.py:79`) always returns an empty secondary tuple.

## 5. Explanation assembly and the prompt (`src/spot64/explanations/assembly.py`)

`resolve_explanation` (`assembly.py:115-168`):

1. Computes `TemplateExplanationProvider().explain(diagnosis, evidence)` first (`assembly.py:135`).
2. If `SPOT64_LLM_CONFIG` is unset: uses `local_provider` if given, else returns the template (`assembly.py:139-148`).
3. If it is set: `LLMProviderConfig.from_toml`. With `provider = "template"`, it returns the template. Otherwise `create_llm_provider` builds an adapter. Operator config overrides the owner grant. Steps 2 and 3 are `run_with_explanation_provider`, shared with the Analysis Board path (section 12).
4. Every provider, an owner grant, operator Ollama or an operator's hosted model, uses `_attempt_frame_choice`. Hosted lessons used free prose with slots until #352; they now choose sentences too.

### Lesson sentence choices

`build_lesson_frame_offers` builds the fact sheet (see "Fact sheet" below), replays evidence and offers up to 12 complete factual sentences, with any detector lead and the played and preferred moves first. A separate list contains optional openers. Each offered sentence records the fact-sheet IDs it states (`LessonFrameOffer.fact_ids`); an opener states none. The prompt gives each sentence a request-local number; it sends no evidence keys, proof moves or slot catalogue. The voice guides the choice, not the wording of a factual sentence.

The model returns `{"frames":[1,3],"opener":null}`: one or more offered factual IDs in the order to display, and either `null` or one offered opener ID. The model is asked not to repeat IDs; if it does, only the first occurrence is used. An offered detector lead is required. The opener, if chosen, goes first. Ollama receives an ID-only JSON schema; a hosted model receives the same schema as the arguments of the forced strict function `submit_lesson_sentences`, without `uniqueItems` and with `opener` typed `integer` or `null` (`_strict_frame_schema`). The server checks the reply again, rejecting prose, extra keys, wrong types, unknown IDs, IDs in the wrong role and incomplete factor pairs. An invalid reply, missing evidence, a provider failure, a deadline or withdrawn consent keeps the built-in explanation without retrying as prose.

Each sentence becomes one LessonSpec claim. **Show on the board** uses the existing per-claim sentence end and proof prefix, or the advice marker for an opener; a proof of zero plies is a fact and shows the lesson's position. Played and preferred moves, scores and factor contributions get separate sentences. The menu reserves room for up to two factor pairs after the core facts. A pair gives the factor's contribution in pawns at each line's first quiet position and names the move that reaches it; neither sentence states a difference. The model must choose both or neither. Existing saved lessons, schemas and proof storage are unchanged.

A saved lesson keeps only each sentence's display proof, so its other premises are rebuilt when the lesson is read. `_check_saved_lines` (`citations.py`) rebuilds the offered menu from the saved evidence and finds the sentence whose claim, proof prefix and replay match the saved ones (`offered_frame`). When that sentence has two or more premises, `LessonFrameProof.premise_evidence` turns each into its own `SentenceEvidence` from the lesson's position: a line for a premise with moves, a fact otherwise, named by `premise_label` and never by fact-sheet ID. The response lists them in `SentenceEvidence.premises`. Validation requires every premise to share the sentence's position, to carry no premises of its own, and one of them to replay the sentence's own moves. A sentence whose saved wording no longer matches an offered sentence gets no premises. Rebuilding a menu takes about 16 ms per lesson on the recorded positions.

### Forced mates in teaching versions

An engine line that ends in mate shows one defence, so on its own it can't support a sentence that says mate is forced. A teaching version makes that claim only through the `forced_mate` guard, and only for an allowed mate. `check_forced_mate` (`forced_mate.py`) takes the position after the player's move and the opponent's first mating move, and tries every legal defence. At the attacker's turn one mating continuation is enough; at the defender's turn every move has to lose. The engine line only decides what to try first.

The result is proved, refuted or unknown, for mates of up to three attacking moves. It is unknown when the check reaches 20,000 positions or two seconds, when the line doesn't fit the position, in a variant or Chess960, and when only the game's earlier moves could tell whether the defender can claim a draw by repetition. A draw by repetition or the fifty-move rule counts as a defence. Unless the mate is proved, the version isn't used, and the lesson falls back as it does for any missing fact.

`mate_within` is an upper bound: the check doesn't rule out a shorter mate. It also says nothing about whether the player had a way out before the move. Teaching versions aren't used yet (#631), so no lesson runs the check. It belongs to preparing a lesson, never to showing one.

### Receipts for teaching versions

Lessons don't use teaching versions yet (#631). When they do, each lesson saves a receipt, so **Show on the board** never has to look for a sentence in today's menu. `save_teaching_receipt` (`lesson_receipts.py`) puts it in the `payload` of the evidence the lesson cites, under `lesson_teaching_receipt`. It holds the version's ID and revision, the lesson's position, and each sentence with its premises: the search's evidence field, analysis ID and rank, and the moves from the lesson's position. The move played in the game and the check of a forced mate have no search, and advice has no premises. A forced mate keeps the mating line and what the check found; reading the lesson confirms that the two fit and that the line ends in checkmate, without searching again. The saved text, claims and archive format are unchanged.

The function returns the lesson's `explanation_digest`, `teaching-1:` and a SHA-256 of the receipt with the text and claims. The prefix marks the lesson as needing its receipt. When the lesson is read, `read_teaching_receipt` checks the digest, the position and the claims, then checks every premise against the searches saved for the game: same field, ID and rank, and legal moves that the search's line begins with. If anything is missing, edited or in a format the reader doesn't know, or if two evidence rows hold a receipt, the lesson keeps its words and shows no moves as evidence. It never falls back to the reader for older lessons. Lessons without a receipt are read as before.

A Spot64 version from before receipts treats such a lesson as edited text, for example after a downgrade or when it restores a newer archive. It shows the words and marks each sentence's evidence unavailable, unless the sentence is one of that version's own template sentences and its check verifies it. It keeps a claim's moves only where its own check can verify them. It doesn't change the saved lesson or the receipt, so a newer version shows the evidence again.

### Lessons saved with model prose

Lessons a hosted model worded before #352 keep their saved text, claims and sentence proofs; **Show on the board** replays them as before. The slot catalogue and validator that checked that prose stay for tools: `grounding_context_for` (`assembly.py`) builds the same grounding context for the narrator benchmark and the grounded-wording labels (`tests/unit/test_grounded_wording_labels.py`), and the Analysis Board still validates its wording through `validate_generated_explanation`. The rest of this section describes that context.

`grounding_context_for` first calls `build_narrator_facts(diagnosis, evidence, fen)` (`explanations/facts.py`) and raises its `NarratorFactsError` (no referenced evidence, unparsable FEN, payload `before_fen` differing from `fen`, referenced items disagreeing on `played_move` or `before_fen`, an illegal played move or stored line, an untaxonomised code); the lesson path turns the same error into the template with reason `invalid_evidence`. `fen` is the **before** position in all three lesson callers (`jobs.py`, `analyse.py`, `coach_interruption.py`). The facts become a fact sheet (`fact_sheet_from_lesson`). `_grounding_context` keeps the referenced evidence, takes the verified lines from the fact sheet (`verified_lines_by_evidence`), sets `requested_hint_level = 3` and sets `slots` to `lesson_slot_catalogue(sheet)`, so the validator checks prose on the slot path (section 8). `to_prompt_json` remains the facts' compact serialisation for storage and tests.

### Fact sheet (`schemas/fact-sheet.schema.json`, `fact-sheet/1`)

`explanations/fact_sheet.py` converts a lesson's `NarratorFacts` (`fact_sheet_from_lesson`) or the Analysis Board's `BoardLinesFacts` (`fact_sheet_from_board`) into one fact sheet. Every request reads it: the lesson sentences and the Analysis Board candidates; the lesson slot catalogue (`lesson_slot_catalogue`) reads it too. A value no engine search or measurement produced is `{"status": "unavailable"}`. Every fact has a stable ID (`fact_ids`: `position`, `played`, `best`, a line ID such as `L1` or `line-1`, `LINE:PLY`, an evidence ID, `factors` or `LINE:factors`) and a trim priority (`trim_priorities`). Every slot (`Slot.fact_id`), lesson sentence and board candidate names the fact it states. `tests/unit/test_narrator_request_digests.py` checks that, and that every request built from the recorded positions equals its recording (`tests/fixtures/narrator_request_digests.json`, rerecorded with `uv run python tests/helpers/narrator/request_digests.py`).

### Prompt budget (`explanations/request_budget.py`)

Every request must fit its provider's prompt budget (`prompt_token_budget`), estimated as characters / 2.4 (`estimated_prompt_tokens`):

- Ollama, local or operator: `num_ctx` less the 2,048-token answer reserve (`NARRATOR_NUM_PREDICT`), so 2,048 at the default 4,096.
- Any other provider: `PROMPT_TOKEN_TARGET`, 2,000.

A request over its budget is rebuilt from a smaller fact sheet (`trimmed_sheets`), one step at a time:

1. factor measurements;
2. the plies after the second of every line but the top one (`drop_line_tail`; the line records its full length in `full_plies`, and facts about the whole line, such as its material outcome or a mate at its end, are no longer offered);
3. every line but the top one, highest rank first, with the evidence that cites only it (`drop_line`).

Then the lowest-ranked sentences go: the last lesson sentences, or the last wordings of the last Analysis Board candidate (each candidate keeps its plain fact wording). The position, the played and best moves, the mistake and the top line are never trimmed. The first request within the budget is sent (`fitted`), and the reply is checked against the same trimmed menu, so a sentence or candidate left out cannot be chosen.

A request still over its budget is refused before dispatch (`_BudgetedProvider` raises `RequestTooLargeError`). The player gets the built-in wording; the outcome is `not_attempted` with the model and reason `request_too_large`, so it does not count against the model's acceptance rate. It is counted in `GET /v1/diagnostics/narrator` (`not_attempted_by_reason`), in Settings as lessons too long to send to the model (`too_large`), and by `spot64-cli narrator stats`. An Analysis Board candidate left out to fit the budget keeps its built-in wording; the response then has `source` `mixed` and `fallback_reason` `request_too_large`. Ollama's own check (a `prompt_eval_count` that reaches `num_ctx`) stays as a backstop.

### Narrator facts (`schemas/narrator-facts.schema.json`, `narrator-facts/1`)

A citation keeps the search ID, its root FEN, the chess variant and the selected principal variation in memory. The engine adapter captures the root and variant from the board it searches. The Analysis Board checks both before building facts from a result. Loading a V1 fact sheet by itself recovers its ordinary wording.

In a saved explanation, “Qc8+ comes before Qc4” ties both moves to their order in the cited excerpt. “Immediately” also requires consecutive plies. When the reader cannot establish the direction of an explicit timing claim, the player sees the text without its replay.

For saved lessons the fast and mate-source searches start before the played move. The reply and focused searches start after it. A reply replay starts with the player's move. An allowed-mate lesson can store two excerpts of the reply, and focused evidence can store its top variation both separately and in the ranked list. Each excerpt is checked against its original search and rank, so a shorter copy can coexist with a longer verified replay. The producer records the original mate-source search ID in the companion engine-analysis evidence alongside the fast and reply IDs. The original four-line search supplies the cited candidate and score, including when an eight-line search verifies the exercise or hint repair replaces the verification search. For a saved replay, the original candidate must support the score in the claim and any separately written overview. When the narrator joins its claims into one summary, each claim describes its own candidate. An opening sentence explicitly attributed to the played move describes the reply search. In both text fields, named SAN and UCI moves must occur in the displayed excerpt. Numbered variations include quiet pawn moves. PGN comments and symbolic or numeric annotations preserve the move sequence. Separate observations can name plies that are several moves apart. A square that starts a new clause can describe a location. A list of moves must follow the displayed order, and a stated first or last move must match that ply. The last displayed move and board determine its SAN suffix, the side in check and the result, including a draw, even if the original variation continues. A claim that a side wins the game must agree with the displayed outcome. Winning a tempo or the exchange describes play. For a stated mate, the candidate must support both the distance and the named side. “White can mate in nine” and “Black is checkmated in nine” both describe White delivering mate. When a sentence mentions mate and a side or distance, or uses compact mate notation, unrecognized wording keeps its text and hides its replay. An unscored claim can still replay a verified line. Historical records without the companion ID keep their words and other verified moves. A fresh account restore uses the same checks for every search role. A consistent portable backup carries the original references. Missing or conflicting references withhold the affected replay while preserving the words and exercise. The analysis evidence records the original searches even if Game Review later backfills new rows. The linked move review can also establish its before and after searches. An interactive coach lesson uses the same reply search for its focused evidence.

For a persisted replay, the linked positions in the same game supply the starting boards, and the ranked engine result supplies the score. A redundant FEN can be missing or stale. When an excerpt omits the score, the original search can still supply it. If the excerpt and original give different scores for the same candidate, the reader withholds that candidate’s replay. The same check applies to existing and restored lessons, including when the PV stops before mate. A terminal variation must also agree with the original mate score. The reader checks the excerpt’s moves against the original search and takes the candidate rank from that result, even when the copied list omits earlier candidates. When two linked searches share a prefix, both remain possible even if a copied excerpt is short or missing. For a legacy single-object result, its readable moves still count when checking possible sources. If a search becomes unreadable, its origin remains possible for continuations that agree with the moves read so far. The old mate template explicitly named the reply, so its continuation can be recovered from verified reply evidence and the game's linked positions. Other unresolved citations keep their ordinary explanation. Replay controls use checked claims and accepted lines from the lesson's verification search.

The schema is generated from the pydantic models in `explanations/facts.py` (`uv run python -m spot64.explanations.facts`); `tests/unit/test_narrator_facts.py` fails when the stored file is stale and parses every prompt built from the fixture corpus with `NarratorFacts.model_validate_json(..., strict=True)`.

| Object | Fields | Computed by |
|---|---|---|
| `factors` | `source` (factor module version), `points` (`before`, `played`, `best`: moves from the before-position, `quiet`), `engine_swing_cp`, `changes[]` (`key`, `name`, `kind`, `guide_name`, `compared_with`, `change_pawns`) | factor module at quiet positions; section 16 |
| `position` | `fen`, `side_to_move` (the learner), `material`, `played_move` and `best_move` (move facts), `evaluation_before`, `evaluation_after` (after the played move), `best_move_evaluation`, `evaluation_difference_cp` (best minus played, both centipawn scores only), `swing_cp`, `mistake_class` (`code` = `diagnosis.primary`, `name` from the taxonomy seeds) | python-chess; evaluations from stored searches |
| `evidence[]` | `evidence_id`, `kind`, `claim`, `line_ids`, `pieces` (square, piece, colour, payload role), `squares`, `tactic`, `mate_in`, `material_gain` | payload fields |
| `lines[]` | `line_id`, `origins` (payload fields), `begins_with_played_move`, `uci` (citable), `full_plies` (set when cut), `moves[]` | python-chess replay |
| move facts | `ply`, `side`, `mover` (`learner`/`opponent`), `san`, `uci`, `piece`, `captures` (piece, colour, square; en passant names the captured pawn's square), `check`, `checkmate`, `promotion`, `castling`, `material_after` (white, black, learner advantage; pawn 1, knight 3, bishop 3, rook 5, queen 9), `new_threats`, `evaluation_after` | python-chess; evaluation from stored searches |

`new_threats` lists the opponent-of-mover pieces, kings excluded, that are attacked by the mover and not defended after the move and were not attacked-and-undefended before it.

**Line coordinates.** Every line starts at the position before the learner's move. Lines searched from the position after it (`focused_line`, every `focused_multipv` entry, `proving_line`, `threat_move`, `incoming_threat`, and `mating_line` for an allowed mate) are prefixed with the learner's move. `fast_line`, `best_move`, `pinning_move`, every `mate_source_multipv` entry and a back-rank motif's `mating_line` start at the before-position as stored. Identical lines are merged (`origins` lists every source field); a line that is a prefix of another is merged into the longer one. Each line is cut after `MAX_LINE_PLIES = 8` plies and `full_plies` records the engine line's length. The validator accepts the cut lines only.

**Evaluations.** No engine search runs in the explanation path. Game analysis scores the lines before (see "Evaluations along lines" below). `StoredEvaluations.from_payload` maps positions to scores already in the payload: each `line_evaluations` entry to its position (source `line_pass`); the fast score to the position after `fast_line[0]` and to `evaluation_before`; the reply score to the position after the played move (`evaluation_after`); each `focused_multipv` entry to the position after the played move and that entry's first move; each `mate_source_multipv` entry to the position after its first move. Later searches overwrite earlier ones for the same position: the line pass first, then fast and reply (10 000 nodes), then focused and mate source (1 000 000 nodes). When the fast or reply score is missing (evidence stored ), `evaluation_before` or `evaluation_after` is the line pass score of that position. A move whose position no search scored has `evaluation_after` `{"status": "unknown"}`. Scores are converted to the learner's point of view; mates are `mate_in` full moves, negative when the learner is mated. `source` names the search.

**Evaluations along lines.** `score_verified_lines` (`chess/analysis/line_scoring.py`) runs in `run_analysis_for_game` for each lesson it prepares, before `resolve_explanation`:

1. `unscored_line_positions` lists the positions after each ply of each verified line of the referenced evidence (cut at `MAX_LINE_PLIES = 8`), and the line start when `evaluation_before` is unknown. It skips positions a stored search already scored and game-over positions (the move facts state checkmate or stalemate). Each position appears once, ordered by ply.
2. `BatchAnalysisAdapter.prefetch` loads the owner's saved searches of those FENs. A saved row is reused only at the exact key: FEN, engine identity (executable SHA-256, networks, every UCI option) and limits. Rows are never reused across engines.
3. The rest are searched through the job's batch adapter (the batch pool; no new pool, rule 14), `LINE_NODES = 10 000` nodes, MultiPV 1, up to the batch pool's concurrency at once. Every search is staged as an `EngineAnalysis` row with the job's other searches, on a `Position` row of the game. `GET /v1/games/{game_id}/positions` lists only the positions the game's moves reach, so line positions are not shown as moves of the game.
4. The scores are written to each item's payload as `line_evaluations`.

The per-call adapter (no pool, `SPOT64_ENGINE_POOL_ENABLED=0`) and `spot64 analyse` do not score lines: they would start one engine process per position (about 0.4 s each). Their lines keep only the stored scores.

**Line summary.** Each verified line has `evaluation_change` (`LineEvaluationChange`): `start` (`evaluation_before`), `end` (the `evaluation_after` of its last scored move), `end_ply`, and `change_cp` (`end - start`, learner's view, only when both are centipawns). It is absent when the start or every move is unscored.

**Measured** (linux-5090, AMD Ryzen Threadripper 9960X, Stockfish 18, one thread per engine, warm batch pool of 2, 50 narrator benchmark lessons; `tests/fixtures/record_narrator_line_evaluations.py` and a pooled run of the same function):

| Measure | Value |
|---|---|
| Searches per lesson | median 33, maximum 56 |
| Added engine time per lesson, batch pool of 2 | median 240 ms, p95 347 ms, maximum 355 ms |
| Added engine time per lesson, one engine | median 440 ms, maximum 699 ms |
| Line plies with a score, without the line pass | 272 of 2119 (12.8%) |
| Line plies with a score, with the line pass | 2098 of 2119 (99.0%) |

The 21 unscored plies are game-over positions. A game analysis prepares at most 5 lessons, so the added engine time is at most about 5 × 0.36 s per game on this machine.

Not in the prompt: the diagnosis confidence, `position_id`, `engine_analysis_id` and `producer` of each evidence item, unreferenced evidence, engine identities and configs, analysis IDs, the lesson's accepted moves and the lesson source analysis (MultiPV 2/4/8).

Measured prompt sizes on real Stockfish evidence are in section 6.

### Where variations are cut

| Stage | Cut | Reference |
|---|---|---|
| Adapter | all info fields except `pv` and score | `adapter.py:103-114`, `pool.py:158-168` |
| Fast pass | MultiPV 1, 10 000 nodes | `jobs.py:135-141`, `analyse.py:48`, `coach_interruption.py:205-210` |
| Focused pass | MultiPV 4 (jobs, CLI). Coach: MultiPV 1, 10 000 nodes, the fast reply reused | `jobs.py:152-155`, `analyse.py:84`, `coach_interruption.py:250` |
| Prompt and verified lines | every stored line of the referenced evidence (section 5), each cut after 8 plies with `full_plies` recorded; lesson source analysis excluded | `MAX_LINE_PLIES`, `verified_lines` in `facts.py` |
| Validator replay origin | every verified line is replayed from the **before** FEN; after-position lines carry the played move as their first move | `_validate_line`, `validator.py` |
| Local Ollama request | serialised request body > `SPOT64_LOCAL_LLM_MAX_REQUEST_BYTES` (default 256 KiB) raises `LLMProviderError` | `LocalOllamaLimits`, `local_ollama.py` |
| Local Ollama response | body > `SPOT64_LOCAL_LLM_MAX_RESPONSE_BYTES` (default 256 KiB) raises `LLMProviderError` | `LocalOllamaLimits`, `local_ollama.py` |
| Ollama calls in flight | both Ollama paths together, the local provider and the operator adapter: at most `SPOT64_LOCAL_LLM_MAX_CONCURRENT_CALLS` (1 or 2, default 2) across the whole process. A call over the limit raises `LLMProviderError` at once, so the explanation falls back to the template (`provider_error`). It never queues. A lesson stored with the template keeps it: a later analysis of the game skips a position that already has a lesson. This stops a few accounts on a server started with `--host 0.0.0.0` from holding the model for 180 s each. Slots are first come, first served: there is no fairness between accounts. The hosted adapter has no limit | `CALL_SLOTS`, `adapters.py` |
| Local Ollama time | `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS` (default 180 s, maximum 600 s) for model listing plus chat, one `asyncio.timeout`; 180 s covers a cold model load plus the slowest measured request. The evidence-free settings probe keeps 4 s | `LocalOllamaLimits`, `_PROBE_SECONDS`, `local_ollama.py` |
| Operator time | `llm.timeout_seconds` in the `SPOT64_LLM_CONFIG` TOML (default 180 s, accepted (0, 600]) is one total deadline for an explanation, shared by its requests, for `ollama` and `openai`. Running out of time raises `ExplanationDeadlineError`; built-in wording replaces any unfinished model wording and the outcome is `timeout` | `LLMProviderConfig`, `config.py`; `DeadlineClient`, `client.py`; `run_with_explanation_provider`, `assembly.py` |
| Coach | 0.25 s for consent read plus generation | `coach_interruption.py:39,139` |
| Ollama context | Both Ollama paths send `options.num_ctx`: the local provider reads `SPOT64_LOCAL_LLM_CONTEXT_TOKENS`, and the operator adapter reads `llm.context_tokens`. The default is 4096 (`DEFAULT_OLLAMA_CONTEXT_TOKENS`). A request may use `num_ctx` less 2,048 prompt tokens (section 5, "Prompt budget"). A response whose `prompt_eval_count` reaches `num_ctx` raises `LLMProviderError`, because Ollama drops the start of a longer prompt. | `test_llm_context_budget.py`, `test_request_budget.py` |

After-position lines (`focused_line`, `threat_move`, `incoming_threat`) are prefixed with the played move so that they replay from the before FEN. For example, `["g1f3", "g5g2"]` is the learner's Nf3 followed by Qxg2. A line from the after-position without the played move is rejected (`illegal_line_move`).

## 6. Providers (`src/spot64/providers/llm/`)

| Provider | Transport | Output contract | Reference |
|---|---|---|---|
| `OllamaExplanationAdapter` | `POST {base_url}/api/chat`, `stream: false`, `think: false`; `format` is a choice schema over the offered IDs for lessons, or the existing `GeneratedExplanation` schema for other requests. `options.num_ctx` is `context_tokens`. | `message.content` is strict JSON for a lesson choice, otherwise the existing `GeneratedExplanation`. A prompt that fills the context is rejected. | `adapters.py` |
| `HostedExplanationAdapter` | `POST {base_url}/v1/chat/completions`, bearer key from `llm.api_key_environment`, one forced strict function: `submit_lesson_sentences` for a lesson's sentence choice (`choose_frames`), `submit_grounded_explanation` for the Analysis Board and Game Review | `tool_calls[0].function.arguments` parsed the same way; `_strict_schema` marks every property required and removes defaults | `adapters.py` |
| `LocalOllamaExplanationProvider` | fixed `LOCAL_OLLAMA_BASE_URL = "http://127.0.0.1:11434"`; `_BoundedTransport` (no proxy env, no retries, no redirects, identity encoding only) | lists `/api/tags`, requires the granted model to be installed and not a `*cloud` name or remote entry (`_permitted_name`, `_models`), rechecks consent in a request hook (`_authorize_dispatch`), then delegates to `OllamaExplanationAdapter` with `context_tokens` | `local_ollama.py` |

`GeneratedExplanation` (`contracts.py:18-23`) is `claims: tuple[ExplanationClaim, ...]` with at least one claim. `ExplanationClaim` (`packages/chess-lesson-spec/src/chess_lesson_spec/claims.py:8-17`) has `text`, `evidence_ref`, `line` (UCI tuple, default empty), `certainty` (default `observed`) and `disclosure_level` (≥ 1).

`LLMProviderConfig.from_toml` and `create_llm_provider` (`config.py`) accept `template`, `ollama` (HTTPS, or loopback HTTP) and `openai` (HTTPS only, `_validated_base_url`). The optional `llm.voice` selects the narrator voice (section 14); an unknown name raises `LLMConfigurationError`.

Operator Ollama setup (`SPOT64_LLM_CONFIG` points at an absolute TOML path):

```toml
[llm]
provider = "ollama"
model = "spot64-narrator-gemma4-e4b-q3km:latest"
base_url = "http://127.0.0.1:11434"
context_tokens = 4096  # optional; sent as options.num_ctx
timeout_seconds = 180  # optional; total seconds per request
```

`llm.context_tokens` defaults to 4096 and accepts integers in [4096, 131072]; other values raise `LLMConfigurationError`. A request may use `context_tokens` less 2,048 prompt tokens, so the smallest accepted value leaves the prompt as many tokens as the answer (`MIN_OLLAMA_CONTEXT_TOKENS`). This value overrides a Modelfile `PARAMETER num_ctx` and is rejected for `openai`. `llm.timeout_seconds` sets the time limit of each request, for `ollama` and `openai`. It defaults to 180 s, the same as the local provider (`SPOT64_LOCAL_LLM_TIMEOUT_SECONDS`), and accepts numbers in (0, 600]; other values raise `LLMConfigurationError`.

The Analysis Board waits for the narration before it returns its response. The wait does not block other requests. A new explanation request from the same player cancels the earlier model call; closing the browser request does not. The analysis job also waits for the narration of each lesson. A server that accepts the request and does not answer holds each of them until the limit (180 s by default), then the template is shown. `llm.timeout_seconds` is one deadline for the whole request: the connection, the headers and the body. A server that sends its answer in slow pieces cannot exceed it.

### Default local model

The default narrator model is gemma-4-E4B-it at Q3_K_M. `providers/llm/narrator_model.py` pins it:

| Field | Value |
|---|---|
| Ollama name | `spot64-narrator-gemma4-e4b-q3km:latest` (`DEFAULT_NARRATOR_MODEL`) |
| Source | `unsloth/gemma-4-E4B-it-GGUF`, revision `bfc15c382204943c3a8fff0c750b94ae2364d7a3`, file `gemma-4-E4B-it-Q3_K_M.gguf` (4,058,137,728 bytes) |
| SHA-256 | `0980898d0e7d9c75cea05141bf4010393312101ef6cf5b31f8197e0de18655f4`, the file the benchmark ran (`benchmarks/narrator/narrator.toml`) |
| Modelfile | `MODELFILE_TEMPLATE`, identical to `benchmarks/narrator/modelfiles/gemma4-e4b-q3km.Modelfile` (`RENDERER`/`PARSER gemma4`, temperature 1, top_k 64, top_p 0.95), rendered with `num_ctx` 4096 and `num_predict` 2048 |
| Licence | Apache-2.0 (GGUF `general.license`), [Gemma 4 licence](https://ai.google.dev/gemma/docs/gemma_4_license); Spot64 does not ship the weights |
| GPU memory budget | 4 GiB (`NARRATOR_GPU_MEMORY_BUDGET_MIB`) |

`spot64-cli narrator install` (`cli/narrator.py`) is the install step. It stops with a message, and installs nothing, when `ollama` is not on `PATH`, when `127.0.0.1:11434/api/version` does not answer, or when no NVIDIA GPU has 4,096 MiB free (`nvidia-smi --query-gpu=name,memory.total,memory.free`; `--skip-gpu-check` for GPUs it can't read). Then it streams the file, hashes it while writing `<file>.part`, deletes it on a digest mismatch, writes the Modelfile next to it with `FROM ./<file>`, and runs `ollama create spot64-narrator-gemma4-e4b-q3km` there with `OLLAMA_HOST=127.0.0.1:11434`. It skips every step after the Ollama check when `/api/tags` already lists the model, and deletes the GGUF after `ollama create` unless `--keep-gguf`. It never loads the model. The manual steps are in the [user guide](user-guide.md#the-recommended-narrator-model).

Selection stays with the owner grant (section 7): nothing is enabled without consent. The probe returns `recommended_model`, and Settings preselects it when it is listed, unless the owner's saved grant names another listed model. A saved grant is never rewritten. Without a grant, without Ollama, or without the granted model in `/api/tags`, the template explanation is used and no evidence is sent (`test_without_a_local_model_the_template_explains`). The hosted (OpenAI-compatible) adapter sends no `think` field: it is not part of that API.

### Local Ollama limits

`LocalOllamaLimits.from_environment` (`local_ollama.py`) reads the bounds of one local explanation when `generate` runs. An invalid value raises `LLMConfigurationError`, which is not converted to a template fallback. The server checks every language model setting once at start (`check_llm_settings`, `providers/llm/startup.py`): `SPOT64_LOCAL_LLM_MAX_CONCURRENT_CALLS`, every bound below and, when `SPOT64_LLM_CONFIG` is set, its file, with every check `create_llm_provider` makes (`check_llm_config`), such as the base URL and the hosted API key variable. It does not start with an invalid value, even when no model is in use, and the error names the setting; errors from the file start with `SPOT64_LLM_CONFIG:`.

| Variable | Default | Accepted | Bounds |
|---|---|---|---|
| `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS` | `180` | (0, 600] | model listing plus chat, one `asyncio.timeout` and the httpx timeout |
| `SPOT64_LOCAL_LLM_MAX_REQUEST_BYTES` | `262144` (256 KiB) | [1024, 16 MiB] | serialised chat request, checked before any network I/O |
| `SPOT64_LOCAL_LLM_MAX_RESPONSE_BYTES` | `262144` (256 KiB) | [1024, 16 MiB] | each response body, checked while streaming |
| `SPOT64_LOCAL_LLM_CONTEXT_TOKENS` | `4096` | [4096, 131072] | `options.num_ctx`; a request may use 2,048 tokens less, and a prompt that fills it is rejected |
| `SPOT64_LOCAL_LLM_MAX_CONCURRENT_CALLS` | `2` | [1, 2] | explanations in flight across the process, local and operator Ollama together; a call over the limit raises `LLMProviderError` before any network I/O. `create_llm_provider` reads it for the operator adapter |

Ollama allocates the KV cache for the whole `num_ctx` when it loads the model, so increasing the context window increases memory use even when a prompt does not use all of it.

The settings probe (`detect_local_ollama`) sends no evidence and keeps a fixed 4 s deadline. The coach path keeps its 0.25 s budget (`coach_interruption.py`), so local narration of a coach interruption only succeeds with a model that answers within it.

## 7. Owner grant (local Ollama)

- Table `OwnerExplanationSettings(player_id, model, revision, voice)` (`explanations/settings.py`). `voice` (migration `20261127_26`) is nullable; NULL reads as the default voice (`stored_narrator_voice`).
- API router `/v1/players/{player_id}/explanation-settings` (`api/explanation_settings.py:18`):
  - `GET` returns `mode` `disabled` | `local` | `operator` and, in `local` mode, the saved `voice` (`get_explanation_settings`).
  - `POST /probe` calls `detect_local_ollama` and lists local model names, with `recommended_model` (section 6). It sends no evidence (`probe_explanation_settings`).
  - `GET /acceptance` returns, per model, the player's saved lessons where it was tried (section 17), in `operator` mode too (`get_explanation_acceptance`).
  - `PUT` takes `{model, consent}` and an optional `voice`. `consent` must equal `model is not None`. A `voice` without a model is rejected (422). An absent `voice` keeps the saved voice; a new grant without one gets the default. The model must be in the current local listing (503 if Ollama is unreachable, 422 if the model is not installed). The handler re-authorises under `lock_puzzle_player`, then inserts, updates (new `revision`) or deletes the row (`set_explanation_settings`).
  - Both write endpoints return 409 while `SPOT64_LLM_CONFIG` is set (`_require_settings_control`).
- Job fence: `_execute_analysis_job_async` selects `local_explanation_owner_generation` (deletion-audit count) in the same query as the game (`jobs.py:550`). `read_local_explanation_provider` (`settings.py:81-98`) returns a provider only if the committed grant's generation matches. It wraps the provider in `LocalNarratorProvider`, which carries the voice read with the grant. Its `still_authorized` closure requires the same `(model, revision)` at chat dispatch; a voice change does not revoke the grant.
- Client: `LocalExplanationSettings.tsx` in `SettingsScreen.tsx:91` (**Language model** and **Explanation voice** selects), API calls in `apps/spot64-web/src/api/explanationSettings.ts`.

## 8. Validator (`src/spot64/explanations/validator.py`)

`validate_generated_explanation` checks claim text on one of two paths:

| Path | When | Claim text check | Returned claims |
|---|---|---|---|
| Slot | `context.slots` is set: lesson provider output (`_grounding_context`) | `render_slot_text`: every slot is listed for the cited evidence item, and the prose outside the slots holds no notation and no chess word outside the item's vocabulary (section 13) | text with every slot filled by code; the replay reaches the claim’s cited slots (`slot_citation`) |
| Grammar | `context.slots` is unset: the Analysis Board template (`board_lines_grounding`), `attach_validated_explanation` callers, tests | `_validate_claim_text`, the claim grammar below | unchanged |

The slot path does not run the claim grammar. On the slot path an `evidence_ref` wrapped in one pair of quotes that a model copied from the slot list is read without them when the inner ID is known (`_unquoted_evidence_ref`). Each lesson retains the replay required by its grounded slots. The Analysis Board uses the candidate choices in section 12.

| Reason | Raised when |
|---|---|
| `unknown_slot` | a `{...}` names no slot of this position, or braces are malformed (`{played`, `{}`, `{Played}`) |
| `slot_not_in_evidence` | the slot exists for another evidence item of this position, not the cited one |
| `chess_token_outside_slot` | the prose outside the slots holds chess content (section 13) |
| `unsupported_claim` | the prose outside the slots states a relational claim no fact of the cited item supports (section 13, claim rule); a lesson choice uses different IDs that would render the same sentence, names an unknown ID or an ID in the wrong role, omits a required detector lead, or chooses only half of a factor pair |
| `negated_claim` | the prose outside the slots states a negated relational claim ("you are not up a piece"); no fact records an absence |
| `unrecognised_claim` | the prose outside the slots holds a chess word or claim that no rule reads (`claims.CLAIM_PREDICATE`), for example "this is a forcing idea" or "you trapped the queen"; a lesson reply is valid JSON but not a choice of the required shape |

A local reply that cannot be decoded as strict JSON is a `provider_error`, not a rejection (section 9).

It raises `GroundedExplanationValidationError` with a `reason` code (`REJECTION_REASONS`) on the first failure:

1. `requested_hint_level < 1`.
2. The context FEN does not parse.
3. Duplicate evidence IDs in the context.
4. Per claim (`_validate_claim`):
   - `evidence_ref` is blank or not among the referenced evidence IDs;
   - `certainty` ranks above `maximum_certainty`. The default is `observed` and `resolve_explanation` does not override it, so `likely` and `certain` are always rejected;
   - `disclosure_level` > `requested_hint_level` (3);
   - `line` non-empty and (`_validate_line`): any move is malformed UCI, or illegal when replayed from the context FEN, or the line is not a prefix of a verified line for that `evidence_ref` (the narrator-facts lines, section 5);
   - `text`, slot path: see the table above;
   - `text`, grammar path (`_validate_claim_text`): a fixed grammar reads SAN and UCI moves, squares, pieces with colour, evaluations in pawns or centipawns, mate-in-N, material won or lost, check, side to move, castling, promotion, en passant and named tactics, and checks each against the cited evidence item, its payload and every board its lines reach. A chess token outside the grammar rejects the claim (`unparsed_chess_token`). A chess word or claim that no grammar rule reads ("this is a forcing idea", "you trapped the queen") rejects it as `unrecognised_claim` (`claims.CLAIM_PREDICATE`).

Facts and the claims they admit:

| Claim form | Accepted when | Rejection reason |
|---|---|---|
| an evaluation (`8.5 pawns`, `-0.4`, `850 cp`) | within 25 cp (`EVALUATION_TOLERANCE_CP`) of a payload score, a stored evaluation of the narrator facts (`StoredEvaluations.numbers`: before, after the played move, after each scored move) or the best-minus-played difference | `evaluation_not_supported` |
| mate in N | N equals a payload or stored mate distance, or a verified line ends in mate after N moves | `mate_not_supported` |
| material balance: `White is up a knight`, `you are down 2 pawns`, `your opponent is behind in material`, `material is equal` | some board of the cited evidence (before, after, or any position of its lines) has exactly that learner-or-side advantage in pawn units (pawn 1, knight 3, bishop 3, rook 5, queen 9, exchange 2), the sign for `ahead/behind in material`, or zero for `equal` | `material_not_supported` |
| attack or threat on a piece: `Qxg2 attacks the rook on h1`, `threatens the undefended knight` | some board of the cited evidence has a piece of that type (and colour and square, when named) attacked by the other side; with `undefended`, also not defended | `threat_not_supported` |
| `hangs`, `hanging`, `undefended`, `en prise` | a line proves a material gain, or some board has a non-king piece attacked and not defended | `material_not_supported` |

Verified evaluations for a claim come only from its cited evidence item; another item's scores do not admit it.

The payload field `board_multipv` and the list field `best_differences_cp` are read as evidence. A signed evaluation at the end of a sentence (`scored +1.50.`) is read as an evaluation. The reason `missing_line` is raised by the Analysis Board path, not by `validate_generated_explanation` (section 12).

On success the validator returns `Explanation(text=" ".join(claim.text …), claims=…)`; on the slot path both hold the rendered text.

`attach_validated_explanation` is a second entry point with an added FEN-match check. None of the three callers uses it.

## 9. Template fallback

`TemplateExplanationProvider.explain` renders a template using the evidence referenced by the diagnosis. Allowed mate names the first reply and stores the legally verified continuation from the lesson position as a claim. The player can expand it in the lesson.

Paths that return the template instead of LLM output:

| # | Condition | Reference |
|---|---|---|
| 1 | `SPOT64_LLM_CONFIG` unset and no `local_provider` (no grant, generation mismatch, operator mode, or CLI) | `assembly.py:139-148`, `settings.py:72-73,85-90` |
| 2 | `[llm] provider = "template"` | `assembly.py:151-152` |
| 3 | `create_llm_provider` returns `None` (template config only) | `assembly.py:156-157,164-165` |
| 4 | The evidence cannot be rebuilt for the lesson sentences (section 5); reason `invalid_evidence`, a warning names the cause; no provider is called | `_attempt_frame_choice` in `assembly.py`, `lesson_frame_menus` in `lesson_frames.py` |
| 5 | `LLMProviderError` from `generate` or `choose_frames`: HTTP error or non-2xx, invalid JSON (including duplicate object keys in a choice), prose response schema mismatch, no choices or tool call, wrong function name, prompt filled the Ollama context; local: model not installed or not permitted, request or response over its byte limit, encoded or ambiguous framing, length mismatch. Outcome: `provider_error` | `assembly.py`, `adapters.py`, `local_ollama.py` |
| 5a | `GroundedExplanationValidationError` (section 8), including a reply that decodes as JSON but does not pass the lesson choice validation. Repeated entries in the `frames` array keep only their first occurrence; they do not by themselves cause a fallback. Outcome for a failed check: `rejected`, with the validator's reason code | `assembly.py`, `lesson_frames.py` |
| 5b | `ExplanationConsentWithdrawn` before any request for the explanation is sent. Outcome: `not_attempted` | `assembly.py`, `local_ollama.py` |
| 6 | `ExplanationDeadlineError`, including the coach's short generation budget. Outcome: `timeout` | `assembly.py`, `coach_interruption.py` |
| 7 | Consent read raises `SQLAlchemyError`: provider `None`, then path 1 | `settings.py:75-78` |

Failures that do **not** fall back. These propagate to the caller: `ExplanationTemplateError` (raised before any LLM call, because the template is computed first), `LLMConfigurationError` (bad config file, missing API key env var, non-HTTPS URL, invalid `SPOT64_LOCAL_LLM_*` value), and a wiring error if the selected lesson provider does not implement `choose_frames`.

`record_narrator_outcome` counts these outcomes in process (section 17). Attempted fallbacks emit `explanation_template_fallback` with the pipeline and reason code, never evidence. The LessonSpec `Explanation` has no field naming its source.

## 10. After resolution: storage, API, client

- `fill_lesson_hints` (`learning/exercises/hints.py:54-62`) runs after `resolve_explanation` in all three callers. It replaces `explanation.visualizations` with level-3 hint drawings plus one `AnimateLineCommand` per lesson-source candidate line. Engine lines shown on the board therefore come from the lesson source analysis, not from the LLM.
- `verify_lesson` checks the lesson, including visualizations (`verification/verifier.py:99-100`). It does not check explanation text.
- The lesson is stored in `PersistedLessonOpportunity.lesson_spec` and served through `GET /v1/games/{game_id}/learning-opportunities` (`api/games.py:266`), `GET /v1/learning/session` (`api/learning.py:331`), game review (`api/game_review.py:47`) and `critical_interruption` on play moves (`api/play.py:130-139,539-546`).
- On the slot path the stored `explanation.text` and `claims[].text` hold the rendered text: the slot names are not stored, and the stored format is unchanged.
- The client renders `explanation.text` only: `CriticalMomentReview.tsx:171-174`, `DailyTrainingScreen.tsx:184`, `OwnedGameReview.tsx:301`. `claims` and `claims[].line` are not rendered. `CriticalMomentReview` also appears in `PlayScreen.tsx:1522`, `PgnImportScreen.tsx:157` and `PuzzlesScreen.tsx:342`.

## 11. Gaps

- Coach focused evidence uses a 10,000-node MultiPV 1 search.
- Lesson source analysis is not passed to the prompt directly.
- The explanation records no source; fallbacks are logged and counted.
- The `calculation.stopped_too_early` template uses `focused_line` with a count from `proving_line`; the count and printed line may come from different searches.

## 12. Analysis Board line explanations

`POST /v1/analysis/position/explanation` (`api/analysis_explanation.py`) explains the engine lines of any position. No diagnosis or stored evidence is involved.

```mermaid
flowchart TD
    REQ["player_id, fen, multipv?, nodes?, depth?"] --> ADM["free_analysis_board + free_analysis_manager<br/>api/insights.py (same checks as /v1/analysis/position)"]
    ADM --> SLOT["ExplanationCalls.claim: the latest request per player wins<br/>cancel the player's running model call<br/>read the provider grant, close the request session"]
    SLOT --> HINT["EnginePoolManager.analyze_hint(board, nodes, depth)<br/>hint admission, 3 s deadline, hint cache"]
    HINT --> SL["scored_legal_lines: one score kind, PV legal to its end<br/>first multipv lines (default 3)"]
    SL --> LS["analyze_hint_positions: plies 2 to 8<br/>10 000 nodes each, same admission and deadline"]
    LS --> BF["build_board_lines_facts<br/>board-lines-facts/1"]
    BF --> TPL["Validated line templates and optional SF11-checked lead"]
    TPL --> RUN["Resolve operator config or owner grant once"]
    RUN -->|"provider"| GEN["Choose wording for the reviewed idea and remaining candidates<br/>one provider, voice and deadline"]
    GEN --> VAL["Keep one entry and its verified replay per candidate"]
    RUN -->|"no provider"| RESP["lines (White view), claims with line_id and cited UCI prefix, facts, source, fallback_reason"]
    VAL --> RESP
```

**Search.** The endpoint reuses the free-analysis search: the interactive pool, the hint admission (no queue, 250 ms acquisition, 3 s wall deadline, at least two interactive engines) and the hint cache. With no `nodes` or `depth` the call is `analyze_hint(board)` with the default budget, so the explanation covers the lines `POST /v1/analysis/position` returned for that position, from the same cached search. `nodes` may only lower the hint node budget (`[limits.hint]` or 200 000); `depth` adds a depth limit (1 to 245) while the node and time limits still apply; both are part of the cache key. `multipv` (1 up to the hint MultiPV, default 3) selects how many of the ranked lines are explained; it does not change the search. Out-of-range values return 422 before any search; an ended position returns 409; no usable line evicts the cached search and returns 503.

**Lines.** `scored_legal_lines` keeps a MultiPV entry only if it has exactly one of `score_cp`/`score_mate` and its whole PV replays legally; `/v1/analysis/position` uses the same filter. The full principal variation reported by the engine is in the facts, the verified lines and the response. The narrator receives candidate IDs and offered wordings.

**Facts** (`explanations/board_lines.py`, `schemas/board-lines-facts.schema.json`, regenerate with `uv run python -m spot64.explanations.board_lines`):

| Object | Fields |
|---|---|
| `position` | `fen`, `side_to_move`, `material`, `evaluation` (line 1's score) |
| `lines[]` | `line_id` (`line-1` ...), `rank`, `evaluation`, `difference_from_best_cp` (line 1 minus this line, both centipawns), `depth`, `seldepth`, `wdl`, `uci` (full line), `moves[]` (the move facts), `outcome` |
| `outcome` | `material_change` (pawn units won over the line, `line_material_gain`), `material_at_end`, `checks_by_side_to_move`, `checks_by_opponent`, `ends_in_checkmate`, `ends_in_stalemate`, `first_move_threats` (the first move's `new_threats`) |

Evaluations are from the side to move's point of view. A line's MultiPV score (source `analysis_board_pass`) is the `evaluation_after` of its first move. Plies 2 to `MAX_LINE_PLIES = 8` carry the per-move searches below (source `line_pass`); later plies are `unknown`. Each line has `evaluation_change`: the board position's score (line 1) against the line's last scored move (section 5, "Line summary"). In move facts, `mover: "learner"` is the side to move.

**Per-move scoring.** The request has one deadline, `HINT_DEADLINE_S = 3.0` s from before the line search. After the line search, `board_line_positions` lists plies 2 to 8 of each explained line, ordered by ply then line; positions equal to a line's first-move position, repeated positions and game-over positions are skipped. `EnginePoolManager.analyze_hint_positions` scores them in that order:

- Same admission as the hint: no queue, 250 ms acquisition, at least two interactive engines, one hint at a time. Busy capacity scores nothing.
- One interactive engine, `LINE_NODES = 10 000` nodes, MultiPV 1, each board with its moves from the board position (repetition history).
- It stops at the request deadline. A position not searched by then is `unknown`; the request still succeeds. An engine error also leaves the rest `unknown`.
- Results are cached (1024 entries) by position, moves, node budget and the engine's analysis identity (executable SHA-256, networks, every UCI option), so a cached search is never reused for another engine.

**Measured** (linux-5090, Stockfish 18, cold caches, the 12 recorded positions; `tests/fixtures/record_analysis_board_line_evaluations.py` records the searches):

| Explained lines | Positions per request | Added engine time per request | Hint search |
|---|---|---|---|
| MultiPV 3 (default) | median 15, maximum 21 | median 176 ms, maximum 208 ms | median 228 ms, maximum 282 ms |
| MultiPV 4 | median 22, maximum 28 | median 245 ms, maximum 331 ms | median 220 ms, maximum 270 ms |

On this machine every ply up to 8 is scored well inside the deadline. On a slower machine the deadline cuts the later plies first.

**Grounding.** Each displayed candidate owns its evidence ID, score, board facts and verified move sequence. The API returns the engine lines and their explanations together. Selecting an explanation highlights its evidence and previews the position through the final cited move.

**Template.** `template_board_claims` reads the fact sheet (section 5), names each candidate and describes one board observation. Immediate facts cite the first move. Later outcomes cite the supporting continuation. `template_board_explanation` runs these claims through the same validator: the template is grounded by construction, and a rejection is a bug that raises instead of being shown. `tests/unit/test_board_lines.py` validates it for the 12 recorded positions at MultiPV 1 to 4.

**Provider.** The Board checks the best line for a reviewed idea from any of the 56 groups. A supported idea occupies that candidate’s entry and uses the reviewed wording choices. The remaining candidates share one request. Each offers a complete board observation, voice-specific wording and, when available, a score or mating move. Code fills the slots and attaches the replay. Free-form cross-candidate prose was intentionally removed by the [decision on #43](https://github.com/spot64-chess/spot64/issues/43#issuecomment-7493335029). Older experiments with mixed wording are historical benchmark records.

Both requests use the same resolved provider, supplied operator HTTP client and chosen voice. The model budget starts after the engine checks. The lead and detail share one monotonic deadline set by `SPOT64_LOCAL_LLM_TIMEOUT_SECONDS` for a local grant or `llm.timeout_seconds` for an operator provider (both default to 180 s). Expiry cancels the active generation and prevents another dispatch. Each local chat still checks the player's grant before sending evidence.

**Response source.** The API emits one entry per displayed candidate, in rank order. It accepts exactly one offered wording under that candidate’s ID. Missing, duplicate and unsupported choices use the built-in explanation for that candidate. Extra IDs have no entry. The source is `narrator` if the model selected every displayed wording, `mixed` if it selected some, and `template` if it selected none. Diagnostics count one attempt per explanation and one reason for partial or complete fallback.

**Admission and cancellation.** The latest explanation request from a player wins. `ExplanationCalls` (in-process state on `app.state`) keeps each player's latest request and running model-call task. On arrival, after the request checks, `claim` makes the request the player's latest and cancels the model call the player has running; cancelling it closes the provider's HTTP stream. `run` starts the model call as a task only if the request is still the latest; an older request that is still in its engine search returns 409 `A newer explanation request from this player replaced this one` without calling the model, and so does a request whose running call was cancelled. So each player has at most one model call running; other players are not affected. The engine search and the per-move scoring are not cancelled: the one 3 s request deadline bounds them. The endpoint does not rely on client disconnects: behind `IdempotencyMiddleware`, a Starlette `BaseHTTPMiddleware`, `Request.is_disconnected()` never reports one, so an abandoned call keeps running until the same player's next explanation request cancels it, or until it ends. After the provider grant is read (`read_local_explanation_provider` re-checks the grant on its own connection), the endpoint closes the request session, so no DB connection or transaction is held during the search or the generation.


**Client.** Analysis Board and Game Review replace the shown engine rows with the lines from the explanation response. Every claim button names the rank and opening move. Hover or focus highlights the cited plies. Selecting the button previews the final cited position and opens a multi-move row. Selecting it again returns to the study position.

## 13. Fact slots

On the slot path, the narrator writes prose with named slots; code writes every chess token. For example the claim text `You played {played}, but {capture:best}.` renders as `You played Nf3, but Bxg5 captures the black queen on g5.` Module: `src/spot64/explanations/slots.py`. Ollama lessons use complete sentences instead (section 5).

**Reviewed weak-square helper.** For one standalone line, `theme_for_line` checks the line and calls `voice_reviewed_idea`. Both accept the owner's `local_provider`, operator `environment`, optional operator HTTPX `client` and `voice` override. The result cites the caller's evidence ID and the full checked replay prefix, including moves before the entry square. For a response with multiple generations, check the lines with `reviewed_idea_for_line` first. Run one `run_with_explanation_provider` callback for the response and pass its provider and voice directly to `generate_reviewed_claim`. This keeps all wording within the response's budget.

The model chooses between two slot templates for the configured voice. The server accepts a single observed claim with an allowed template, the prompt's evidence reference, an empty line and disclosure level 1. It fills the slots with the checked side, piece and origin, entry square and colour, numbered move, consequence and pawn coverage. When generation is disabled, unavailable or invalid, the helper returns the detector's original explanation.

For Blackburne–Wilson (position 31208), the installed SmolLM2-360M-Instruct Q8_0 produced the two accepted readings below. Revoking the Settings grant produced the third.

| Terse · accepted | Playful · accepted | Built-in · fallback |
| --- | --- | --- |
| White’s queen on e5 reaches the light square e6 with 20. Qe6+ and checks the king on g8. | Where can White’s queen on e5 get in? Try the light square e6. With 20. Qe6+, it checks the king on g8. | With 20. Qe6+, White’s queen moves from e5 to the light square e6 and checks the king on g8. |

All three continue with “After that move, no black pawn guards e6, and none can reach a square that guards it just by moving straight ahead.” Each claim cites `line-1` and the moves `g4d1 e5e6` (`19...Bxd1 20. Qe6+`).

In the earlier Board benchmark, which requested both a lead and details for the best line, SmolLM2 produced both voices but ended its full-line JSON inside a string. The Board kept the accepted lead, supplied template details and returned `mixed` with `provider_error`. The standalone Game Review caller also produced both voices with the same two replay moves.

To exercise the Settings grant, two voices and revocation with a real local model, set `SPOT64_TEST_REVIEWED_VOICE_MODEL` to its installed Ollama name (including the tag) and run `uv run pytest tests/integration/test_explanation_settings.py -k installed_model_words_reviewed_idea`. The test uses a disposable player and database.

**Why.** The slot approach allows chess tokens to be rendered from verified facts rather than generated as prose.

### Catalogue

`lesson_slot_catalogue(LessonFactSheet)` and `board_slot_catalogue(BoardFactSheet)` (`board_lines.py`) build a `SlotCatalogue`: per evidence item, a map from slot name to `Slot(name, value, meaning, moves, phrase)`. `value` is rendered by code; `moves` are the UCI moves the value states (the benchmark counts coverage from them); `phrase` marks a value that starts with a word, which is capitalised at a sentence start. `source` labels a value from another module (the factor module version on factor slots); `group`, `listed` and `preview` shape the prompt only; `cite` supplies the replay prefix when that differs from the moves spoken in `value`. A short line reference states the opening move and cites the complete variation.

**Prompt layout.** `SlotCatalogue.prompt` lists each slot once: the position slots, then each line's slots under `Line L:` (the line value cut to `PROMPT_LINE_PLIES = 6` plies with its length, the clause slots of the first `PROMPT_CLAUSE_PLIES = 2` plies with the mover, and one note for every `{move:L:N}`), then each evidence item as `evidence_ref "ID"; lines ...:` with its own slots and `Allowed plain words: ...` (the item's vocabulary and factor names that hold a chess word). It ends with the factor module version (or `No factor slot: no cause was measured, so name no cause.`) and an example claim text built from the position's own slots. Validation accepts every slot of the catalogue, listed or not.

| Slot | Value (example) | Present when |
|---|---|---|
| `{played}` | SAN of the learner's move (`Nf3`) | always (lessons) |
| `{best}` | SAN of the engine's best move (`Bxg5`) | `position.best_move` is set |
| `{mistake}` | mistake class name (`Missed capture`) | always (lessons) |
| `{eval_before}`, `{eval_after}` | signed pawn units, learner's view (`+8.50 pawns`), or `mate in 2 for the learner` / `for the opponent` | the evaluation is not `unknown` |
| `{eval_diff}` | `8.90 pawns` | `evaluation_difference_cp` is set and positive |
| `{line:L}` | a reference to the candidate (`the continuation after 3.Bxg5`) with the full line retained as evidence | line `L` is in the evidence item's `line_ids` |
| `{move:L:N}` | SAN of ply N of line L | one bare move per variation across the explanation, including aliases such as `{first:L}`. A claim can name a later move when its event slot explains that same ply. The full line remains available for replay. |
| `{capture:K}` | `Bxg5 captures the black queen on g5` | the move captures |
| `{check:K}` / `{mate:K}` | `Bb5+ gives check` / `Qh4# is checkmate` | the move checks / mates |
| `{threat:K}` | `Nd5 attacks the undefended black queen on c7 and black rook on a8` | the move's `new_threats` is not empty |
| `{promotion:K}`, `{castle:K}` | `e8=Q promotes to a queen`, `O-O castles kingside` | the move promotes / castles |
| `{tactic}` | `knight fork`, `pin`, `skewer`, `discovered attack`, `back-rank mate`, `overloaded defender` | the evidence item's `tactic` is one of these |
| `{mate_in}` | `mate in 1` | the evidence item's `mate_in` is positive |
| `{material_gain}` | `a material swing of 9 points` | the evidence item's `material_gain` is not zero |
| `{piece:N}` | `the black queen on g5` | Nth entry of the evidence item's `pieces` |
| `{factor:KEY:played}` | `after your move, your score for king safety fell by 0.65 pawns` | a factor change from the position before the move passed (section 16) |
| `{factor:KEY:best}` | `after your move, your score for king safety is 0.60 pawns lower than after the best move` | a factor change against the best move's line passed |
| `{square:N}` | `e7` | Nth entry of the evidence item's `squares` |

`K` is `played`, `best` or `L:N` (ply N of line L). Position slots (`played`, `best`, their clause slots, `mistake`, evaluations) are listed for every evidence item; line and evidence slots only for their own item. `{material_gain}` does not say which side gains, because the payload field does not.

On the Analysis Board each candidate offers its own `{fact:line-K}`, filled with a complete board-checked observation. A choice can add the candidate’s score or name its mating ply. The model receives the permitted texts and their rendered meanings. The API looks up the chosen text under its candidate ID and attaches the verified moves. The lesson prose rules below continue to apply to lesson generation.

### Prose rule set and vocabulary rule

The prose outside the slots (each slot replaced by a placeholder) is checked by `chess_words_outside_slots` against two fixed, case-insensitive patterns. `CHESS_PROSE` is their union.

| Pattern | Rule | Covers |
|---|---|---|
| `NOTATION` | always rejected | a digit (squares, SAN, UCI, move numbers, evaluations, mate counts, `+150 cp`); `#`, `O-O`/`0-0`, figurines |
| `CHESS_WORDS` | rejected unless the facts contain the word | piece names; `white`, `black`; check and mate forms; capture, take, exchange and trade forms; tactic and move-type words (fork, pin, skewer, discovered, back rank, overload, deflect, decoy, sacrifice, zwischenzug, en passant, promote, castle); threat, attack, hang, undefended, defend, en prise; material, centipawn, win, lose, gain, ahead, behind, advantage, equal; `a-file`, `a-pawn`, kingside, queenside, file, rank, diagonal |

**Vocabulary rule.** A `CHESS_WORDS` match passes when each of its words is in the cited evidence item's vocabulary (`SlotCatalogue.vocabulary`), or when it lies inside the ending of a passed Threats factor name (`SlotCatalogue.phrases`). The vocabulary is the words of four kinds of fact names:

| Source | Example | Words |
|---|---|---|
| slot names listed for the item, except `{factor:...}` slots | `{capture:best}`, `{threat:L1:2}`, `{mate_in}` | capture, best, threat, mate ... |
| the mistake class name | `Missed direct threat` | missed, direct, threat |
| the evidence tactic | `knight_fork` | knight, fork |
| names of passed factor changes outside the Threats group (lessons and Analysis Board lines) | `king safety`, `queen vulnerability`, `connected pawns` | king, safety, queen, vulnerability, connected, pawn |
| names of passed Threats factor changes (`factor_names`) | `rook threats`, `knight pressure on the queen` | a name ending in "threats" with its head noun: "rook threats" or "threats", never a bare "rook"; any other only as the whole name |

A Threats name does not admit its piece words on their own. Where another factor name admits a piece word to the vocabulary, it still does not prove a claim about that piece: a queen vulnerability score does not show that a queen is trapped. `{factor:...}` slot names add no word. Piece words in a rendered factor slot name a score, not a piece on the board; the display label does not exempt those words from checks in free prose.

**Pawn unit after a slot.** The word `pawn` or `pawns` right after an evaluation, difference or factor slot (`{eval_diff} pawns`, `{eval:line-1} pawns`, `{factor:king_safety:played} pawns`) repeats the unit the value already ends with. It is dropped before the checks and from the rendered text (`_PAWN_UNIT_AFTER_SLOT`). After `{material_gain}` (points) it stays a chess word. Before `in material` or `of material` the word stays and the vocabulary rule checks it. The claim rule reads the text as written: a slot used as a count ("you are {eval_diff} pawns up", "up {eval_diff} pawns", "wins {eval_diff} pawns") never matches a material fact (`SLOT_AMOUNT`), because the slot states an evaluation, not material. A sentence that has a slot as the pawn amount and material wording anywhere in it is rejected as `unsupported_claim`. The material words are: material, ahead, behind, in front, richer, extra, lead, short, plus, capture, win, gain, lose, "{eval_diff} more pawns" and "have {eval_diff} pawns". Two examples: "you are {eval_diff} pawns, up in material" and "your opponent leads by {eval_diff} pawns". A sentence about the score is exempt from both checks: it has an evaluation word (evaluation, eval, score, swing, rating, assessment, difference, value) and no material word (material, capture, win, gain, lose, piece, have). "Score: you capture {eval_diff} pawns" stays rejected. Examples are "the evaluation is down {eval_diff} pawns" and "that costs {eval_diff} pawns of evaluation". No stored benchmark claim is rejected by these checks.

Words compare in lower case with a plural `s` removed (`threats` = `threat`); other forms do not match (`threatened` is not `threat`). The rule is one mechanism over the facts; it has no phrase list. Squares, moves, numbers and evaluations stay rejected because they contain a digit; colour words, `advantage` and `equal` stay rejected because no fact name contains them; a piece-on-square phrase needs a square.

| Text | Position | Result |
|---|---|---|
| `Your move, {played}, missed a direct threat, as seen in line {line:L2}.` | missed direct threat | passes |
| `After {played}, your piece on d2 became a {mistake}.` | any | `chess_token_outside_slot` (`2`) |
| `{played} missed a threat.` | missed capture, no threat slot or factor (`a301qp92:21`) | `chess_token_outside_slot` |
| `After {played}, your king safety suffered.` | no king-safety factor | `chess_token_outside_slot` |

A grammar-suite text without notation may pass when the facts name its words, for example `Check the opponent's captures before moving.` where check and capture slots exist.

### Claim rule

A relational claim can hold no chess word and no notation: "You are up a piece" passed the vocabulary rule on the starting position. `claims.unsupported_claim` reads the prose outside the slots with a closed table of patterns (`CLAIM_RULES`, `src/spot64/explanations/claims.py`) and rejects the claim as `unsupported_claim` unless a fact of the cited evidence item (`SlotCatalogue.claims`, `ClaimFacts`) supports it, side and sign checked. It runs after the vocabulary rule, so `unsupported_claim` and `negated_claim` count only the outputs the claim rule rejects and the slot-token rule passed, and it only adds rejections: a supported claim still needs its chess words named ("you won the exchange" also needs "won" and "exchange" in the vocabulary).

| Topic | Examples | Supported by |
|---|---|---|
| material balance | you are up a piece, you're a pawn down, you have an extra pawn, material is level | a fact position (the root, or after any move of the item's lines, the played move or the best move) with that learner material advantage; units pawn 1, piece 3, exchange 2, rook 5, queen 9, and a piece or rook may be one pawn more ("about a minor piece") |
| material change | you won the exchange, your opponent wins a piece, this loses a pawn, costs you a pawn | a move of those lines whose material advantage minus the root's is that |
| evaluation | you are winning, your opponent is better, you are in serious trouble, your position is bad, the evaluation favors you, you have a decisive advantage, the position is equal | an engine score of the root, the best move or a line move: better 50 cp, winning 200 cp, equal within 50 cp (`BETTER_CP`, `WINNING_CP`, `EQUAL_CP`) |
| king safety | your king is safe, the opponent's king is exposed, your king safety suffered, your pawn shelter is intact | a passed King factor change with that sign |
| threats | the opponent has no counterplay, you have the initiative; bare counterplay, compensation | a passed Threats factor change with that sign (a bare word: any sign) |
| piece activity | your pieces are passive, you are cramped, you have more space, your mobility improved | a passed Pieces, Mobility or Space factor change with that sign |

Side words: `you`, `your`, `the learner`, `the side to move` are the learner (the Analysis Board's side to move); `your opponent`, `the opponent`, `they`, `their` the other side. A claim with no side word ("{played} wins a piece", "the position is winning") holds when either side has the fact. A judgement around a factor name ("your king safety is poor", "... is stronger") is read with its sign, so a passed factor name no longer licenses any predicate. Plain tone is not read: "you can do better", "you were better off playing {best}", "you are better than this", "they are better prepared than you think", "you are struggling with this pattern", "that shows real initiative" pass; "ahead of the curve" and "behind on the clock" are no claim, though their chess word still meets the vocabulary rule (`tests/unit/test_narrator_claims.py`).

Measured on the start position of the Analysis Board through the endpoint with an Ollama HTTP double: "You are up a piece." and "Your opponent has no counterplay." were accepted on the base and fall back to the template on the head.

**Moments (claim rule).** A claim is checked at the position its clause names: the move it is about, "before {played}", or the end of a named line. A clause that names no move is checked at the position before the played move, and parts of one clause that name different moves are checked separately. A side-free claim takes either side's fact. A negated claim ("you are not up a piece", "you aren't losing") is rejected as `negated_claim`, because no fact records an absence. A chess word or claim that no pattern reads, and that is not one of the item's own fact names, is rejected as `unrecognised_claim`: an unchecked claim is not shown. A king, threats or activity claim about the best move needs a factor change against the best move with the opposite sign: the change is the played move minus the best move, so "the best move keeps your king safer" and "your king is weaker than after the best move" state the same change, and "the best move makes your king weaker" is rejected.

**Replay.** `python -m benchmarks.narrator.replay_grounding` validates each stored claim against rebuilt grounding contexts and reports any changed results. [Grounded wording](evaluation/grounded-wording.md) measures false acceptances and false rejections on independently labelled cases and on this replay.

**Looseness.** A clause slot of any ply admits its word for the whole item. The word then carries no square, move or number, so it cannot state which piece is threatened.

**Limits.** A slot value is true by construction, but the prose may still relate two true slots wrongly (for example "after `{best}`, `{threat:L2:2}`" when line L2 does not start with the best move). Clause slots (`{capture:K}`, `{threat:K}`) state the move inside the value to keep such relations local. The mover words in the slot list (`your move`, `your opponent's move`) help the model attach a move to the right side.

### Contract decision

The output contract is `GeneratedExplanation` claims with `text`, `evidence_ref`, `line`, `certainty`, `disclosure_level`. The evidence scope keeps a claim to one item's slots and the cited line links claims on the Analysis Board. The slot list is the only user message; `line` remains in the contract, the prompt asks for `[]`, and code fills it from the claim's slots (section 8).

### Benchmark

`benchmarks/narrator/run_benchmark.py` records, per claim, `slots`: each slot name the text uses, its rendered value (`null` when not listed) and the UCI moves the player actually reads. A move or event at a later ply records only that move. Its complete replay prefix is kept in the explanation’s citation. New mate-event records also set `stated_result` to `mate` because the rendered clause says checkmate. Each run records `slots_used` (all claims' slots in order). Coverage (played move, key move, result) of a record with `slots_used` is counted from the listed slots only (`slot_coverage`): a move counts when a used slot's moves or rendered SAN hold it; the result counts when a used slot's value or recorded `stated_result` names it. Records without `slots_used` use the claim-text count. `chess_token_outside_slot`, `unsupported_claim` and `negated_claim` count as false chess statements; the per-reason counts (`claim_rejection_reasons`, `fallback_reasons`) keep the claim rule's fallbacks apart from the slot-token rule.

## 14. Narrator voice

For prose, a voice sets the tone and sentence style of the plain words around the slots. For Ollama lessons, it guides the choice of checked sentences and whether to include an opener. Neither path adds a chess fact or asks the model to reason.

| Voice | Prompt fragment (start) |
|---|---|
| `coach` (default) | a calm, friendly coach; short, encouraging sentences |
| `terse` | as few plain words as possible; no greetings, praise or filler |
| `playful` | lively, everyday words; a warm, cheerful tone; short sentences |

**Prompt.** For the Analysis Board and Game Review, `with_voice` adds the voice fragment and a reminder that all slot rules still apply. The facts JSON and slot list do not depend on the voice. For lessons, `_FRAME_CHOICE_STYLE` in `assembly.py` tells Coach to choose a short, helpful explanation, Terse to use the fewest sentences and no opener, and Playful to choose a short explanation with a fitting opener. Every voice gets the same menu.

**Checks.** Voice does not change validation. Analysis Board and Game Review wording retain their slot and vocabulary checks. Lessons must still choose valid offered IDs, include any required lead, and choose both or neither sentence of a factor pair (sections 5 and 8).

**Selection.** `run_with_explanation_provider` picks the voice in this order:

| Source | Where | Absent |
|---|---|---|
| `voice=` argument | `resolve_explanation`, `resolve_board_lines_explanation` (benchmark, tests) | next source |
| operator | `voice` in the `[llm]` table of `SPOT64_LLM_CONFIG` | `coach` |
| local grant | `OwnerExplanationSettings.voice`, set in **Settings → Downloads → Local explanations** | `coach` |

Example operator file:

```toml
[llm]
provider = "ollama"
model = "gemma4:12b"
base_url = "http://127.0.0.1:11434"
voice = "terse"
```

**Benchmark.** `voice` in the `[run]` table of `benchmarks/narrator/narrator.toml` (default `"coach"`) is passed to `pipeline_entry` as `voice=` and recorded in the run header and the summary. One runs file holds one voice; resume refuses a different voice. To compare voices, run once per voice and compare the summaries (grounding pass and coverage).

## 15. Factor module

The factor module computes the evaluation of a position as named factors so the narrator can describe move-related changes (section 16). It is a Python port of the Stockfish Evaluation Guide (hxim, GPL-3.0, commit `63ff375`), which documents the Stockfish 12-era classical evaluation. Module: `src/spot64/explanations/factors/`. The narrator reads the module through factor facts (section 16).

**API.** `evaluate_factors(board)` takes a python-chess board or a FEN and returns a `FactorReport` (White's point of view, internal units; `FactorReport.to_pawns` divides by 206):

| Field | Content |
|---|---|
| `terms` | all 125 guide functions under their guide names and groups; `white` = value on the position, `black` = value on the colour-flipped position |
| `contributions` | 48 named parts (for example `Hanging`, `King danger`, `Passed block`) with White and Black middle-game and end-game values, net values and the tapered total |
| `groups` | Material, Imbalance, Pawns, Pieces, Mobility, Threats, Passed pawns, Space, King, Winnable: the sums of their contributions |
| `phase`, `scale_factor`, `middle_game`, `end_game`, `tempo`, `rule50`, `evaluation` | the guide's taper inputs and its `Main evaluation` |

A side value belongs to the side that earns it, as in the guide: White's `King danger` measures White's attack on the black king. `Imbalance total` and `Winnable` are net only.

**Parity.** `tests/unit/test_factors_parity.py` compares every term for both sides with the guide's JavaScript across curated positions and sampled repository fixtures. Reference values are committed in `tests/fixtures/factors/seg_reference.json.gz`, so CI needs no Node. Regeneration instructions are in `tests/helpers/factors/regenerate_reference.py`.

**Stockfish 11 comparison.** `tests/helpers/factors/sf11_compare.py` records the Stockfish 11 `eval` trace and compares net middle-game and end-game group totals in internal units. The tolerance is 50 units (about 0.25 pawn) per group and phase.

**Speed.** The port uses a padded board with precomputed attack tables and per-position caches. A unit test enforces a 50 ms mean evaluation budget.

**Limits.**

- The guide is the classical Stockfish evaluation, not the engine that judges moves (Caissa, or Stockfish with NNUE). Its factors explain a score; they do not replace the engine's judgement.
- The guide skips Stockfish's specialized endgames (KPK, KRK and others) and has no search, so factor values in those endgames and in tactical positions describe the static position only.
- The module needs exactly one king per side and no pawn on the first or last rank (`ValueError` otherwise).
- Pure Python on python-chess: no engine binary and no network access at runtime.

## 16. Factor facts

Factor changes across each mistake are narrator facts, so the narrator can name why the engine's score changed. The engine judges; a factor change is stated only when the engine's verdict agrees with it. Module: `src/spot64/explanations/factor_facts.py`.

**Three points.** `narrator_factor_facts` measures the factor module (section 15) at:

| Point | Position | Line followed |
|---|---|---|
| `before` | before the learner's move | none |
| `played` | after the learner's move and the engine's reply line | the verified line from `focused_line`, else `focused_multipv[1]`, else the played move alone |
| `best` | after the engine's best move and its line | the verified line from `fast_line`, else the best move alone |

**Quiet positions.** `quiet_ply` follows a line from its first move to the first quiet position, within `quiet_ply_limit = 8` plies. Quiet: the side to move is not in check, and the line's next move is neither a capture nor a check. At the end of a line the engine names no next move, so quiet also needs no pending capture: no legal capture of an undefended piece, of a more valuable piece, or en passant. A point with no quiet position is `quiet: false` and is not measured. On the 50 benchmark positions, `played` is not quiet in 11 (mostly allowed mates, whose lines are checks to the end) and `best` in 6.

**Rule.** A change is `played` minus a reference point (`before` or `best`), in pawns (internal units / 206), from the learner's point of view. It becomes a fact only when both hold:

1. its size reaches its threshold: the `overrides` value of its group or part, else the value of its kind;
2. its sign agrees with the engine swing between the two points: the engine score at the `played` position minus the score at the reference position (`before`: `evaluation_before`; `best`: the score at the `best` position), read from the per-move evaluations of the verified lines (section 5), learner's view; a mate counts as ±(100 000 − distance). When either score is unknown, the swing across the mistake is used: the score after the learner's move minus the score before it, or `-swing_cp`. A zero or unknown swing gives no fact.

`FactorFacts.swings` records the swing each comparison used and its `source`: `points` (scores at both measured positions) or `mistake` (the fallback).

**Config table** (`FACTOR_CONFIG`). The thresholds and overrides are fitted on recorded positions; the fit and its records are in [the factor calibration report](evaluation/factor-calibration.md).

| Field | Value | Meaning |
|---|---|---|
| `thresholds["group"]` | 0.10 pawns | smallest change of an evaluation group without an override (passed pawns, space) |
| `thresholds["term"]` | 0.10 pawns | smallest change of one named part of a group without an override |
| `overrides` (groups) | King 0.75, Threats 0.60, Mobility 0.35, Pieces 0.35, Pawns 0.25 | per-group value, by guide name |
| `overrides` (parts) | King danger 0.45, Hanging 0.35, Minor threat 0.30, Slider on queen 0.30, Pawn push threat 0.25, Flank attack 0.20, Trapped rook 0.20; 0.15 for Bishop pawns, Connected bonus, King protector, Passed file, Restricted, Rook on file, Rook threat | per-part value, by guide name |
| `quiet_ply_limit` | 8 plies | longest walk to a quiet position |
| `excluded_groups` | Material, Imbalance, Winnable | never stated: capture and material slots state material; Imbalance and Winnable are scaling terms |
| `max_changes` | 3 | facts per comparison, largest first |
| `max_board_changes` | 2 | facts per Analysis Board line |

**Names.** Groups: pawn structure, piece placement, mobility, threats, passed pawns, space, king safety. Parts have plain names (`GROUP_NAMES`, `TERM_NAMES`), for example `King danger` is `king attack` and `Shelter strength` is `pawn shelter`. A part that is the only part of its group (Mobility, Space) is stated as the group. Each name gives the slot key (`king safety` → `king_safety`) and the words the vocabulary rule admits; a Threats name admits them only with its head noun (section 13).

**Facts and slots.** `NarratorFacts.factors` (`FactorFacts`, schema `narrator-facts/1`, optional, so earlier documents stay valid) holds `source` (`FACTOR_SOURCE`, `spot64-factors/1, Stockfish Evaluation Guide 63ff375`), the points, the swing and the passed changes. Each change is a slot: `{factor:KEY:played}` (against `before`) and `{factor:KEY:best}` (against `best`), shared by every evidence item and labelled with the source (`Slot.source`). Analysis Board: `BoardLineFacts.factors` for lines 2 and later compares the line's quiet position with line 1's, with the swing the score at this line's quiet position minus the score at line 1's (else this line's score minus line 1's); its slots are `{factor:KEY:line-K}`. Values are rendered by code and name their position, so they stay true wherever the model places them.

**Prompt size.** The model gets the system prompt and the slot list only (section 5). `estimated_prompt_tokens` divides characters by 2.4, and `tests/unit/test_narrator_prompt_size.py` checks the Analysis Board prompt against `PROMPT_TOKEN_TARGET = 2000` estimated tokens.

**Limits.**

- The factors are the classical Stockfish evaluation (section 15), not the engine that judges. A factor fact names a part of the classical evaluation whose change agrees in sign with the engine; it does not prove that part caused the engine's score.
- The sign rule does not compare sizes: a 0.3-pawn factor change can accompany a 9-pawn swing.
- A group and one of its parts can both pass (king safety and king attack).
- Lines are the stored verified lines, cut at 8 plies (section 5); a line that is still forcing at its end gives no measurement.

## 17. Observability

The Analysis Board response and each Game Review branch report an `outcome`: `accepted`, `not_attempted`, `rejected`, `timeout`, `provider_error` or `invalid_evidence`. Except for `not_attempted`, the outcome carries the provider and model name (for example, `ollama/qwen3.5:9b`). A rejection also carries the validator's reason. A mixed Board explanation has a fallback outcome: some model wording passed, but some claims still use the built-in wording. The Board's existing `source` and `fallback_reason` fields stay compatible.

The process counts outcomes separately for `lesson`, `board` and `review`. Game Review counts each displayed branch separately. When the Board already requested a lead and the grant is withdrawn before the details request, it keeps the checked lead, uses built-in details, and keeps the attempt. This is a `provider_error` fallback unless the lead already timed out. The counts reset when the server starts and contain no model names, evidence, prompts, model output or player data.

Game analysis and coach interruptions save `explanation_outcome`, `explanation_reason` and `explanation_model` with each lesson. Lesson APIs return the outcome beside the LessonSpec, and player data exports carry it. Lessons and exports made before this change have no recorded outcome; that is different from `not_attempted`. Earlier versions cannot read a lesson saved with reason `request_too_large`, so migration `20261214_31` changes no schema but refuses to downgrade while one exists, and exports that can contain one are archive format 1 (`ARCHIVE_VERSION`, `api/player_archive.py`; [player archive versions](player-archive.md#versions)).

**Acceptance rate.** `lesson_acceptance` (`explanations/acceptance.py`) counts one player's saved lessons per model; models are never pooled. A model's `tried` is every lesson with an outcome other than `not_attempted`, and `passed` is those with `accepted`. `too_large` counts the lessons not sent to the model because their request was over its prompt budget (`not_attempted`, reason `request_too_large`, the only non-attempt saved with a model). Lessons with no recorded outcome are left out. From 20 tried (`MINIMUM_TRIED_FOR_RATE`), the rate comes with a 95% Wilson score interval; below that, only the counts. The rest are counted by outcome, and rejections also by validator reason. `GET /v1/players/{player_id}/explanation-settings/acceptance` needs the player's token and lists the model of a local grant first, as `ollama/<model>`, even before it has tried a lesson, then the others, latest lesson first. Settings shows one line per model. `spot64-cli narrator stats [--player ID] [--json]` (`cli/narrator_stats.py`) prints the same counts for every player from the database in `SPOT64_DATABASE_URL`, opening SQLite read-only. Analysis Board and Game Review explanations are not saved, so only the process counters below count them.

New narrator benchmark runs count timeouts separately. Earlier committed runs included timeouts in `provider_error`; compare those two reasons combined across the change.

| Counter | Incremented when |
|---|---|
| attempts | A provider is selected for an explanation; consent withdrawn before dispatch does not count |
| accepted | The provider's wording passed validation and replaced the template |
| not_attempted | Built-in wording was used without a provider attempt |
| fallbacks by reason | An attempted explanation used built-in wording due to `invalid_evidence`, `timeout`, `provider_error` or a validator rejection |

Every finished attempt is accepted or counted under one fallback reason. A request in flight, or one ended by an unexpected exception, has an attempt only. An explanation with no attempt does not enter the fallback rate.

**Endpoint.** `GET /v1/diagnostics/narrator` (`api/diagnostics.py`) is read-only and needs no player token. It answers only a loopback client (`127.0.0.1`, `::1`); other clients get 403. The desktop shell token applies as for every other route. The response has `Cache-Control: no-store`.

```json
{
  "lesson": {
    "attempts": 12,
    "accepted": 9,
    "not_attempted": 5,
    "fallbacks": 3,
    "fallback_rate": 0.25,
    "fallbacks_by_reason": {"provider_error": 1, "timeout": 2}
  },
  "board": {
    "attempts": 0,
    "accepted": 0,
    "not_attempted": 1,
    "fallbacks": 0,
    "fallback_rate": null,
    "fallbacks_by_reason": {}
  },
  "review": {
    "attempts": 0,
    "accepted": 0,
    "not_attempted": 2,
    "fallbacks": 0,
    "fallback_rate": null,
    "fallbacks_by_reason": {}
  }
}
```

`fallback_rate` is `fallbacks / attempts`, or `null` before the first attempt.

```bash
curl -s http://127.0.0.1:8001/v1/diagnostics/narrator  # spot64-cli serve default port
```

## 18. Concept library

Code decides every chess term the narrator may name. The concept library finds each concept on the board, in a move or in the engine line. It returns a plain fact that names the pieces and squares. A fact never holds a score, a count or a factor name. Module: `src/spot64/explanations/concepts.py`. Each fact is a `ConceptFact`: the concept, the sentence, and the squares the sentence names. Code reads the squares from the sentence, so the two always agree.

Check, interposition, pin, checkmate and stalemate are in the role-labelled fact generator. The library does not repeat them.

**Entry points.**

| Function | Input | Concepts |
|---|---|---|
| `position_concepts(board)` | a position | hanging and trapped pieces, back-rank weakness, overloading, pawn structure, blockade, outpost, weak square, bad bishop, files, space |
| `move_concepts(board, move)` | a position and a legal move | fork, skewer, discovered attack or check |
| `intent_concepts(board, move, line, move_score_cp=, best_score_cp=, threat_line=)` | the move, the engine's best line after it, the move's and the best move's scores (mover's view) and, for prophylaxis, the opponent's best line if the mover passed | sacrifice, compensation, initiative, prophylaxis |

Scores only decide a concept; they never reach the text.

**Definitions** (approved by Sydney, 2026-11-28). Piece values are 1, 3, 3, 5 and 9. A move "loses material" when its static exchange loses at least one pawn. In the static exchange (`static_exchange`), each side recaptures with its least valuable piece and stops when recapturing loses.

| Concept | Rule |
|---|---|
| Fork | After the move, the piece attacks two or more enemy pieces (the king counts, pawns do not). After every legal reply, it can take one of them with gain. A reply that gives check only delays the fork when the mover can answer the check and the fork then holds again (up to two checks in a row). A move that ends the game is no fork. |
| Skewer | After the move, a bishop, rook or queen attacks the king, or a piece worth more than the piece behind it. The line piece is the piece that moved, or a piece the move uncovers (a discovered skewer). After every legal reply, it can take the piece behind with gain, or the front piece with gain when that piece stays. A check only delays the skewer, as for a fork. The piece behind is never a pawn. It is no skewer when the opponent's reply wins at least as much (its static exchange), or when the move ends the game. The text says what falls when the front piece moves and when it stays; a king can only move. |
| Discovered attack or check | A queen, rook or bishop that did not move attacks a new piece (not a pawn) after the move. A new attack on the king is a discovered check. The attack is geometric: the fact does not say that a capture is legal or wins material. |
| Hanging piece | A piece (not a pawn or king, as in the lesson diagnosis rule) can be taken for nothing, or by a less valuable piece. Only legal captures and recaptures count, so a pinned piece attacks and defends only what it can take. |
| Trapped piece | The piece is attacked, staying loses material, and every move it can make loses material. No other safe move saves it. A piece pinned to its king is not called trapped: the pin is its fact. |
| Back-rank weakness | The king is on its first rank. Each square in front of it holds its own piece or is attacked. An enemy rook or queen can give mate on that rank. |
| Overloading | One piece is the only piece that can legally take back on two attacked squares. The opponent takes one, the defender recaptures without loss, and the other is then unguarded and taken, with a gain of material. A king can be the defender. A queen trade that then wins only a pawn does not count. |
| Passed, isolated, doubled, backward pawn | Passed: no enemy pawn ahead on its file or the files next to it, and no enemy pawn can take it en passant now. A rear doubled pawn can be passed. Doubled: two pawns of one side on a file. Isolated and backward: the factor module's terms. An isolated pawn is not also called backward, as in the factor module's pawn term. The backward fact names the enemy pawn that blocks the pawn, or that attacks the square in front of it. |
| Blockade | A piece stands on the square in front of an enemy passed pawn. |
| Outpost, weak square | The factor module's outpost square: on the fourth to sixth rank, guarded by a pawn, and no enemy pawn can attack it in this pawn structure. An enemy pawn that is blocked or backward does not count; the fact then says that this pawn is held back as the pawns stand now. A knight or bishop on it stands on an outpost. Empty, it is a weak square for the opponent. |
| Bad bishop | Most of the bishop's own pawns stand on its colour, and at least two of them are fixed by enemy pawns. The bishop can stand outside its pawns, so the fact does not say that they block it. |
| Open and half-open file | Open: no pawns on the file. A rook on an open or half-open file: the factor module's rook-on-file term. |
| Space | One side scores higher on the factor module's space term, and its space area is at least `SPACE_MARGIN` (3) greater. The fact names its advanced central pawns. |
| Sacrifice | After the engine's best line from the move, the mover is at least two pawns down. The move's score is within half a pawn of the best move's score. The mover is not in check, and the loss is at least two pawns more than the opponent already threatened to win. The captured pieces alone must make that difference. The fact lists captured pieces; a pawn that promotes is not given up. |
| Compensation | Only after a sacrifice. Each fact names one gain along the line: checks on the enemy king, the enemy king drawn off its first rank, a pawn that becomes passed (a pawn that was already passed does not count), or a rook or queen on a newly opened file. The text never uses the word "compensation". |
| Initiative | The move and the mover's next moves in the line make a run of at least three forcing moves. Forcing: a check, a capture, or a threat (a new winning capture, or a mate in one that was not there before). A recapture or a move out of check counts only when it gives check. |
| Prophylaxis | Before the move, the opponent's best line after a pass wins at least a pawn. After the move, the engine's best line wins less than a pawn. The threatened move is now illegal, or its exchange now fails, and no capture wins material on the square of the threatened capture. The move is not a check, a capture or a threat. |

**Example facts.**

- "Nc7+ is a fork: the white knight on c7 attacks the black rook on a8 and the black king on e8, and one of them is lost."
- "Nc1+ opens a skewer: the white rook on e1 attacks the black king on e5, and when the king moves, the white rook on e1 takes the black rook on e8."
- "the black knight on d6 blockades the passed pawn on d5."
- "d3 is prophylaxis: it stops Black's Nxe4, which would have won the white pawn on e4."

**Tests.** `tests/unit/test_concepts.py` has at least one positive and one negative position for each concept, checked with python-chess. It also checks that no fact text holds a number outside a square or move, or the word "compensation".


**Limits.**

- A fork or skewer must hold after every legal reply. After a check, the mover must keep the forking or skewering piece on its square. A run of more than two checks breaks it.
- Overloading needs the defender's recapture to be safe. Prophylaxis is not stated for a piece that steps out of the threatened capture.
- A skewer needs the line piece to stay on its square, so it is not found when the front piece can take the line piece, even if that loses material. The piece behind can be guarded when taking it still wins material.
- A move that gives mate makes no fork or skewer.
- Prophylaxis is not stated against a quiet threat that stays legal and safe after the move.
- The rules are narrow on purpose. A discovered attack has no pawn target. Back-rank weakness needs a mate now. A half-open file needs a rook on it.
- A discovered skewer needs the front piece to be newly attacked. A skewer opened by a piece that steps out from between the front piece and the piece behind is not found.
- The intent concepts trust the engine line they are given. A line cut in the middle of an exchange can show material that the next move wins back.
- The library is not yet wired into the narrator facts. The voice pipeline states its facts one at a time.
