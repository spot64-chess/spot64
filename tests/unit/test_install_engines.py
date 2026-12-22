"""A packaged install's engines when none is configured."""

from __future__ import annotations

from pathlib import Path

import pytest

from spot64.providers.engine.config import (
    ENGINE_CONFIG_ENV,
    LADDER_ENGINE_CONFIG_ENV,
    STOCKFISH_PATH_ENV,
    EngineConfigurationError,
)
from spot64.providers.engine.install_defaults import (
    BUNDLED_ENGINES_DIR_ENV,
    apply_install_engines,
    engines_record,
)


def _bundled(tmp_path: Path) -> Path:
    directory = tmp_path / "engines"
    directory.mkdir()
    for name in ("caissa.toml", "arasan.toml"):
        (directory / name).write_text("[engine]\nname = 'x'\nbinary_path = 'x'\n", encoding="utf-8")
    return directory


def _url(database: Path) -> str:
    return f"sqlite:///{database.as_posix()}"


def test_a_fresh_install_analyses_with_stockfish_and_plays_bots_with_arasan(
    tmp_path: Path,
) -> None:
    bundled = _bundled(tmp_path)
    database = tmp_path / "data" / "spot64.db"
    environ = {BUNDLED_ENGINES_DIR_ENV: str(bundled)}
    assert apply_install_engines(_url(database), environ) == "stockfish-arasan"
    # No analysis profile: the packaged Stockfish on PATH or in SPOT64_STOCKFISH_PATH.
    assert ENGINE_CONFIG_ENV not in environ
    assert environ[LADDER_ENGINE_CONFIG_ENV] == str(bundled / "arasan.toml")
    record = engines_record(database).read_text(encoding="utf-8")
    assert 'engines = "stockfish-arasan"' in record
    # The database exists from now on; the recorded choice is what decides.
    database.write_bytes(b"x")
    later = {BUNDLED_ENGINES_DIR_ENV: str(bundled)}
    assert apply_install_engines(_url(database), later) == "stockfish-arasan"
    assert later == environ


def test_an_install_that_recorded_caissa_keeps_it(tmp_path: Path) -> None:
    bundled = _bundled(tmp_path)
    database = tmp_path / "spot64.db"
    database.write_bytes(b"x")
    # The record as versions before Stockfish became the default wrote it.
    written = '# The engines this Spot64 installation uses.\nengines = "bundled"\n'
    engines_record(database).write_text(written, encoding="utf-8")
    environ = {BUNDLED_ENGINES_DIR_ENV: str(bundled)}
    assert apply_install_engines(_url(database), environ) == "bundled"
    assert environ[ENGINE_CONFIG_ENV] == str(bundled / "caissa.toml")
    assert environ[LADDER_ENGINE_CONFIG_ENV] == str(bundled / "arasan.toml")
    assert engines_record(database).read_text(encoding="utf-8") == written


def test_an_install_with_a_database_keeps_stockfish(tmp_path: Path) -> None:
    bundled = _bundled(tmp_path)
    database = tmp_path / "spot64.db"
    database.write_bytes(b"x")
    environ = {BUNDLED_ENGINES_DIR_ENV: str(bundled)}
    assert apply_install_engines(_url(database), environ) == "stockfish"
    assert ENGINE_CONFIG_ENV not in environ
    assert LADDER_ENGINE_CONFIG_ENV not in environ
    assert 'engines = "stockfish"' in engines_record(database).read_text(encoding="utf-8")


@pytest.mark.parametrize("variable", [ENGINE_CONFIG_ENV, LADDER_ENGINE_CONFIG_ENV])
def test_an_explicit_engine_wins_and_nothing_is_recorded(tmp_path: Path, variable: str) -> None:
    database = tmp_path / "spot64.db"
    environ = {BUNDLED_ENGINES_DIR_ENV: str(_bundled(tmp_path)), variable: "/opt/engine.toml"}
    assert apply_install_engines(_url(database), environ) is None
    assert environ == {
        BUNDLED_ENGINES_DIR_ENV: str(tmp_path / "engines"),
        variable: "/opt/engine.toml",
    }
    assert not engines_record(database).exists()


def test_without_bundled_engines_nothing_is_decided(tmp_path: Path) -> None:
    database = tmp_path / "spot64.db"
    environ: dict[str, str] = {}
    assert apply_install_engines(_url(database), environ) is None
    assert environ == {}
    assert not engines_record(database).exists()


def test_invalid_settings_fail_fast(tmp_path: Path) -> None:
    bundled = _bundled(tmp_path)
    database = tmp_path / "spot64.db"
    with pytest.raises(EngineConfigurationError, match="absolute"):
        apply_install_engines(_url(database), {BUNDLED_ENGINES_DIR_ENV: "engines"})
    analysis_only = tmp_path / "analysis-only"
    analysis_only.mkdir()
    (analysis_only / "caissa.toml").write_text("", encoding="utf-8")
    with pytest.raises(EngineConfigurationError, match="arasan.toml"):
        apply_install_engines(_url(database), {BUNDLED_ENGINES_DIR_ENV: str(analysis_only)})
    with pytest.raises(EngineConfigurationError, match="database file"):
        apply_install_engines("sqlite://", {BUNDLED_ENGINES_DIR_ENV: str(bundled)})
    engines_record(database).write_text('engines = "lc0"\n', encoding="utf-8")
    with pytest.raises(EngineConfigurationError, match="stockfish-arasan, bundled, stockfish"):
        apply_install_engines(_url(database), {BUNDLED_ENGINES_DIR_ENV: str(bundled)})
    assert not database.exists()
    with pytest.raises(EngineConfigurationError, match="SQLite"):
        apply_install_engines("postgresql://h/db", {BUNDLED_ENGINES_DIR_ENV: str(bundled)})


def test_a_stockfish_path_is_configuration_except_where_the_shell_sets_it(
    tmp_path: Path,
) -> None:
    bundled = _bundled(tmp_path)
    image = tmp_path / "image.db"
    # An operator's Stockfish on a fresh image volume is kept, and nothing is recorded.
    given = {BUNDLED_ENGINES_DIR_ENV: str(bundled), STOCKFISH_PATH_ENV: "/opt/sf/stockfish"}
    environ = dict(given)
    assert apply_install_engines(_url(image), environ) is None
    assert environ == given
    assert not engines_record(image).exists()
    # The desktop shell always passes its bundled Stockfish; a fresh desktop install
    # still records its engines and selects Arasan for bot moves.
    desktop = tmp_path / "desktop.db"
    environ = dict(given)
    assert apply_install_engines(_url(desktop), environ, honour_stockfish_path=False) == (
        "stockfish-arasan"
    )
    assert environ == given | {LADDER_ENGINE_CONFIG_ENV: str(bundled / "arasan.toml")}
