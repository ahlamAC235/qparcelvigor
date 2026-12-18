# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the plugin ZIP that is uploaded to plugins.qgis.org.

The archive holds a single ``qparcelvigor/`` folder with:

* the plugin sources, without caches or translation sources;
* ``vendor/parcelvigor``, a copy of the pipeline package and its SQL scripts,
  so the plugin works without ``pip install parcelvigor``;
* the compiled translations (``i18n/*.qm``);
* the licence.

The version numbers of ``pyproject.toml``, ``metadata.txt`` and
``parcelvigor.__version__`` must agree, otherwise the build stops.

Translations are compiled with ``lrelease`` (Qt Linguist tools). The script
looks for ``$LRELEASE``, then ``lrelease``, ``lrelease-qt6``, ``lrelease-qt5``
and ``pyside6-lrelease`` on the PATH, then ``/usr/lib/qt6/bin/lrelease``.

Usage:
    python scripts/build_plugin.py [--output-dir dist] [--skip-translations]
"""

from __future__ import annotations

import argparse
import configparser
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_NAME = "qparcelvigor"
PLUGIN_SOURCE = REPOSITORY_ROOT / "plugin" / PLUGIN_NAME
PACKAGE_SOURCE = REPOSITORY_ROOT / "src" / "parcelvigor"
SQL_SOURCE = REPOSITORY_ROOT / "sql"

IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".*", "*.ts", "vendor")
LRELEASE_CANDIDATES = ("lrelease", "lrelease-qt6", "lrelease-qt5", "pyside6-lrelease")
LRELEASE_FALLBACKS = (Path("/usr/lib/qt6/bin/lrelease"), Path("/usr/lib/qt5/bin/lrelease"))


class BuildError(Exception):
    """The plugin cannot be built as asked."""


def _match(pattern: str, text: str, where: str) -> str:
    found = re.search(pattern, text, re.MULTILINE)
    if found is None:
        raise BuildError(f"No version found in {where}.")
    return found.group(1)


def project_versions() -> dict[str, str]:
    """Version declared in each place that carries one."""
    metadata = configparser.ConfigParser()
    metadata.read(PLUGIN_SOURCE / "metadata.txt", encoding="utf-8")
    pyproject = (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    package = (PACKAGE_SOURCE / "__init__.py").read_text(encoding="utf-8")
    return {
        "pyproject.toml": _match(r'^version = "([^"]+)"', pyproject, "pyproject.toml"),
        "metadata.txt": metadata["general"]["version"],
        "parcelvigor.__version__": _match(r'^__version__ = "([^"]+)"', package, "__init__.py"),
    }


def check_versions(expected_tag: str | None = None) -> str:
    """Return the common version, or fail if the declarations disagree.

    Args:
        expected_tag: Git tag being released (``v0.1.0``), checked too if given.

    Returns:
        The version.

    Raises:
        BuildError: The versions differ.
    """
    versions = project_versions()
    if len(set(versions.values())) != 1:
        details = ", ".join(f"{place}={value}" for place, value in versions.items())
        raise BuildError(f"Version mismatch: {details}")
    version = next(iter(versions.values()))
    if expected_tag is not None and expected_tag != f"v{version}":
        raise BuildError(f"Tag {expected_tag} does not match version {version}.")
    return version


def find_lrelease() -> str | None:
    """Path of an lrelease executable, if one is available."""
    configured = os.environ.get("LRELEASE")
    if configured:
        return configured
    for name in LRELEASE_CANDIDATES:
        found = shutil.which(name)
        if found:
            return found
    for path in LRELEASE_FALLBACKS:
        if path.is_file():
            return str(path)
    return None


def compile_translations(source: Path, target: Path) -> list[Path]:
    """Compile each .ts file of the source folder into a .qm file of the target.

    Raises:
        BuildError: lrelease is missing or fails.
    """
    lrelease = find_lrelease()
    if lrelease is None:
        raise BuildError(
            "lrelease not found. Install the Qt Linguist tools (qt6-l10n-tools on "
            "Debian/Ubuntu, or pip install pyside6-essentials), set LRELEASE, or "
            "pass --skip-translations."
        )
    target.mkdir(parents=True, exist_ok=True)
    compiled = []
    for ts_file in sorted(source.glob("*.ts")):
        qm_file = target / ts_file.with_suffix(".qm").name
        result = subprocess.run(
            [lrelease, "-silent", str(ts_file), "-qm", str(qm_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0 or not qm_file.is_file():
            raise BuildError(f"lrelease failed on {ts_file.name}: {result.stderr.strip()}")
        compiled.append(qm_file)
    return compiled


def stage(destination: Path, *, translations: bool) -> Path:
    """Lay out the plugin folder as it will appear in the ZIP.

    Args:
        destination: Empty working directory.
        translations: Whether to compile the .ts files.

    Returns:
        The staged ``qparcelvigor`` folder.
    """
    plugin = destination / PLUGIN_NAME
    shutil.copytree(PLUGIN_SOURCE, plugin, ignore=IGNORED)
    vendored = plugin / "vendor" / "parcelvigor"
    shutil.copytree(PACKAGE_SOURCE, vendored, ignore=IGNORED)
    shutil.copytree(SQL_SOURCE, vendored / "sql", ignore=IGNORED)
    shutil.copy2(REPOSITORY_ROOT / "LICENSE", plugin / "LICENSE")
    if translations:
        compile_translations(PLUGIN_SOURCE / "i18n", plugin / "i18n")
    return plugin


def write_zip(plugin: Path, archive: Path) -> list[str]:
    """Zip the staged folder, with stable ordering, and list its entries."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    names = []
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(plugin.rglob("*")):
            if path.is_file():
                name = path.relative_to(plugin.parent).as_posix()
                bundle.write(path, name)
                names.append(name)
    return names


def build(output_dir: Path, *, translations: bool = True, tag: str | None = None) -> Path:
    """Build the ZIP and return its path."""
    version = check_versions(tag)
    archive = output_dir / f"{PLUGIN_NAME}-{version}.zip"
    with tempfile.TemporaryDirectory() as working:
        plugin = stage(Path(working), translations=translations)
        names = write_zip(plugin, archive)
    print(f"{archive} ({len(names)} files, {archive.stat().st_size / 1024:.0f} KiB)")
    return archive


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Build the QParcelVigor plugin ZIP.")
    parser.add_argument("--output-dir", type=Path, default=REPOSITORY_ROOT / "dist")
    parser.add_argument(
        "--skip-translations", action="store_true", help="do not compile the .ts files"
    )
    parser.add_argument("--tag", help="release tag to check against the version, e.g. v0.1.0")
    arguments = parser.parse_args(argv)
    try:
        build(
            arguments.output_dir,
            translations=not arguments.skip_translations,
            tag=arguments.tag,
        )
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
