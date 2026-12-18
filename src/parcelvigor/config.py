# SPDX-License-Identifier: GPL-2.0-or-later
"""Settings read from environment variables.

Every option has a ``PV_`` environment variable. Only the database connection
string has no default, because a working default would mean a password in the
repository. See ``.env.example`` at the repository root for a commented list.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from parcelvigor.errors import ConfigurationError

# External endpoints. They change from time to time, so they are kept here
# rather than spread through the code; docs/data_sources.md records when each
# was last checked.

# Element 84 Earth Search, public Sentinel-2 L2A COGs on AWS, no key needed.
# Last checked 2026-12-18.
EARTH_SEARCH_URL = "https://earth-search.aws.element84.com/v1"
SENTINEL2_L2A_COLLECTION = "sentinel-2-l2a"

# Etalab cadastre, one gzipped GeoJSON per commune, EPSG:4326. "latest" is a
# redirect to the most recent quarterly edition. Last checked 2026-12-18.
CADASTRE_PARCELS_URL_TEMPLATE = (
    "https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/"
    "{department}/{commune_code}/cadastre-{commune_code}-parcelles.json.gz"
)

DEFAULT_SCHEMA = "parcelvigor"

# Lower-case unquoted PostgreSQL identifier. Identifiers are always quoted
# with psycopg.sql anyway; this rule only avoids schemas that would need
# quoting by hand in psql or QGIS.
_SCHEMA_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_COMMUNE_PATTERN = re.compile(r"^([0-9]{2}|2[AB])[0-9]{3}$")


@dataclass(frozen=True)
class Settings:
    """Runtime settings shared by the CLI, the pipeline and the plugin.

    Attributes:
        db_dsn: libpq connection string or URI, or None when not configured.
        db_schema: Schema holding the QParcelVigor tables.
        stac_url: Root URL of the STAC API.
        stac_collection: STAC collection of Sentinel-2 L2A items.
        max_cloud: Scenes with a higher cloud cover, in percent, are skipped.
        batch_size: Rows sent per ``executemany`` round trip.
        http_retries: Retries after a failed STAC request.
        log_level: Name of the logging level.
    """

    db_dsn: str | None = None
    db_schema: str = DEFAULT_SCHEMA
    stac_url: str = EARTH_SEARCH_URL
    stac_collection: str = SENTINEL2_L2A_COLLECTION
    max_cloud: float = 40.0
    batch_size: int = 500
    http_retries: int = 3
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        """Validate every field so that a bad value fails early and clearly."""
        if not _SCHEMA_PATTERN.match(self.db_schema):
            raise ConfigurationError(
                f"PV_DB_SCHEMA={self.db_schema!r} is not a lower-case PostgreSQL identifier "
                "(letters, digits and underscores, not starting with a digit)."
            )
        if not self.stac_url.startswith(("https://", "http://")):
            raise ConfigurationError(f"PV_STAC_URL={self.stac_url!r} must be an http(s) URL.")
        if not 0 <= self.max_cloud <= 100:
            raise ConfigurationError(f"PV_MAX_CLOUD={self.max_cloud} must be between 0 and 100.")
        if not 1 <= self.batch_size <= 10_000:
            raise ConfigurationError(
                f"PV_BATCH_SIZE={self.batch_size} must be between 1 and 10000."
            )
        if not 0 <= self.http_retries <= 10:
            raise ConfigurationError(
                f"PV_HTTP_RETRIES={self.http_retries} must be between 0 and 10."
            )
        if self.log_level not in _LOG_LEVELS:
            raise ConfigurationError(
                f"PV_LOG_LEVEL={self.log_level!r} must be one of {', '.join(_LOG_LEVELS)}."
            )

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables.

        Args:
            environ: Variables to read. Defaults to ``os.environ``.

        Returns:
            The validated settings. Unset or empty variables keep their default.

        Raises:
            ConfigurationError: A variable is set to an invalid value.
        """
        env = os.environ if environ is None else environ

        def text(name: str, default: str) -> str:
            value = env.get(name, "").strip()
            return value or default

        return cls(
            db_dsn=env.get("PV_DB_DSN", "").strip() or None,
            db_schema=text("PV_DB_SCHEMA", DEFAULT_SCHEMA),
            stac_url=text("PV_STAC_URL", EARTH_SEARCH_URL),
            stac_collection=text("PV_STAC_COLLECTION", SENTINEL2_L2A_COLLECTION),
            max_cloud=_parse_number(env, "PV_MAX_CLOUD", 40.0, float),
            batch_size=_parse_number(env, "PV_BATCH_SIZE", 500, int),
            http_retries=_parse_number(env, "PV_HTTP_RETRIES", 3, int),
            log_level=text("PV_LOG_LEVEL", "INFO").upper(),
        )

    def replace(self, **changes: object) -> Settings:
        """Return a copy with some fields changed, validated again.

        Args:
            **changes: Field names and their new values.

        Returns:
            A new Settings instance.
        """
        return dataclasses.replace(self, **changes)  # type: ignore[arg-type]

    def require_dsn(self) -> str:
        """Return the database connection string, or explain how to set it.

        Raises:
            ConfigurationError: PV_DB_DSN is not set.
        """
        if not self.db_dsn:
            raise ConfigurationError(
                "PV_DB_DSN is not set. Copy .env.example to .env, adjust it, and pass "
                "--env-file .env or export the variable."
            )
        return self.db_dsn

    @property
    def logging_level(self) -> int:
        """Numeric logging level matching ``log_level``."""
        return int(logging.getLevelName(self.log_level))


_Number = TypeVar("_Number", int, float)


def _parse_number(
    env: Mapping[str, str], name: str, default: _Number, kind: type[_Number]
) -> _Number:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return kind(raw)
    except ValueError:
        raise ConfigurationError(f"{name}={raw!r} is not a valid {kind.__name__}.") from None


def read_env_file(path: Path) -> dict[str, str]:
    """Read ``KEY=VALUE`` lines from a dotenv-style file.

    Only the subset used by ``.env.example`` is supported: blank lines,
    ``#`` comments, optional ``export`` prefixes and values wrapped in single
    or double quotes. No variable expansion is done.

    Args:
        path: File to read.

    Returns:
        The variables found, in file order.

    Raises:
        ConfigurationError: The file is missing or a line is malformed.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ConfigurationError(f"Cannot read environment file {path}: {exc}") from exc

    variables: dict[str, str] = {}
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.removeprefix("export ").partition("=")
        if not separator or not key.strip():
            raise ConfigurationError(f"{path}:{number}: expected KEY=VALUE, got {line!r}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        variables[key.strip()] = value
    return variables


def settings_from_sources(env_file: Path | None = None) -> Settings:
    """Merge an optional environment file with the process environment.

    Variables already set in the process environment win over the file, as
    they do with docker compose.

    Args:
        env_file: Optional dotenv-style file.

    Returns:
        The validated settings.
    """
    merged: dict[str, str] = read_env_file(env_file) if env_file else {}
    merged.update(os.environ)
    return Settings.from_env(merged)


def validate_commune_code(commune_code: str) -> str:
    """Check an INSEE commune code and return it unchanged.

    Args:
        commune_code: Five-character code such as ``"77022"`` or ``"2A004"``.

    Returns:
        The code.

    Raises:
        ConfigurationError: The code does not have the INSEE layout.
    """
    if not _COMMUNE_PATTERN.match(commune_code):
        raise ConfigurationError(
            f"{commune_code!r} is not an INSEE commune code (five characters, e.g. 77022)."
        )
    return commune_code


def cadastre_parcels_url(commune_code: str) -> str:
    """URL of the Etalab parcel file for one commune.

    Args:
        commune_code: INSEE commune code.

    Returns:
        The download URL of the gzipped GeoJSON file.
    """
    validate_commune_code(commune_code)
    # Overseas departments use three characters (971 to 976).
    department = commune_code[:3] if commune_code.startswith("97") else commune_code[:2]
    return CADASTRE_PARCELS_URL_TEMPLATE.format(department=department, commune_code=commune_code)
