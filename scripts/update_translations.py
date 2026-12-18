# SPDX-License-Identifier: GPL-2.0-or-later
"""Collect the plugin's translatable strings into the Qt Linguist files.

Reads every ``tr(...)`` call of the plugin sources and the strings of the
``.ui`` forms, then rewrites ``plugin/qparcelvigor/i18n/qparcelvigor_<lang>.ts``.
Translations already present are kept; new strings are marked unfinished and
strings that disappeared from the code are dropped. The English file is
complete by construction (each translation is the source text).

Open the French file in Qt Linguist, or any text editor, to translate.

Usage:
    python scripts/update_translations.py           # rewrite the .ts files
    python scripts/update_translations.py --check   # exit 1 if they are stale
"""

from __future__ import annotations

import argparse
import ast
import sys
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIRECTORY = REPOSITORY_ROOT / "plugin" / "qparcelvigor"
I18N_DIRECTORY = PLUGIN_DIRECTORY / "i18n"
LANGUAGES = ("en", "fr")

# Context of the module-level tr() helper and of the Processing classes,
# which all go through it (see algorithms/base.py).
SHARED_CONTEXT = "QParcelVigor"
SHARED_CONTEXT_CLASSES = {"ParcelVigorAlgorithm", "ComputeNdviAlgorithm", "VigorDropAlgorithm"}

Messages = dict[str, list[str]]


def _add(messages: Messages, context: str, source: str) -> None:
    sources = messages.setdefault(context, [])
    if source not in sources:
        sources.append(source)


class _TrCollector(ast.NodeVisitor):
    """Find tr() calls with a literal argument and work out their context."""

    def __init__(self, messages: Messages) -> None:
        self.messages = messages
        self.classes: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.classes.append(node.name)
        self.generic_visit(node)
        self.classes.pop()

    def visit_Call(self, node: ast.Call) -> None:
        context = self._context(node)
        if context is not None and node.args:
            argument = node.args[-1]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                _add(self.messages, context, argument.value)
        self.generic_visit(node)

    def _context(self, node: ast.Call) -> str | None:
        function = node.func
        if isinstance(function, ast.Name) and function.id == "tr":
            return SHARED_CONTEXT
        if isinstance(function, ast.Attribute) and function.attr == "tr" and self.classes:
            current = self.classes[-1]
            return SHARED_CONTEXT if current in SHARED_CONTEXT_CLASSES else current
        if (
            isinstance(function, ast.Attribute)
            and function.attr == "translate"
            and len(node.args) == 2
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            return node.args[0].value
        return None


def _python_files() -> Iterator[Path]:
    for path in sorted(PLUGIN_DIRECTORY.rglob("*.py")):
        if "vendor" not in path.relative_to(PLUGIN_DIRECTORY).parts:
            yield path


def collect_messages() -> Messages:
    """Translatable strings of the plugin, grouped by context, in source order."""
    messages: Messages = {}
    for path in _python_files():
        _TrCollector(messages).visit(ast.parse(path.read_text(encoding="utf-8")))
    for path in sorted(PLUGIN_DIRECTORY.rglob("*.ui")):
        root = ElementTree.parse(path).getroot()
        context = root.findtext("class") or path.stem
        for element in root.iter("string"):
            if element.get("notr") != "true" and element.text:
                _add(messages, context, element.text)
    return messages


def read_translations(path: Path) -> dict[tuple[str, str], str]:
    """Finished translations of an existing .ts file, by (context, source)."""
    if not path.is_file():
        return {}
    translations = {}
    for context in ElementTree.parse(path).getroot().iter("context"):
        name = context.findtext("name") or ""
        for message in context.iter("message"):
            translation = message.find("translation")
            if translation is None or translation.get("type") in ("unfinished", "obsolete"):
                continue
            translations[(name, message.findtext("source") or "")] = translation.text or ""
    return translations


def render_ts(language: str, messages: Messages, translations: dict[tuple[str, str], str]) -> str:
    """Text of a .ts file."""
    root = ElementTree.Element("TS", version="2.1", language=language, sourcelanguage="en")
    for context_name in sorted(messages):
        context = ElementTree.SubElement(root, "context")
        ElementTree.SubElement(context, "name").text = context_name
        for source in messages[context_name]:
            message = ElementTree.SubElement(context, "message")
            ElementTree.SubElement(message, "source").text = source
            translation = ElementTree.SubElement(message, "translation")
            if language == "en":
                translation.text = source
            elif (context_name, source) in translations:
                translation.text = translations[(context_name, source)]
            else:
                translation.set("type", "unfinished")
    ElementTree.indent(root, space="    ")
    body = ElementTree.tostring(root, encoding="unicode")
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'
        f"<!-- SPDX-License-Identifier: GPL-2.0-or-later -->\n{body}\n"
    )


def ts_path(language: str) -> Path:
    """Location of the .ts file of a language."""
    return I18N_DIRECTORY / f"qparcelvigor_{language}.ts"


def main(argv: list[str] | None = None) -> int:
    """Rewrite the .ts files, or check that they are up to date."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report stale files")
    arguments = parser.parse_args(argv)

    messages = collect_messages()
    stale = []
    for language in LANGUAGES:
        path = ts_path(language)
        text = render_ts(language, messages, read_translations(path))
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if text == current:
            continue
        stale.append(path)
        if not arguments.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    for path in stale:
        action = "out of date" if arguments.check else "updated"
        print(f"{path.relative_to(REPOSITORY_ROOT)}: {action}")
    return 1 if arguments.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
