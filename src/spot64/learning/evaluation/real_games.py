"""Offline, engine-derived diagnosis measurement (not independent coach review).

Run: uv run python -m spot64.learning.evaluation.real_games [--check]
Support is the number of emitted diagnoses, TP + FP. Reference labels use the
played move and recorded million-node source/reply PVs, never fast signals or
composer evidence.
The independent oracle accounts for exchanges locally on the capture square.
Every registered detector is arbitrated in isolation so a stronger competing
cause cannot hide false positives in this report.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any

import chess

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.orchestration import (
    CandidatePosition,
    FastPassConfig,
    FastPassOrchestrator,
)
from spot64.learning.diagnosis.arbitration import arbitrate_diagnoses
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.diagnosis.models import DiagnosisCandidate, LearningOpportunity, PlayerContext
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.evaluation.deep_reference import missed_check_corrected_reference_labels
from spot64.learning.evaluation.lichess_themes import wilson
from spot64.learning.evaluation.motif_holdout_protocol import CODES as MOTIF_HOLDOUT_CODES
from spot64.learning.evaluation.motif_holdout_protocol import (
    MeasurementIdentity,
    validate_recording,
)
from spot64.learning.evaluation.motif_reference import (
    reference_labels as motif_holdout_reference_labels,
)
from spot64.learning.evaluation.tactics_holdout_protocol import CODES as TACTICS_HOLDOUT_CODES
from spot64.learning.evaluation.tactics_holdout_protocol import validate_provenance
from spot64.learning.evidence.composer import allowed_mate_line, compose_candidate_evidence
from spot64.learning.evidence.models import Evidence
from spot64.learning.plugins.interfaces import PatternDetector
from spot64.learning.plugins.registry import PluginKind, PluginRegistry

CORPUS = Path(__file__).resolve().parents[4] / "tests/fixtures/real_games/recorded.json"
FRESH_CORPUS = CORPUS.with_name("fresh80_recorded.json")
ALLOWED_MATE = "threat_processing.allowed_mate"
MISSED_CAPTURE = "threat_processing.missed_capture"
TRUST_HOLDOUT_CORPUS = CORPUS.with_name("trust_holdout_recorded.json")
TRUST_HOLDOUT_PREREGISTRATION: str | None = "f388d968c2eb86d186bd14c61c6ff126e1fc0c49"
TACTICS_HOLDOUT_CORPUS = CORPUS.with_name("tactics_holdout_recorded.json")
MOTIF_HOLDOUT_CORPUS = CORPUS.with_name("motif_holdout_recorded.json")


@dataclass(frozen=True)
class TacticsMeasurementIdentity:
    preregistration_commit: str
    recording_sha256: str
    pgn_sha256: str


# Only the measured-data phase may populate these independent byte pins.
TACTICS_HOLDOUT_MEASUREMENT: TacticsMeasurementIdentity | None = TacticsMeasurementIdentity(
    preregistration_commit="f388d968c2eb86d186bd14c61c6ff126e1fc0c49",
    recording_sha256="68a6c2cbe8a8230f844e85265769d4057e9ade88648a4357ecf63ae6d398b50c",
    pgn_sha256="653cbc0d643af543d8fff47ea130146a2705686648024276e8a2721e40040622",
)
MOTIF_HOLDOUT_MEASUREMENT: MeasurementIdentity | None = MeasurementIdentity(
    preregistration_commit="d1cb51c59dd8f273c319fe356cb2a26ec5f83b4f",
    recording_sha256="9677855c7e544a489864f03ab58cce0b6ec6fb541adf7f9a9275ee48073b2be1",
    pgn_sha256="a8c82c5b12f9d1615be8c3c6ba045b10fc5fbfaa37752404c627775b73b01353",
    manifest_sha256="21552abc457b2a3fb3707d6150060070a608d8904e7f2d5cf18edf3e7b14c6c7",
    protocol_sha256="e9ab8ec9e0834fccdd2774c4915a70be113e531c07ac6a80f3bd140f09600b2a",
    source_revisions_sha256="fddba7eb7f921e2982147514398b36918d8c7e150ec5d8cc617d276882309b19",
)
ORIGINAL_GATED_CODES = frozenset(
    {
        "board_awareness.hanging_piece",
        "threat_processing.missed_check",
        "threat_processing.missed_direct_threat",
    }
)
# A confirmed mate suppresses these; one emitted beside it is a detector defect.
MATERIAL_CODES = frozenset(
    {
        "board_awareness.hanging_piece",
        "threat_processing.missed_direct_threat",
        "threat_processing.missed_capture",
    }
)
ESTABLISHED_GATED_CODES = ORIGINAL_GATED_CODES | {ALLOWED_MATE, MISSED_CAPTURE}


class RecordedAdapter:
    """Exact FEN/config lookup for the real pipeline; missing calls fail closed."""

    def __init__(self, game: dict[str, Any]) -> None:
        self.game = game
        board = chess.Board()
        self.fens = [board.fen()]
        for san in game["moves"]:
            board.push_san(san)
            self.fens.append(board.fen())

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        if nodes == 10_000 and multipv == 1:
            return EngineAnalysis(config={}, raw_result=self.game["fast"][self.fens.index(fen)])
        for index, raw in self.game["focused"].items():
            if fen == self.fens[int(index) + 1] and multipv == 4:
                return EngineAnalysis(config={}, raw_result=raw)
        for index, source in self.game["sources"].items():
            if fen == self.fens[int(index)] and multipv <= source["config"]["multipv"]:
                return EngineAnalysis(
                    config=source["config"], raw_result=source["raw_result"][:multipv]
                )
        raise ValueError(f"Unrecorded analysis request: {fen}, nodes={nodes}, multipv={multipv}")


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def support(self) -> int:
        return self.tp + self.fp

    @property
    def precision(self) -> float | None:
        return self.tp / self.support if self.support else None

    @property
    def gate_verdict(self) -> str:
        precision = self.precision
        if precision is None or self.support < 10:
            return "insufficient support"
        if precision >= 0.80:
            return "pass"
        return "below precision threshold"

    @property
    def trusted(self) -> bool:
        return self.gate_verdict == "pass"


def check_scores(scores: dict[str, Score], trusted: frozenset[str]) -> bool:
    return all(code in scores and scores[code].trusted for code in trusted)


def detector_registry() -> PluginRegistry:
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    return registry


async def _detections(
    registry: PluginRegistry,
    codes: Iterable[str],
    candidate: CandidatePosition,
    moves: list[str],
    before: chess.Board,
    *,
    reply: EngineAnalysis,
    source: EngineAnalysis,
) -> tuple[list[Evidence], dict[str, list[DiagnosisCandidate]]]:
    """The evidence for one move, and what the production detector of each code makes of it.

    ``reply`` and ``source`` are the million-node searches of the positions after and
    before the move, by the engine whose diagnoses are measured.
    """
    played_move = moves[candidate.move_index]
    evidence = compose_candidate_evidence(
        before_board=before,
        after_board=chess.Board(candidate.fen),
        history_san=moves[: candidate.move_index + 1],
        initial_fen=None,
        position_id="recorded",
        fast_analysis=candidate.before_analysis,
        reply_analysis=candidate.after_analysis,
        mate_source_analysis=source,
        focused_analysis=reply,
        played_move=played_move,
        swing_cp=candidate.swing_cp,
        stockfish_swing_cp=candidate.stockfish_swing_cp,
    )
    opportunity = LearningOpportunity(
        opportunity_id="recorded",
        position_id="recorded",
        player_id="recorded",
        played_move=played_move,
        engine_eval_before=0,
        engine_eval_after=-candidate.stockfish_swing_cp / 100,
    )
    detections = {}
    for code in codes:
        detector = registry.get(kind=PluginKind.PATTERN_DETECTOR, name=code)
        assert isinstance(detector, PatternDetector)
        detections[code] = await detector.detect(
            opportunity, evidence, PlayerContext(player_id="recorded")
        )
    return evidence, detections


async def shown_code(
    registry: PluginRegistry,
    candidate: CandidatePosition,
    moves: list[str],
    before: chess.Board,
    *,
    reply: EngineAnalysis,
    source: EngineAnalysis,
) -> str | None:
    """The one mistake Spot64 names for a move, or None: the trusted codes arbitrated together."""
    evidence, detections = await _detections(
        registry, sorted(TRUSTED_CODES), candidate, moves, before, reply=reply, source=source
    )
    chosen = arbitrate_diagnoses(chain.from_iterable(detections.values()), evidence)
    return None if chosen is None else chosen[0].skill_id


async def diagnosed_codes(
    registry: PluginRegistry,
    codes: Iterable[str],
    candidate: CandidatePosition,
    moves: list[str],
    before: chess.Board,
    *,
    reply: EngineAnalysis,
    source: EngineAnalysis,
) -> set[str]:
    """The codes the production detectors emit for one move, each arbitrated alone."""
    evidence, detections = await _detections(
        registry, codes, candidate, moves, before, reply=reply, source=source
    )
    diagnosed = {
        code
        for code, detected in detections.items()
        if arbitrate_diagnoses(detected, evidence, trusted_only=False) is not None
    }
    if diagnosed & MATERIAL_CODES and any(
        allowed_mate_line(item.payload) is not None for item in evidence
    ):
        raise AssertionError("Confirmed mate was emitted as a material diagnosis")
    return diagnosed


async def measure(path: Path = CORPUS) -> dict[str, Score]:
    # Keep logical siblings even when the recording points to a renamed backup.
    resolved_path = path.resolve()
    is_tactics_holdout = resolved_path == TACTICS_HOLDOUT_CORPUS.resolve() or (
        TACTICS_HOLDOUT_CORPUS.name in (path.name, resolved_path.name)
    )
    is_trust_holdout = resolved_path == TRUST_HOLDOUT_CORPUS.resolve() or (
        TRUST_HOLDOUT_CORPUS.name in (path.name, resolved_path.name)
    )
    is_fresh = resolved_path == FRESH_CORPUS.resolve()
    is_motif_holdout = resolved_path == MOTIF_HOLDOUT_CORPUS.resolve() or (
        MOTIF_HOLDOUT_CORPUS.name in (path.name, resolved_path.name)
    )
    if is_trust_holdout and TRUST_HOLDOUT_PREREGISTRATION is None:
        raise ValueError("trust holdout measurement has not been pinned")
    if is_motif_holdout:
        if MOTIF_HOLDOUT_MEASUREMENT is None:
            raise ValueError("motif holdout measurement has not been pinned")
        corpus = validate_recording(
            path,
            (CORPUS, FRESH_CORPUS, TRUST_HOLDOUT_CORPUS, TACTICS_HOLDOUT_CORPUS),
            MOTIF_HOLDOUT_MEASUREMENT,
        )
    elif is_tactics_holdout:
        identity = TACTICS_HOLDOUT_MEASUREMENT
        if identity is None:
            raise ValueError("tactics holdout measurement has not been pinned")
        corpus_bytes = path.read_bytes()
        if hashlib.sha256(corpus_bytes).hexdigest() != identity.recording_sha256:
            raise ValueError("tactics holdout recording checksum differs from the measured fixture")
        corpus = json.loads(corpus_bytes)
        validate_provenance(corpus, identity.preregistration_commit)
        pgn = path.with_name("tactics_holdout_real_games.pgn")
        if (
            hashlib.sha256(pgn.read_bytes()).hexdigest() != identity.pgn_sha256
            or corpus["provenance"]["pgn_sha256"] != identity.pgn_sha256
        ):
            raise ValueError("tactics holdout PGN checksum differs from recording provenance")
        prior_ids = {
            game["id"]
            for prior in (CORPUS, FRESH_CORPUS, TRUST_HOLDOUT_CORPUS)
            for game in json.loads(prior.read_text())["games"]
        }
        ids = [game["id"] for game in corpus["games"]]
        if len(set(ids)) != 80 or prior_ids.intersection(ids):
            raise ValueError("tactics holdout contains duplicate or previously exposed games")
    else:
        corpus = json.loads(path.read_bytes())
        revision = corpus.get("provenance", {}).get("protocol", {}).get("revision", "")
        if isinstance(revision, str) and revision.startswith(
            ("motif-holdout-", "tactics-holdout-")
        ):
            raise ValueError("holdout artifacts require their pinned current corpus path")
    if is_fresh and (
        corpus["provenance"]["game_count"] != 80
        or len(corpus["games"]) != 80
        or corpus["provenance"].get("preregistration_commit") != "c4490fa"
    ):
        raise ValueError("Fresh holdout must contain exactly the preregistered next80")
    if is_trust_holdout and (
        corpus["provenance"]["game_count"] != 80
        or len(corpus["games"]) != 80
        or corpus["provenance"].get("preregistration_commit") != TRUST_HOLDOUT_PREREGISTRATION
        or corpus["provenance"].get("selection")
        != "Next 80 qualifying games after original40 and fresh80; ordinal 121..200."
    ):
        raise ValueError("trust holdout must contain exactly preregistered ordinals 121..200")
    return await _score_corpus(
        corpus, is_motif_holdout=is_motif_holdout, is_trust_holdout=is_trust_holdout
    )


async def _score_corpus(
    corpus: dict[str, Any], *, is_motif_holdout: bool, is_trust_holdout: bool
) -> dict[str, Score]:
    registry = detector_registry()
    scores = {
        code: Score() for code in SEED_CODES if is_motif_holdout or code not in MOTIF_HOLDOUT_CODES
    }
    # The synthetic reference game is exercised separately, not part of real-game precision.
    for game in corpus["games"][: corpus["provenance"]["game_count"]]:
        adapter = RecordedAdapter(game)
        fast_pass = await FastPassOrchestrator(adapter, FastPassConfig(nodes=10_000)).run_fast_pass(
            game["moves"]
        )
        for candidate in fast_pass.candidates:
            before = chess.Board(adapter.fens[candidate.move_index])
            after = chess.Board(candidate.fen)
            focused = EngineAnalysis(
                config={}, raw_result=game["focused"][str(candidate.move_index)]
            )
            deep_before = game["deep_before"][str(candidate.move_index)]
            diagnosed = await diagnosed_codes(
                registry,
                scores,
                candidate,
                game["moves"],
                before,
                reply=focused,
                source=EngineAnalysis(
                    config={"nodes": 1_000_000, "multipv": 4}, raw_result=deep_before
                ),
            )
            labels = missed_check_corrected_reference_labels(
                before,
                after,
                deep_before,
                focused.raw_result,
                played_move=game["moves"][candidate.move_index],
                trust_holdout=is_trust_holdout,
            )
            if is_motif_holdout:
                labels |= motif_holdout_reference_labels(before, after, deep_before)
            for code, score in scores.items():
                if code in diagnosed:
                    if code in labels:
                        score.tp += 1
                    else:
                        score.fp += 1
                        if code == ALLOWED_MATE:
                            print(
                                json.dumps(
                                    {
                                        "allowed_mate_false_positive": game["id"],
                                        "move_index": candidate.move_index,
                                        "before_fen": before.fen(),
                                        "deep_before": deep_before[0],
                                        "deep_reply": focused.raw_result[0],
                                        "fast_reply": candidate.after_analysis.raw_result[0],
                                    },
                                    sort_keys=True,
                                )
                            )
                elif code in labels:
                    score.fn += 1
    return scores


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    scores = asyncio.run(measure())
    fresh_scores = asyncio.run(measure(FRESH_CORPUS))
    trust_holdout_scores = asyncio.run(measure(TRUST_HOLDOUT_CORPUS))
    tactics_holdout_scores = asyncio.run(measure(TACTICS_HOLDOUT_CORPUS))
    motif_holdout_scores = asyncio.run(measure(MOTIF_HOLDOUT_CORPUS))
    for name, measured in (
        ("original40 development post-fix", scores),
        ("fresh80 development for missed capture", fresh_scores),
        ("trust holdout (missed capture)", trust_holdout_scores),
        (
            "tactics holdout",
            {code: tactics_holdout_scores[code] for code in sorted(TACTICS_HOLDOUT_CODES)},
        ),
        (
            "motif holdout",
            {code: motif_holdout_scores[code] for code in sorted(MOTIF_HOLDOUT_CODES)},
        ),
    ):
        print(name)
        print(
            f"{'Mistake type':40} {'TP':>3} {'FP':>3} {'FN':>3} Support   Precision"
            f" {'95% Wilson CI':>15}   Trust gate"
        )
        for code, score in measured.items():
            precision = "unavailable" if score.precision is None else f"{score.precision:.3f}"
            bounds = wilson(score.tp, score.support)
            interval = "unavailable" if bounds is None else f"[{bounds[0]:.3f}, {bounds[1]:.3f}]"
            print(
                f"{code:40} {score.tp:3} {score.fp:3} {score.fn:3} {score.support:7} "
                f"{precision:>11} {interval:>15}   {score.gate_verdict}"
            )
    if args.check:
        from spot64.learning.diagnosis.trust import TRUSTED_CODES

        if not check_scores(scores, ORIGINAL_GATED_CODES):
            raise SystemExit("Original trusted-code precision/support regression")
        if ALLOWED_MATE in TRUSTED_CODES and not fresh_scores[ALLOWED_MATE].trusted:
            raise SystemExit("Fresh80 allowed-mate precision/support regression")
        if MISSED_CAPTURE in TRUSTED_CODES and not trust_holdout_scores[MISSED_CAPTURE].trusted:
            raise SystemExit("trust holdout missed-capture precision/support regression")
        if not check_scores(tactics_holdout_scores, TRUSTED_CODES & TACTICS_HOLDOUT_CODES):
            raise SystemExit("tactics holdout precision/support regression")
        if not check_scores(motif_holdout_scores, TRUSTED_CODES & MOTIF_HOLDOUT_CODES):
            raise SystemExit("motif holdout precision/support regression")
        if TRUSTED_CODES - ESTABLISHED_GATED_CODES - TACTICS_HOLDOUT_CODES - MOTIF_HOLDOUT_CODES:
            raise SystemExit("Trusted code has no declared corpus gate")
        print("PASS: declared trust gates and confirmed-mate material suppression")


if __name__ == "__main__":
    main()
