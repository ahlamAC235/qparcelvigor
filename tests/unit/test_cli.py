# SPDX-License-Identifier: GPL-2.0-or-later
"""Command-line parsing and exit codes, without a database."""

from __future__ import annotations

from pathlib import Path

import pytest

from parcelvigor.cli import EXIT_RUNTIME_ERROR, EXIT_USAGE_ERROR, build_parser, main


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PV_DB_DSN", "PV_DB_SCHEMA", "PV_LOG_LEVEL", "PV_MAX_CLOUD"):
        monkeypatch.delenv(name, raising=False)


def exit_code_of(argv: list[str]) -> int:
    try:
        return main(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["no-such-command"],
        ["load-parcels", "--commune", "77022"],
        ["load-parcels", "missing.geojson", "--commune", "77022"],
        ["flag-forest", "--table", "t", "--min-share", "0"],
        ["init-db", "--env-file", "missing.env"],
        ["compute", "--start", "2025-06-01"],
        ["compute", "--start", "2025-06-31", "--end", "2025-07-01"],
        ["compute", "--start", "2025-07-01", "--end", "2025-06-01"],
        ["compute", "--start", "2025-06-01", "--end", "2025-06-30", "--max-cloud", "120"],
        ["report"],
        ["report", "--year", "2025", "--threshold", "0"],
        ["report", "--year", "2025", "--limit", "0"],
        ["report", "--year", "2025", "--format", "xml"],
    ],
)
def test_usage_errors_exit_with_code_2(argv: list[str]) -> None:
    assert exit_code_of(argv) == EXIT_USAGE_ERROR


def test_invalid_commune_code_is_a_usage_error(test_data: Path) -> None:
    fixture = str(test_data / "parcels_77022_sample.geojson")
    assert exit_code_of(["load-parcels", fixture, "--commune", "7702"]) == EXIT_USAGE_ERROR


def test_missing_dsn_is_a_runtime_error(caplog: pytest.LogCaptureFixture) -> None:
    assert main(["init-db"]) == EXIT_RUNTIME_ERROR
    assert "PV_DB_DSN is not set" in caplog.text


def test_invalid_setting_is_a_runtime_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("PV_MAX_CLOUD", "lots")
    assert main(["refresh-units"]) == EXIT_RUNTIME_ERROR
    assert "PV_MAX_CLOUD" in caplog.text


def test_invalid_schema_option_is_a_runtime_error(caplog: pytest.LogCaptureFixture) -> None:
    assert main(["--schema", "Bad-Name", "refresh-units"]) == EXIT_RUNTIME_ERROR
    assert "PostgreSQL identifier" in caplog.text


def test_version_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    assert exit_code_of(["--version"]) == 0
    assert capsys.readouterr().out.startswith("parcelvigor 0.1.0")


def test_every_documented_command_exists() -> None:
    parser = build_parser()
    commands = parser._subparsers._group_actions[0].choices  # type: ignore[union-attr]
    assert set(commands) == {
        "init-db",
        "load-parcels",
        "refresh-units",
        "flag-forest",
        "compute",
        "report",
    }


def test_reversed_dates_are_explained(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code_of(["compute", "--start", "2025-07-01", "--end", "2025-06-01"])
    assert "--end must not be before --start" in capsys.readouterr().err


def test_compute_without_dsn_is_a_runtime_error(caplog: pytest.LogCaptureFixture) -> None:
    argv = ["compute", "--start", "2025-06-01", "--end", "2025-06-30", "--max-cloud", "10"]
    assert main(argv) == EXIT_RUNTIME_ERROR
    assert "PV_DB_DSN" in caplog.text
