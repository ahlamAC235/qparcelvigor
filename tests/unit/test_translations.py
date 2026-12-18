# SPDX-License-Identifier: GPL-2.0-or-later
"""The Qt Linguist files follow the plugin sources."""

from __future__ import annotations

import importlib.util
import re
import xml.etree.ElementTree as ElementTree
from types import ModuleType

import pytest

from tests.conftest import REPOSITORY_ROOT

PLACEHOLDER = re.compile(r"\{\w+\}")
FORM_CONTEXT = "ParcelVigorDockWidgetBase"


def load_script() -> ModuleType:
    path = REPOSITORY_ROOT / "scripts" / "update_translations.py"
    spec = importlib.util.spec_from_file_location("update_translations", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


update_translations = load_script()


def messages(language: str) -> list[tuple[str, str, ElementTree.Element]]:
    root = ElementTree.parse(update_translations.ts_path(language)).getroot()
    rows = []
    for context in root.iter("context"):
        name = context.findtext("name") or ""
        for message in context.iter("message"):
            translation = message.find("translation")
            assert translation is not None
            rows.append((name, message.findtext("source") or "", translation))
    return rows


def test_ts_files_are_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    status = update_translations.main(["--check"])
    assert status == 0, (
        "Run python scripts/update_translations.py and translate the new strings.\n"
        + capsys.readouterr().out
    )


def test_every_context_is_collected() -> None:
    contexts = set(update_translations.collect_messages())
    assert contexts == {
        "QParcelVigor",
        "ParcelVigorDockWidget",
        FORM_CONTEXT,
        "TimeSeriesChart",
    }


def test_algorithm_strings_use_the_shared_context() -> None:
    collected = update_translations.collect_messages()
    assert "Detect vigor drops" in collected["QParcelVigor"]
    assert "Vegetation vigor" in collected["QParcelVigor"]
    assert "{day}: NDVI {value}" in collected["TimeSeriesChart"]


@pytest.mark.parametrize("language", update_translations.LANGUAGES)
def test_every_string_is_translated(language: str) -> None:
    unfinished = [
        source for _, source, translation in messages(language) if translation.get("type")
    ]
    assert unfinished == []


@pytest.mark.parametrize("language", update_translations.LANGUAGES)
def test_placeholders_are_kept(language: str) -> None:
    for _, source, translation in messages(language):
        assert sorted(PLACEHOLDER.findall(translation.text or "")) == sorted(
            PLACEHOLDER.findall(source)
        ), source


@pytest.mark.parametrize("language", update_translations.LANGUAGES)
def test_form_mnemonics_are_unique(language: str) -> None:
    keys = [
        match.group(1).lower()
        for context, _, translation in messages(language)
        if context == FORM_CONTEXT
        for match in [re.search(r"&(\w)", translation.text or "")]
        if match
    ]
    assert len(keys) == 7
    assert len(set(keys)) == len(keys), keys
