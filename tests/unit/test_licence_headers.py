# SPDX-License-Identifier: GPL-2.0-or-later
"""Every source file declares its licence."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import REPOSITORY_ROOT

SOURCE_DIRECTORIES = ("src", "plugin", "sql", "scripts", "tests", "docker", ".github")
SOURCE_SUFFIXES = {".py", ".sql", ".ui", ".qml", ".ts", ".yml", ".yaml", ".bat", ".toml"}
IGNORED_PARTS = {"__pycache__", "vendor", "data"}
HEADER = "SPDX-License-Identifier: GPL-2.0-or-later"


def source_files() -> list[Path]:
    files = []
    for directory in SOURCE_DIRECTORIES:
        for path in (REPOSITORY_ROOT / directory).rglob("*"):
            relative = path.relative_to(REPOSITORY_ROOT)
            if (
                path.is_file()
                and path.suffix in SOURCE_SUFFIXES
                and not IGNORED_PARTS & set(relative.parts)
            ):
                files.append(path)
    return files


def test_source_files_are_found() -> None:
    names = {path.name for path in source_files()}
    assert {"pipeline.py", "001_schema.sql", "dock_widget.ui", "ci.yml"} <= names


def test_every_source_file_has_an_spdx_header() -> None:
    missing = [
        str(path.relative_to(REPOSITORY_ROOT))
        for path in source_files()
        if HEADER not in "".join(path.read_text(encoding="utf-8").splitlines(True)[:5])
    ]
    assert missing == []
