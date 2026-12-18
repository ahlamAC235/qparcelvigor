# SPDX-License-Identifier: GPL-2.0-or-later
"""Settings parsing and validation."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from parcelvigor.config import (
    EARTH_SEARCH_URL,
    Settings,
    cadastre_parcels_url,
    read_env_file,
    settings_from_sources,
    validate_commune_code,
)
from parcelvigor.errors import ConfigurationError


def test_defaults_apply_when_nothing_is_set() -> None:
    settings = Settings.from_env({})
    assert settings.db_dsn is None
    assert settings.db_schema == "parcelvigor"
    assert settings.stac_url == EARTH_SEARCH_URL
    assert settings.max_cloud == 40.0
    assert settings.batch_size == 500
    assert settings.http_retries == 3
    assert settings.logging_level == logging.INFO


def test_every_variable_is_read() -> None:
    settings = Settings.from_env(
        {
            "PV_DB_DSN": "postgresql://u@h/db",
            "PV_DB_SCHEMA": "vigor_2025",
            "PV_STAC_URL": "https://example.org/stac",
            "PV_STAC_COLLECTION": "s2",
            "PV_MAX_CLOUD": "12.5",
            "PV_BATCH_SIZE": "50",
            "PV_HTTP_RETRIES": "0",
            "PV_LOG_LEVEL": "debug",
        }
    )
    assert settings == Settings(
        db_dsn="postgresql://u@h/db",
        db_schema="vigor_2025",
        stac_url="https://example.org/stac",
        stac_collection="s2",
        max_cloud=12.5,
        batch_size=50,
        http_retries=0,
        log_level="DEBUG",
    )


def test_blank_values_fall_back_to_defaults() -> None:
    settings = Settings.from_env({"PV_DB_DSN": "  ", "PV_MAX_CLOUD": "", "PV_DB_SCHEMA": ""})
    assert settings.db_dsn is None
    assert settings.max_cloud == 40.0
    assert settings.db_schema == "parcelvigor"


@pytest.mark.parametrize(
    ("variable", "value", "message"),
    [
        ("PV_MAX_CLOUD", "101", "between 0 and 100"),
        ("PV_MAX_CLOUD", "-1", "between 0 and 100"),
        ("PV_MAX_CLOUD", "cloudy", "not a valid float"),
        ("PV_BATCH_SIZE", "0", "between 1 and 10000"),
        ("PV_BATCH_SIZE", "2.5", "not a valid int"),
        ("PV_HTTP_RETRIES", "11", "between 0 and 10"),
        ("PV_DB_SCHEMA", "Parcel-Vigor", "PostgreSQL identifier"),
        ("PV_DB_SCHEMA", "1schema", "PostgreSQL identifier"),
        ("PV_STAC_URL", "ftp://example.org", "http"),
        ("PV_LOG_LEVEL", "LOUD", "must be one of"),
    ],
)
def test_invalid_values_are_rejected_with_the_variable_name(
    variable: str, value: str, message: str
) -> None:
    with pytest.raises(ConfigurationError, match=message) as error:
        Settings.from_env({variable: value})
    assert variable in str(error.value)


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(AttributeError):
        settings.max_cloud = 10  # type: ignore[misc]


def test_replace_validates_the_new_values() -> None:
    assert Settings().replace(max_cloud=5.0).max_cloud == 5.0
    with pytest.raises(ConfigurationError):
        Settings().replace(max_cloud=500.0)


def test_require_dsn_points_to_the_example_file() -> None:
    with pytest.raises(ConfigurationError, match=r"\.env\.example"):
        Settings().require_dsn()
    assert Settings(db_dsn="dbname=x").require_dsn() == "dbname=x"


def test_env_file_parsing(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "\n"
        "PV_DB_DSN=postgresql://a:b@localhost:5434/db\n"
        "export PV_MAX_CLOUD=20\n"
        "PV_DB_SCHEMA='quoted'\n"
        'PV_STAC_COLLECTION="double quoted"\n'
        "EMPTY=\n",
        encoding="utf-8",
    )
    assert read_env_file(env_file) == {
        "PV_DB_DSN": "postgresql://a:b@localhost:5434/db",
        "PV_MAX_CLOUD": "20",
        "PV_DB_SCHEMA": "quoted",
        "PV_STAC_COLLECTION": "double quoted",
        "EMPTY": "",
    }


def test_env_file_errors_give_the_line(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GOOD=1\nNO_EQUALS_SIGN\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match=r":2: expected KEY=VALUE"):
        read_env_file(env_file)
    with pytest.raises(ConfigurationError, match="Cannot read"):
        read_env_file(tmp_path / "missing.env")


def test_process_environment_wins_over_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("PV_MAX_CLOUD=20\nPV_BATCH_SIZE=10\n", encoding="utf-8")
    monkeypatch.setenv("PV_MAX_CLOUD", "30")
    monkeypatch.delenv("PV_BATCH_SIZE", raising=False)
    settings = settings_from_sources(env_file)
    assert settings.max_cloud == 30.0
    assert settings.batch_size == 10


@pytest.mark.parametrize("code", ["77022", "2A004", "2B033", "97411"])
def test_valid_commune_codes(code: str) -> None:
    assert validate_commune_code(code) == code


@pytest.mark.parametrize("code", ["7702", "770222", "2C004", "ABCDE", ""])
def test_invalid_commune_codes(code: str) -> None:
    with pytest.raises(ConfigurationError, match="INSEE"):
        validate_commune_code(code)


def test_cadastre_url_uses_the_department_folder() -> None:
    assert cadastre_parcels_url("77022").endswith(
        "/communes/77/77022/cadastre-77022-parcelles.json.gz"
    )
    assert "/communes/974/97411/" in cadastre_parcels_url("97411")
    assert "/communes/2A/2A004/" in cadastre_parcels_url("2A004")
