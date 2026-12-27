from __future__ import annotations

import ast
import hashlib
import inspect
import json
import shutil
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import pytest

from spot64.learning.evaluation import deep_reference
from spot64.learning.evaluation.deep_reference import (
    exchange_gain,
    recapture_corrected_reference_labels,
    reference_labels,
    replay_line,
)
from spot64.learning.evaluation.real_games import (
    ALLOWED_MATE,
    CORPUS,
    FRESH_CORPUS,
    ORIGINAL_GATED_CODES,
    Score,
    check_scores,
)


def test_trust_gate_does_not_silently_drop_regressed_codes() -> None:
    trusted = frozenset({"measured"})
    assert check_scores({"measured": Score(tp=8, fp=2)}, trusted)
    assert not check_scores({"measured": Score(tp=7, fp=3)}, trusted)
    assert not check_scores({"measured": Score(tp=8, fp=1)}, trusted)
    assert not check_scores({}, trusted)


@pytest.mark.parametrize("fresh_passes", [False, True])
def test_check_uses_fresh80_not_development_for_allowed_mate(
    monkeypatch: pytest.MonkeyPatch, fresh_passes: bool
) -> None:
    from spot64.learning.diagnosis import trust
    from spot64.learning.evaluation import real_games

    async def recorded_measure(path: Path = CORPUS) -> dict[str, Score]:
        if path == FRESH_CORPUS:
            return {ALLOWED_MATE: Score(tp=10 if fresh_passes else 9)}
        return {
            **{code: Score(tp=10) for code in real_games.SEED_CODES},
            ALLOWED_MATE: Score(tp=10 if not fresh_passes else 0),
        }

    monkeypatch.setattr(real_games, "measure", recorded_measure)
    monkeypatch.setattr(trust, "TRUSTED_CODES", ORIGINAL_GATED_CODES | {ALLOWED_MATE})
    monkeypatch.setattr("sys.argv", ["real_games", "--check"])
    if fresh_passes:
        real_games.main()
    else:
        with pytest.raises(SystemExit, match="Fresh80"):
            real_games.main()


def test_fresh80_is_separate_fixed_holdout() -> None:
    original = json.loads(CORPUS.read_text())
    fresh = json.loads(FRESH_CORPUS.read_text())
    assert fresh["provenance"]["game_count"] == len(fresh["games"]) == 80
    assert hashlib.sha256(CORPUS.read_bytes()).hexdigest() == (
        "c7dc5fd62964b3401bccba6087703154ae9872182b3c0c9f49af0e90f68b255d"
    )
    assert hashlib.sha256(CORPUS.with_name("real_games.pgn").read_bytes()).hexdigest() == (
        "746f4daa743872e697b8780b3ff8681f51f4b06b730c8498cc3d6b33dd88ef05"
    )
    assert original["provenance"]["game_count"] == 40
    assert fresh["provenance"]["preregistration_commit"] == "c4490fa"
    assert fresh["provenance"]["engine"] == original["provenance"]["engine"]
    assert fresh["provenance"]["source_sha256"] == original["provenance"]["source_sha256"]
    assert not {game["id"] for game in original["games"]} & {game["id"] for game in fresh["games"]}
    pgn = FRESH_CORPUS.with_name("fresh80_real_games.pgn")
    assert hashlib.sha256(pgn.read_bytes()).hexdigest() == fresh["provenance"]["pgn_sha256"]
    assert FRESH_CORPUS.stat().st_size <= 8_000_000
    for game in fresh["games"]:
        assert set(game["deep_before"]) == set(game["focused"])


def test_capture_recapture_is_not_hanging_or_a_direct_material_loss() -> None:
    before = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    after = before.copy()
    after.push_san("Kd2")
    labels = reference_labels(
        before, after, [{"pv": ["e4d5"], "score_cp": 0}], [{"pv": ["d5e4", "d2e3"]}]
    )
    assert "board_awareness.hanging_piece" not in labels
    # Pawn losses are a direct threat, but never called a hanging piece.
    assert "threat_processing.missed_direct_threat" in labels
    exchange = chess.Board("4k3/8/8/3r4/3R4/3Q4/8/4K3 b - - 0 1")
    final = replay_line(exchange, [{"pv": ["d5d4", "d3d4"]}])[-1]
    assert len(final.pieces(chess.ROOK, chess.WHITE)) == 0
    original = exchange.copy()
    original.turn = chess.WHITE
    labels = reference_labels(original, exchange, [], [{"pv": ["d5d4", "d3d4"]}])
    assert "board_awareness.hanging_piece" not in labels
    assert "threat_processing.missed_direct_threat" not in labels


@pytest.mark.parametrize("victim,expected_hanging", [("q", False), ("p", True)])
def test_recapture_reference_distinguishes_a_winning_trade_from_a_loss(
    victim: str, expected_hanging: bool
) -> None:
    before = chess.Board(f"8/8/8/8/8/1{victim}k5/8/KR6 w - - 0 1")
    after = before.copy(stack=False)
    after.push_uci("b1b3")
    reply = [{"pv": ["c3b3"]}]
    labels = recapture_corrected_reference_labels(before, after, [], reply, played_move="b1b3")
    assert ("board_awareness.hanging_piece" in labels) is expected_hanging
    assert "threat_processing.missed_direct_threat" in labels


@pytest.mark.parametrize(
    ("game_id", "ply", "expected_hanging"),
    [
        ("m6c8eqiw", 80, False),  # Bxf5 exf5
        ("7dn33ypj", 43, False),  # Qxc7+ Kxc7
        ("wkc0hzao", 52, False),  # Nxe3 Qxe3
        ("9eowgcah", 44, True),  # Rxc8 leaves the knight on d7.
    ],
)
def test_recapture_reference_replays_recorded_piece_losses(
    game_id: str, ply: int, expected_hanging: bool
) -> None:
    corpus = json.loads(CORPUS.read_text())
    game = next(game for game in corpus["games"] if game["id"] == f"https://lichess.org/{game_id}")
    before = chess.Board()
    for san in game["moves"][: ply - 1]:
        before.push_san(san)
    played = game["moves"][ply - 1]
    after = before.copy(stack=False)
    after.push_san(played)
    source, reply = (game[key][str(ply - 1)] for key in ("deep_before", "focused"))
    historical = reference_labels(before, after, source, reply)
    corrected = recapture_corrected_reference_labels(
        before, after, source, reply, played_move=played
    )
    code = "board_awareness.hanging_piece"
    assert code in historical
    assert (code in corrected) is expected_hanging
    assert corrected - {code} == historical - {code}


def test_reference_uses_material_and_lines_not_payload_flags() -> None:
    before = chess.Board("4r1k1/8/8/8/8/8/4Q3/K7 w - - 0 1")
    after = before.copy()
    after.push_san("Ka2")
    raw = [{"pv": ["e8e2", "a2b3", "g8f7"]}]
    labels = reference_labels(before, after, [], raw)
    assert "board_awareness.hanging_piece" in labels
    assert "threat_processing.missed_direct_threat" in labels
    raw[0].update(
        {
            "wins_material": False,
            "is_hanging_piece_blunder": False,
            "opponent_executed_threat": False,
        }
    )
    assert reference_labels(before, after, [], raw) == labels


def test_reference_check_and_knight_fork_require_engine_advantage_and_material() -> None:
    before = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
    after = before.copy()
    after.push_san("Nc3")
    pv = ["d5c7", "e8d8", "c7a8"]
    labels = reference_labels(before, after, [{"pv": pv, "score_cp": 500}], [])
    assert "tactics.fork.knight" in labels
    assert "threat_processing.missed_check" in labels
    labels = reference_labels(before, after, [{"pv": pv, "score_cp": 250}], [])
    assert "threat_processing.missed_check" not in labels


def test_reference_missed_capture_includes_the_recapture() -> None:
    before = chess.Board("k2q4/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    after = before.copy()
    after.push_san("Ke2")
    labels = reference_labels(before, after, [{"pv": ["e4d5", "d8d5"], "score_cp": 0}], [])
    assert "threat_processing.missed_capture" not in labels


def test_reference_delayed_material_loss_is_not_an_immediate_threat() -> None:
    before = chess.Board("4r1k1/8/8/8/8/8/4Q3/K7 w - - 0 1")
    after = before.copy()
    after.push_san("Ka2")
    labels = reference_labels(before, after, [], [{"pv": ["g8h7", "a2b3", "e8e2"]}])
    assert "calculation.stopped_too_early" in labels
    assert "threat_processing.missed_direct_threat" not in labels


def test_reference_king_safety_requires_mate_in_the_line() -> None:
    before = chess.Board()
    before.push_san("f3")
    before.push_san("e5")
    after = before.copy()
    after.push_san("g4")
    assert "positional.king_safety_neglect" in reference_labels(
        before, after, [{"pv": ["e2e4"], "score_cp": 0}], [{"pv": ["d8h4"], "score_mate": 1}]
    )


@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("source_mate", [None, 1, 3])
def test_allowed_mate_reference_uses_deep_side_to_move_scores(
    mirror: bool, source_mate: int | None
) -> None:
    before = chess.Board()
    before.push_san("f3")
    before.push_san("e5")
    after = before.copy()
    after.push_san("g4")
    source: list[dict[str, Any]] = [{"pv": ["e2e4"], "score_cp": 0}]
    reply: list[dict[str, Any]] = [{"pv": ["d8h4"], "score_mate": 1, "allowed_mate": False}]
    if source_mate is not None:
        source[0]["score_mate"] = source_mate
    if mirror:
        before = before.mirror()
        after = after.mirror()
        source[0]["pv"] = ["e7e5"]
        reply[0]["pv"] = ["d1h5"]
    assert "threat_processing.allowed_mate" in reference_labels(before, after, source, reply)


@pytest.mark.parametrize("source_mate", [0, -1, -3])
def test_allowed_mate_reference_excludes_preexisting_forced_mate(source_mate: int) -> None:
    before = chess.Board()
    before.push_san("f3")
    before.push_san("e5")
    after = before.copy()
    after.push_san("g4")
    assert "threat_processing.allowed_mate" not in reference_labels(
        before,
        after,
        [{"pv": ["e2e4"], "score_mate": source_mate}],
        [{"pv": ["d8h4"], "score_mate": 1}],
    )


@pytest.mark.parametrize("reply_mate", [None, 0, -1, 4])
def test_allowed_mate_reference_requires_short_positive_reply_mate(
    reply_mate: int | None,
) -> None:
    before = chess.Board()
    before.push_san("f3")
    before.push_san("e5")
    after = before.copy()
    after.push_san("g4")
    reply: list[dict[str, Any]] = [{"pv": ["d8h4"]}]
    if reply_mate is not None:
        reply[0]["score_mate"] = reply_mate
    assert "threat_processing.allowed_mate" not in reference_labels(
        before, after, [{"pv": ["e2e4"], "score_cp": 0}], reply
    )


def test_allowed_mate_reference_requires_source_recording_and_terminal_legal_pv() -> None:
    before = chess.Board()
    before.push_san("f3")
    before.push_san("e5")
    after = before.copy()
    after.push_san("g4")
    source = [{"pv": ["e2e4"], "score_cp": 0}]
    assert "threat_processing.allowed_mate" not in reference_labels(
        before, after, [], [{"pv": ["d8h4"], "score_mate": 1}]
    )
    assert "threat_processing.allowed_mate" not in reference_labels(
        before, after, source, [{"pv": ["b8c6"], "score_mate": 1}]
    )
    with pytest.raises(ValueError, match="Illegal recorded"):
        reference_labels(before, after, source, [{"pv": ["d8h5"], "score_mate": 1}])


def test_reference_development_is_based_on_engine_move_and_home_pieces() -> None:
    before = chess.Board()
    after = before.copy()
    after.push_san("a3")
    labels = reference_labels(before, after, [{"pv": ["g1f3"], "score_cp": 0}], [])
    assert "opening.delayed_development" in labels
    labels = reference_labels(before, after, [{"pv": ["e2e4"], "score_cp": 0}], [])
    assert "opening.delayed_development" not in labels


def test_reference_rejects_illegal_engine_lines() -> None:
    with pytest.raises(ValueError, match="Illegal recorded"):
        replay_line(chess.Board(), [{"pv": ["e2e5"]}])


def test_real_game_provenance_and_size() -> None:
    data = json.loads(CORPUS.read_text())
    provenance = data["provenance"]
    assert provenance["game_count"] >= 30
    assert provenance["license"] == "CC0"
    assert provenance["source_url"].startswith("https://database.lichess.org/")
    assert (
        provenance["source_sha256"]
        == "aa40b3671fa3cf1072eb182892cd90b0e1e003a4a5943492f64b77e7f3fd1635"
    )
    assert provenance["checksum_url"] == "https://database.lichess.org/standard/sha256sums.txt"
    assert "Stockfish" in provenance["engine"]
    assert provenance["deep_before_nodes"] == provenance["focused_nodes"] == 1_000_000
    assert provenance["deep_before_multipv"] == provenance["focused_multipv"] == 4
    assert data["games"][-1]["id"] == "reference_amateur_game"
    assert CORPUS.stat().st_size <= 2_000_000
    pgn = CORPUS.with_name("real_games.pgn")
    assert hashlib.sha256(pgn.read_bytes()).hexdigest() == provenance["pgn_sha256"]
    count = 0
    with pgn.open() as stream:
        while (game := chess.pgn.read_game(stream)) is not None:
            count += 1
            assert not game.errors
            assert all(600 <= int(game.headers[key]) <= 1600 for key in ("WhiteElo", "BlackElo"))
            assert len(list(game.mainline_moves())) >= 20
    assert count == provenance["game_count"]
    for recorded in data["games"]:
        assert set(recorded["deep_before"]) == set(recorded["focused"])
        board = chess.Board()
        for index, raw in enumerate(recorded["fast"]):
            replay_line(board, raw)
            if index < len(recorded["moves"]):
                for line in recorded["deep_before"].get(str(index), []):
                    replay_line(board, [line])
                board.push_san(recorded["moves"][index])
                focused = recorded["focused"].get(str(index))
                if focused is not None:
                    for line in focused:
                        replay_line(board, [line])


@pytest.mark.asyncio
async def test_report_runs_real_detectors_without_a_live_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import chess.engine

    from spot64.learning.diagnosis.trust import TRUSTED_CODES
    from spot64.learning.evaluation.real_games import MISSED_CAPTURE, TRUST_HOLDOUT_CORPUS, measure
    from spot64.learning.evidence.support import SAVED_DIAGNOSIS_CODES

    async def forbidden_engine(*args: object, **kwargs: object) -> None:
        raise AssertionError("The recorded report must not launch an engine")

    monkeypatch.setattr(chess.engine, "popen_uci", forbidden_engine)
    scores = await measure()
    assert set(scores) == SAVED_DIAGNOSIS_CODES
    assert sum(score.support for score in scores.values()) > 0
    assert check_scores(scores, ORIGINAL_GATED_CODES)
    fresh = await measure(FRESH_CORPUS)
    if ALLOWED_MATE in TRUSTED_CODES:
        assert fresh[ALLOWED_MATE].trusted
    trust_holdout = await measure(TRUST_HOLDOUT_CORPUS)
    assert set(fresh) == set(trust_holdout) == SAVED_DIAGNOSIS_CODES
    assert (MISSED_CAPTURE in TRUSTED_CODES) is trust_holdout[MISSED_CAPTURE].trusted
    assert len(TRUSTED_CODES) >= 3
    assert "board_awareness.hanging_piece" in TRUSTED_CODES


def test_reference_oracle_cannot_import_detector_predicates() -> None:
    tree = ast.parse(inspect.getsource(deep_reference))
    imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not any("evidence" in name or "diagnosis" in name for name in imports)
    assert tuple(inspect.signature(reference_labels).parameters) == (
        "before",
        "after",
        "deep_before",
        "deep_after",
    )


def test_reference_never_attributes_a_later_win_to_an_even_initial_trade() -> None:
    after = chess.Board("5r1k/8/8/8/8/8/2n5/R4RK1 b - - 0 1")
    before = after.copy()
    before.turn = chess.WHITE
    line = [{"pv": ["f8f1", "g1f1", "c2a1"]}]
    assert exchange_gain(replay_line(after, line)) == 0
    labels = reference_labels(before, after, [], line)
    assert "board_awareness.hanging_piece" not in labels
    assert "threat_processing.missed_direct_threat" not in labels


@pytest.mark.asyncio
async def test_report_does_not_count_compensated_recapture_as_a_missed_hanging_piece(
    tmp_path: Path,
) -> None:
    from spot64.learning.evaluation.real_games import measure

    corpus = json.loads(CORPUS.read_text())
    game = next(game for game in corpus["games"] if game["id"] == "https://lichess.org/m6c8eqiw")
    ply = 80  # Bxf5 trades a bishop for a rook; the reply takes back the bishop.
    code = "board_awareness.hanging_piece"
    scores = []
    for last_ply in (ply - 1, ply):
        path = tmp_path / f"through-ply-{last_ply}.json"
        path.write_text(
            json.dumps(
                {
                    "provenance": {"game_count": 1},
                    "games": [{**game, "moves": game["moves"][:last_ply]}],
                }
            )
        )
        scores.append((await measure(path))[code])
    assert scores[0] == scores[1]


@pytest.mark.asyncio
async def test_report_does_not_count_the_played_check_as_missed(tmp_path: Path) -> None:
    from spot64.learning.evaluation.real_games import measure

    corpus = json.loads(CORPUS.read_text())
    game = next(game for game in corpus["games"] if game["id"] == "https://lichess.org/ui2g2idg")
    code = "threat_processing.missed_check"
    scores = []
    for last_ply in (59, 60):
        path = tmp_path / f"through-ply-{last_ply}.json"
        path.write_text(
            json.dumps(
                {
                    "provenance": {"game_count": 1},
                    "games": [{**game, "moves": game["moves"][:last_ply]}],
                }
            )
        )
        scores.append((await measure(path))[code])
    assert scores[0] == scores[1]


@pytest.mark.asyncio
async def test_report_detects_changed_detector_with_fixed_deep_labels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from spot64.learning.diagnosis.detectors.threat_processing import MissedDirectThreatDetector
    from spot64.learning.evaluation.real_games import measure

    baseline = await measure()

    async def suppress(*args: object, **kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(MissedDirectThreatDetector, "detect", suppress)
    changed = await measure()
    code = "threat_processing.missed_direct_threat"
    assert baseline[code].tp > 0
    assert changed[code].tp == 0
    assert changed[code].fn == baseline[code].fn + baseline[code].tp


def test_recorder_rejects_an_unverified_compressed_source(tmp_path: Path) -> None:
    from scripts.record_diagnosis_reference import verified_pgn

    source = tmp_path / "wrong.pgn.zst"
    source.write_bytes(b"not the published archive")
    with pytest.raises(ValueError, match="published SHA256"):
        with verified_pgn(source):
            pytest.fail("An unverified archive must never reach decompression")


@pytest.mark.asyncio
@pytest.mark.parametrize("artifact", ["recording", "pgn"])
@pytest.mark.parametrize("supplied_path", ["logical", "alias", "relative"])
async def test_tactics_holdout_symlink_rejects_changed_bytes_before_scoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    artifact: str,
    supplied_path: str,
) -> None:
    from spot64.learning.evaluation import real_games

    source = real_games.TACTICS_HOLDOUT_CORPUS
    backup = tmp_path / "nonstandard-backup.json"
    shutil.copyfile(source, backup)
    logical = tmp_path / source.name
    logical.symlink_to(backup)
    pgn = logical.with_name("tactics_holdout_real_games.pgn")
    shutil.copyfile(source.with_name(pgn.name), pgn)
    changed = backup if artifact == "recording" else pgn
    changed.write_bytes(changed.read_bytes() + b" ")
    monkeypatch.setattr(real_games, "TACTICS_HOLDOUT_CORPUS", logical)
    monkeypatch.chdir(tmp_path)

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Changed historical artifacts reached scoring")

    monkeypatch.setattr(real_games.FastPassOrchestrator, "run_fast_pass", forbidden)
    supplied = logical
    if supplied_path == "alias":
        supplied = tmp_path / "alias.json"
        supplied.symlink_to(logical)
    elif supplied_path == "relative":
        supplied = Path(logical.name)
    message = (
        "tactics holdout recording checksum"
        if artifact == "recording"
        else "tactics holdout PGN checksum"
    )
    with pytest.raises(ValueError, match=message):
        await real_games.measure(supplied)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "corpus_name", ["TACTICS_HOLDOUT_CORPUS", "TRUST_HOLDOUT_CORPUS", "FRESH_CORPUS"]
)
async def test_historical_symlinks_aliases_and_relative_paths_preserve_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, corpus_name: str
) -> None:
    import chess.engine

    from spot64.learning.evaluation import real_games

    async def forbidden_engine(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Historical replay launched an engine")

    score_corpus = real_games._score_corpus
    cached: tuple[tuple[dict[str, Any], bool, bool], dict[str, Score]] | None = None

    async def score_once(
        corpus: dict[str, Any], *, is_motif_holdout: bool, is_trust_holdout: bool
    ) -> dict[str, Score]:
        nonlocal cached
        inputs = (corpus, is_motif_holdout, is_trust_holdout)
        # Each path still reads and validates the recording. Only identical
        # scorer inputs can reuse the result of replaying the detectors.
        if cached is not None and inputs == cached[0]:
            return cached[1]
        scores = await score_corpus(
            corpus, is_motif_holdout=is_motif_holdout, is_trust_holdout=is_trust_holdout
        )
        cached = (inputs, scores)
        return scores

    monkeypatch.setattr(chess.engine, "popen_uci", forbidden_engine)
    monkeypatch.setattr(real_games, "_score_corpus", score_once)
    source = getattr(real_games, corpus_name)
    expected = await real_games.measure(source)
    backup = tmp_path / "nonstandard-backup.json"
    shutil.copyfile(source, backup)
    logical = tmp_path / source.name
    logical.symlink_to(backup)
    if corpus_name == "TACTICS_HOLDOUT_CORPUS":
        pgn_name = "tactics_holdout_real_games.pgn"
        shutil.copyfile(source.with_name(pgn_name), logical.with_name(pgn_name))
    alias = tmp_path / "alias.json"
    alias.symlink_to(logical)
    monkeypatch.setattr(real_games, corpus_name, logical)
    monkeypatch.chdir(tmp_path)
    assert len(expected) == 11
    for supplied in (logical, alias, Path(logical.name), Path(backup.name)):
        assert await real_games.measure(supplied) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("supplied_path", ["logical", "alias", "relative"])
async def test_trust_holdout_symlink_preserves_provenance_guard_before_scoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, supplied_path: str
) -> None:
    from spot64.learning.evaluation import real_games

    source = real_games.TRUST_HOLDOUT_CORPUS
    corpus = json.loads(source.read_bytes())
    corpus["provenance"]["preregistration_commit"] = "changed"
    backup = tmp_path / "nonstandard-backup.json"
    backup.write_text(json.dumps(corpus))
    logical = tmp_path / source.name
    logical.symlink_to(backup)
    alias = tmp_path / "alias.json"
    alias.symlink_to(logical)
    monkeypatch.setattr(real_games, "TRUST_HOLDOUT_CORPUS", logical)
    monkeypatch.chdir(tmp_path)

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Changed trust holdout provenance reached scoring")

    monkeypatch.setattr(real_games.FastPassOrchestrator, "run_fast_pass", forbidden)
    supplied = {"logical": logical, "alias": alias, "relative": Path(logical.name)}[supplied_path]
    with pytest.raises(ValueError, match="trust holdout must contain"):
        await real_games.measure(supplied)


@pytest.mark.asyncio
async def test_trust_holdout_symlink_uses_omitted_capture_labels_not_the_historical_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from spot64.learning.evaluation import real_games

    games: list[dict[str, Any]] = [
        {
            "id": f"synthetic-{index}",
            "moves": [],
            "fast": [[{"score_cp": 0, "pv": []}]],
            "focused": {},
            "deep_before": {},
            "sources": {},
        }
        for index in range(80)
    ]
    # The recorded move actually captures the free pawn: it was not omitted.
    games[0].update(
        {
            "moves": ["e4", "d5", "exd5"],
            "fast": [
                [{"score_cp": 0, "pv": []}],
                [{"score_cp": 0, "pv": []}],
                [{"score_cp": 0, "pv": []}],
                [{"score_cp": 300, "pv": []}],
            ],
            "focused": {"2": [{"score_cp": 0}]},
            "deep_before": {"2": [{"score_cp": 100, "pv": ["e4d5"]}]},
        }
    )
    corpus = {
        "provenance": {
            "game_count": 80,
            "preregistration_commit": "a" * 40,
            "selection": (
                "Next 80 qualifying games after original40 and fresh80; ordinal 121..200."
            ),
        },
        "games": games,
    }
    backup = tmp_path / "nonstandard-backup.json"
    backup.write_text(json.dumps(corpus))
    logical = tmp_path / real_games.TRUST_HOLDOUT_CORPUS.name
    logical.symlink_to(backup)
    alias = tmp_path / "alias.json"
    alias.symlink_to(logical)
    monkeypatch.setattr(real_games, "TRUST_HOLDOUT_CORPUS", logical)
    monkeypatch.setattr(real_games, "TRUST_HOLDOUT_PREREGISTRATION", "a" * 40)
    monkeypatch.chdir(tmp_path)
    for supplied in (logical, alias, Path(logical.name), Path(backup.name)):
        scores = await real_games.measure(supplied)
        score = scores[real_games.MISSED_CAPTURE]
        assert score.tp + score.fn == 0
        assert len(scores) == 11
    # Identical synthetic bytes with no trust holdout identity retain the older oracle.
    ordinary = tmp_path / "ordinary.json"
    ordinary.write_bytes(backup.read_bytes())
    historical = await real_games.measure(ordinary)
    score = historical[real_games.MISSED_CAPTURE]
    assert score.tp + score.fn == 1
