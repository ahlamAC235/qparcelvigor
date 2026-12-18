# SPDX-License-Identifier: GPL-2.0-or-later
"""Packaging of the plugin ZIP."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import REPOSITORY_ROOT


def load_script() -> ModuleType:
    path = REPOSITORY_ROOT / "scripts" / "build_plugin.py"
    spec = importlib.util.spec_from_file_location("build_plugin", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_plugin = load_script()


def test_versions_agree() -> None:
    versions = build_plugin.project_versions()
    assert len(set(versions.values())) == 1, versions
    assert build_plugin.check_versions("v" + versions["pyproject.toml"])


def test_mismatches_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(build_plugin.BuildError, match="does not match"):
        build_plugin.check_versions("v99.0.0")
    monkeypatch.setattr(
        build_plugin,
        "project_versions",
        lambda: {"pyproject.toml": "0.1.0", "metadata.txt": "0.2.0"},
    )
    with pytest.raises(build_plugin.BuildError, match=r"metadata\.txt=0\.2\.0"):
        build_plugin.check_versions()


def test_archive_holds_the_plugin_and_the_vendored_package(tmp_path: Path) -> None:
    archive = build_plugin.build(tmp_path, translations=False)

    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
    assert archive.name.startswith("qparcelvigor-") and archive.suffix == ".zip"
    assert {name.split("/")[0] for name in names} == {"qparcelvigor"}
    for required in (
        "qparcelvigor/__init__.py",
        "qparcelvigor/metadata.txt",
        "qparcelvigor/LICENSE",
        "qparcelvigor/gui/dock_widget.ui",
        "qparcelvigor/resources/styles/ndvi_vigor.qml",
        "qparcelvigor/vendor/parcelvigor/pipeline.py",
        "qparcelvigor/vendor/parcelvigor/sql/001_schema.sql",
    ):
        assert required in names
    # plugins.qgis.org rejects archives carrying bytecode or hidden files.
    assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc")]
    assert not [n for n in names if any(part.startswith(".") for part in n.split("/"))]
    assert not [n for n in names if n.endswith(".ts")]


def test_missing_lrelease_is_explained(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(build_plugin, "find_lrelease", lambda: None)
    with pytest.raises(build_plugin.BuildError, match="lrelease not found"):
        build_plugin.compile_translations(tmp_path, tmp_path / "out")


def test_lrelease_is_found_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LRELEASE", "/opt/qt/bin/lrelease")
    assert build_plugin.find_lrelease() == "/opt/qt/bin/lrelease"


def test_command_line_reports_errors(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    status = build_plugin.main(["--output-dir", str(tmp_path), "--tag", "v0.0.0-wrong"])
    assert status == 1
    assert "does not match" in capsys.readouterr().err
