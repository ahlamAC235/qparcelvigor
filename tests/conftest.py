# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared test configuration.

A local ``.env`` file at the repository root is read for ``PV_TEST_DSN`` so
that ``pytest`` works right after ``docker compose up`` without exporting
anything. A variable already present in the environment always wins.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from parcelvigor.config import read_env_file

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = Path(__file__).resolve().parent / "data"


def _load_test_dsn() -> None:
    env_file = REPOSITORY_ROOT / ".env"
    if "PV_TEST_DSN" not in os.environ and env_file.is_file():
        value = read_env_file(env_file).get("PV_TEST_DSN")
        if value:
            os.environ["PV_TEST_DSN"] = value


_load_test_dsn()


@pytest.fixture
def test_data() -> Path:
    """Directory holding the small fixture files."""
    return TEST_DATA


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tag tests with the marker named after their directory."""
    for item in items:
        parts = Path(str(item.fspath)).parts
        if "integration" in parts:
            item.add_marker(pytest.mark.integration)
        elif "plugin" in parts:
            item.add_marker(pytest.mark.plugin)
