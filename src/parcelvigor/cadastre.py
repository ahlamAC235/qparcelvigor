# SPDX-License-Identifier: GPL-2.0-or-later
"""Loading cadastral parcels and maintaining the units derived from them.

The expected input is the Etalab cadastre GeoJSON published per commune on
data.gouv.fr (``cadastre-<commune>-parcelles.json.gz``), plain or gzipped.
Other GeoJSON files work too if their features carry an ``id`` property
following the 14-character cadastral identifier layout.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from parcelvigor.config import validate_commune_code
from parcelvigor.db import chunked, table
from parcelvigor.errors import DatabaseError, ParcelLoadError

logger = logging.getLogger(__name__)

# Cadastral identifier (IDU): commune (5) + prefix (3) + section (2) + number (4).
# The prefix is not zero for communes that absorbed others; prefix and
# section together identify a section within the commune.
_IDU_PATTERN = re.compile(
    r"^(?P<commune>(?:[0-9]{2}|2[AB])[0-9]{3})(?P<section>[0-9]{3}[0-9A-Z]{2})[0-9]{4}$"
)
_POLYGONAL_TYPES = frozenset({"Polygon", "MultiPolygon"})
# GeoJSON (RFC 7946) is WGS84 by definition. Older files may still carry a
# "crs" member, which is honoured when it names an EPSG code.
_GEOJSON_DEFAULT_SRID = 4326
_CRS_EPSG_PATTERN = re.compile(r"EPSG:{1,2}(?:[0-9.]*:)?(\d+)$")
# Only the first rejection messages are kept, so a badly broken file does not
# flood the log or the report.
_MAX_REPORTED_REJECTIONS = 20
# Errors caused by the content of a row: a geometry the trigger refuses
# (RaiseException), GeoJSON that PostGIS cannot parse (InternalError), a
# failed CHECK constraint (IntegrityError), an out-of-range value (DataError).
# Anything else, such as a missing table or a lost connection, stops the load.
# RaiseException is listed on its own because psycopg files it under
# ProgrammingError, next to errors that are not about the data at all.
_ROW_LEVEL_ERRORS = (
    psycopg.errors.RaiseException,
    psycopg.DataError,
    psycopg.IntegrityError,
    psycopg.InternalError,
)


@dataclass(frozen=True)
class ParcelRecord:
    """A parcel ready to be written to the database.

    Attributes:
        source_id: Cadastral identifier (IDU).
        commune_code: INSEE commune code.
        section_code: Prefix and section, e.g. ``"0000A"``.
        geometry_json: GeoJSON geometry, serialised.
    """

    source_id: str
    commune_code: str
    section_code: str
    geometry_json: str


@dataclass
class LoadReport:
    """Outcome of :func:`load_parcels`.

    Attributes:
        inserted: Parcels that did not exist before.
        updated: Existing parcels (same ``source_id``) that were overwritten.
        rejected: Features skipped because they were unusable.
        rejections: Explanation for the first rejected features.
    """

    inserted: int = 0
    updated: int = 0
    rejected: int = 0
    rejections: list[str] = field(default_factory=list)

    def reject(self, message: str) -> None:
        """Count one rejected feature and keep its explanation if room is left.

        Args:
            message: Why the feature was rejected.
        """
        self.rejected += 1
        if len(self.rejections) < _MAX_REPORTED_REJECTIONS:
            self.rejections.append(message)
        logger.debug("Rejected parcel: %s", message)


class FeatureRejectedError(ValueError):
    """A single GeoJSON feature cannot be turned into a parcel."""


def read_feature_collection(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Read a GeoJSON FeatureCollection, gzipped or not.

    Args:
        path: ``.geojson``, ``.json`` or ``.json.gz`` file.

    Returns:
        The features and the SRID of their coordinates.

    Raises:
        ParcelLoadError: The file cannot be read or is not a FeatureCollection.
    """
    try:
        with path.open("rb") as raw:
            magic = raw.read(2)
        opener = gzip.open if magic == b"\x1f\x8b" else Path.open
        with opener(path, "rt", encoding="utf-8") as stream:  # type: ignore[operator]
            document = json.load(stream)
    except (OSError, ValueError) as exc:
        raise ParcelLoadError(f"Cannot read {path}: {exc}") from exc

    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise ParcelLoadError(f"{path} is not a GeoJSON FeatureCollection.")
    features = document.get("features")
    if not isinstance(features, list):
        raise ParcelLoadError(f"{path} has no 'features' array.")
    return features, geojson_srid(document)


def geojson_srid(document: dict[str, Any]) -> int:
    """SRID declared by a GeoJSON document, 4326 when none is declared.

    Args:
        document: Parsed GeoJSON object.

    Returns:
        The EPSG code of the coordinates.

    Raises:
        ParcelLoadError: A ``crs`` member is present but not an EPSG code.
    """
    crs = document.get("crs")
    if crs is None:
        return _GEOJSON_DEFAULT_SRID
    name = str(crs.get("properties", {}).get("name", "")) if isinstance(crs, dict) else ""
    # OGC CRS84 is WGS84 with longitude first, which is what PostGIS expects
    # from EPSG:4326 GeoJSON anyway.
    if name.upper().endswith("CRS84"):
        return _GEOJSON_DEFAULT_SRID
    match = _CRS_EPSG_PATTERN.search(name)
    if not match:
        raise ParcelLoadError(f"Unsupported GeoJSON crs {crs!r}; expected an EPSG code.")
    return int(match.group(1))


def feature_to_record(feature: Any, commune_code: str) -> ParcelRecord:
    """Validate one GeoJSON feature and turn it into a parcel record.

    Args:
        feature: Parsed GeoJSON feature.
        commune_code: Only parcels of this commune are accepted.

    Returns:
        The parcel record.

    Raises:
        FeatureRejectedError: The feature is not a usable parcel of the commune.
    """
    if not isinstance(feature, dict):
        raise FeatureRejectedError("feature is not a JSON object")
    properties = feature.get("properties") or {}
    source_id = str(properties.get("id") or feature.get("id") or "").strip()
    match = _IDU_PATTERN.match(source_id)
    if not match:
        raise FeatureRejectedError(f"{source_id or '<no id>'}: not a cadastral identifier")

    feature_commune = str(properties.get("commune") or match["commune"])
    if feature_commune != commune_code:
        raise FeatureRejectedError(f"{source_id}: belongs to commune {feature_commune}")

    geometry = feature.get("geometry")
    geometry_type = geometry.get("type") if isinstance(geometry, dict) else None
    if geometry_type not in _POLYGONAL_TYPES:
        raise FeatureRejectedError(f"{source_id}: geometry is {geometry_type or 'missing'}")

    return ParcelRecord(
        source_id=source_id,
        commune_code=feature_commune,
        section_code=match["section"],
        geometry_json=json.dumps(geometry, separators=(",", ":")),
    )


def _upsert_statement(schema: str) -> sql.Composed:
    # xmax is 0 for a freshly inserted row and non-zero for a row updated by
    # ON CONFLICT, which tells inserts and updates apart in one round trip.
    return sql.SQL(
        """
        INSERT INTO {parcels} (source_id, commune_code, section_code, geom)
        VALUES (%s, %s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), %s))
        ON CONFLICT (source_id) DO UPDATE
        SET commune_code = EXCLUDED.commune_code,
            section_code = EXCLUDED.section_code,
            geom = EXCLUDED.geom
        RETURNING (xmax = 0) AS inserted
        """
    ).format(parcels=table(schema, "parcels"))


def load_parcels(
    conn: psycopg.Connection[Any],
    geojson_path: Path,
    commune_code: str,
    *,
    schema: str = "parcelvigor",
    batch_size: int = 500,
) -> LoadReport:
    """Insert or update the parcels of one commune from a GeoJSON file.

    The whole load runs in one transaction: either every acceptable parcel is
    written or none is. Within it, each batch runs in a savepoint. When the
    database refuses a batch (typically a geometry the trigger cannot repair),
    the batch is replayed row by row so that only the faulty parcels are
    rejected.

    Args:
        conn: Open connection.
        geojson_path: Etalab parcel file, ``.json`` or ``.json.gz``.
        commune_code: INSEE code of the commune to load. Features of other
            communes are rejected.
        schema: Target schema.
        batch_size: Parcels per round trip.

    Returns:
        Counts of inserted, updated and rejected parcels.

    Raises:
        ConfigurationError: ``commune_code`` is not an INSEE code.
        ParcelLoadError: The file cannot be read.
        DatabaseError: The database refused the load for a reason other than
            the content of a parcel, for example a missing schema.
    """
    validate_commune_code(commune_code)
    features, srid = read_feature_collection(geojson_path)
    report = LoadReport()
    records: list[ParcelRecord] = []
    for feature in features:
        try:
            records.append(feature_to_record(feature, commune_code))
        except FeatureRejectedError as exc:
            report.reject(str(exc))

    statement = _upsert_statement(schema)
    try:
        with conn.transaction():
            for batch in chunked(records, batch_size):
                _write_batch(conn, statement, batch, srid, report)
    except psycopg.Error as exc:
        raise DatabaseError(
            f"Loading parcels into schema {schema!r} failed: {exc}. Has init-db been run?"
        ) from exc

    logger.info(
        "Parcels of %s: %d inserted, %d updated, %d rejected",
        commune_code,
        report.inserted,
        report.updated,
        report.rejected,
    )
    return report


def _write_batch(
    conn: psycopg.Connection[Any],
    statement: sql.Composed,
    batch: list[ParcelRecord],
    srid: int,
    report: LoadReport,
) -> None:
    rows = [(r.source_id, r.commune_code, r.section_code, r.geometry_json, srid) for r in batch]
    try:
        with conn.transaction(), conn.cursor() as cursor:
            cursor.executemany(statement, rows, returning=True)
            outcomes = _collect_outcomes(cursor)
    except _ROW_LEVEL_ERRORS:
        logger.debug("Batch refused, replaying %d parcels one by one", len(rows))
        outcomes = [_write_one(conn, statement, row, report) for row in rows]
    for inserted in outcomes:
        if inserted is True:
            report.inserted += 1
        elif inserted is False:
            report.updated += 1


def _collect_outcomes(cursor: psycopg.Cursor[Any]) -> list[bool | None]:
    outcomes: list[bool | None] = []
    while True:
        row = cursor.fetchone()
        outcomes.append(bool(row[0]) if row else None)
        if not cursor.nextset():
            return outcomes


def _write_one(
    conn: psycopg.Connection[Any],
    statement: sql.Composed,
    row: tuple[Any, ...],
    report: LoadReport,
) -> bool | None:
    try:
        with conn.transaction():
            result = conn.execute(statement, row).fetchone()
    except _ROW_LEVEL_ERRORS as exc:
        detail = exc.diag.message_primary or str(exc)
        # Trigger messages already name the parcel; others do not.
        report.reject(detail if row[0] in detail else f"{row[0]}: {detail}")
        return None
    return bool(result[0]) if result else None


def refresh_management_units(conn: psycopg.Connection[Any], schema: str) -> int:
    """Rebuild the geometry of every stale management unit.

    Args:
        conn: Open connection. The change is committed.
        schema: Schema holding the tables.

    Returns:
        The number of units rebuilt.
    """
    with conn.transaction():
        row = conn.execute(
            sql.SQL("SELECT {}()").format(table(schema, "refresh_management_units"))
        ).fetchone()
    refreshed = int(row[0]) if row else 0
    logger.info("Rebuilt %d management units", refreshed)
    return refreshed


def flag_forest_parcels(
    conn: psycopg.Connection[Any],
    schema: str,
    forest_table: str,
    *,
    geom_column: str = "geom",
    min_share: float = 0.5,
) -> int:
    """Mark the parcels mostly covered by a forest layer.

    Args:
        conn: Open connection. The change is committed.
        schema: Schema holding the parcels.
        forest_table: Table of forest polygons, optionally schema-qualified
            (``bdforet.formation_vegetale``). It is resolved by PostgreSQL
            through a ``regclass`` cast, never pasted into the SQL text.
        geom_column: Geometry column of the forest table.
        min_share: Minimum covered share of the parcel area, in (0, 1].

    Returns:
        The number of forest parcels after the update.
    """
    with conn.transaction():
        row = conn.execute(
            sql.SQL("SELECT {}(%s::regclass, %s::name, %s)").format(
                table(schema, "flag_forest_parcels")
            ),
            (forest_table, geom_column, min_share),
        ).fetchone()
    count = int(row[0]) if row else 0
    logger.info("%d parcels flagged as forest", count)
    return count
