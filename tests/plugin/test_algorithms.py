# SPDX-License-Identifier: GPL-2.0-or-later
"""Running both algorithms end to end against the test database."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest

from parcelvigor import pipeline
from parcelvigor.cadastre import load_parcels
from tests.integration.helpers import insert_reporting_dataset
from tests.integration.test_pipeline import recorded_scenes
from tests.synthetic import with_local_assets, write_scene


def recording_feedback() -> Any:
    """Feedback keeping the error messages, so a failure says why."""
    from qgis.core import QgsProcessingFeedback

    class RecordingFeedback(QgsProcessingFeedback):
        def __init__(self) -> None:
            super().__init__()
            self.errors: list[str] = []

        def reportError(self, error: str, fatalError: bool = False) -> None:  # noqa: N802, N803
            self.errors.append(error)
            super().reportError(error, fatalError)

    return RecordingFeedback()


def run_algorithm(
    algorithm_id: str, parameters: dict[str, Any], *, expect_success: bool = True
) -> tuple[dict[str, Any], Any, list[str]]:
    from qgis.core import QgsApplication, QgsProcessingContext

    algorithm = QgsApplication.processingRegistry().createAlgorithmById(algorithm_id)
    context = QgsProcessingContext()
    feedback = recording_feedback()
    results, ok = algorithm.run(parameters, context, feedback)
    assert ok == expect_success, feedback.errors
    return results, context, feedback.errors


@pytest.mark.usefixtures("provider")
def test_vigor_drop_returns_a_styled_polygon_layer(
    conn: psycopg.Connection[Any], schema: str, qgis_connection: str
) -> None:
    from qgis.core import QgsProcessingUtils

    ids = insert_reporting_dataset(conn)
    results, context, _ = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "YEAR": 2025,
            "THRESHOLD": 15.0,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )

    assert results["COUNT"] == 2
    layer = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    assert layer.crs().authid() == "EPSG:2154"
    assert layer.featureCount() == 2
    rows = sorted(
        (feature["parcel_id"], feature["ndvi_change_pct"]) for feature in layer.getFeatures()
    )
    assert rows == sorted([(ids["P1"], pytest.approx(-22.5)), (ids["P5"], -25.0)])
    feature = next(layer.getFeatures())
    assert feature.geometry().area() == pytest.approx(10_000.0)
    assert layer.renderer().type() == "graduatedSymbol"
    assert layer.renderer().classAttribute() == "ndvi_change_pct"


@pytest.mark.usefixtures("provider")
def test_compute_ndvi_writes_observations_and_a_summary(
    conn: psycopg.Connection[Any],
    schema: str,
    qgis_connection: str,
    test_data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qgis.core import QgsProcessingUtils

    load_parcels(conn, test_data / "parcels_77022_sample.geojson", "77022", schema=schema)
    extent = pipeline._union_bounds(pipeline.parcel_geometries(conn, schema, 32631, None))
    scene = with_local_assets(
        recorded_scenes(test_data)[0], write_scene(tmp_path, extent, 1000, 3000)
    )
    # The algorithm must not reach the network: the STAC search is replaced.
    monkeypatch.setattr(
        pipeline, "default_scene_source", lambda settings: lambda *arguments: [scene]
    )

    results, context, _ = run_algorithm(
        "parcelvigor:compute_ndvi",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "START_DATE": "2025-06-01",
            "END_DATE": "2025-06-30",
            "MAX_CLOUD": 30,
            "COMMUNE": "77022",
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )

    assert (results["SCENES"], results["PARCELS"], results["OBSERVATIONS"]) == (1, 7, 7)
    summary = QgsProcessingUtils.mapLayerFromString(results["OUTPUT"], context)
    assert next(summary.getFeatures()).attributes() == [1, 1, 7, 7]
    row = conn.execute("SELECT count(*), min(ndvi_median) FROM ndvi_observations").fetchone()
    assert row is not None
    assert row[0] == 7 and row[1] == pytest.approx(0.5)


@pytest.mark.usefixtures("provider")
def test_unknown_connection_fails_with_a_clear_message() -> None:
    _, _, errors = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": "does-not-exist",
            "SCHEMA": "parcelvigor",
            "YEAR": 2025,
            "THRESHOLD": 15,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    assert any("does-not-exist" in error for error in errors)


@pytest.mark.usefixtures("provider")
def test_invalid_commune_is_refused(qgis_connection: str, schema: str) -> None:
    _, _, errors = run_algorithm(
        "parcelvigor:compute_ndvi",
        {
            "CONNECTION": qgis_connection,
            "SCHEMA": schema,
            "START_DATE": date(2025, 6, 1).isoformat(),
            "END_DATE": date(2025, 6, 30).isoformat(),
            "COMMUNE": "7702",
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    assert any("7702" in error for error in errors)


@pytest.fixture
def save_connection(qgis_app: Any, test_dsn: str) -> Iterator[Any]:
    """Save QGIS connections to the test server with chosen credentials."""
    from psycopg.conninfo import conninfo_to_dict
    from qgis.core import QgsDataSourceUri, QgsProviderRegistry

    metadata = QgsProviderRegistry.instance().providerMetadata("postgres")
    parts = conninfo_to_dict(test_dsn)
    saved: list[str] = []

    def save(name: str, user: str, password: str) -> str:
        uri = QgsDataSourceUri()
        uri.setConnection(
            str(parts.get("host", "localhost")),
            str(parts.get("port", "5432")),
            str(parts.get("dbname", "")),
            user,
            password,
        )
        configuration = {"saveUsername": bool(user), "savePassword": bool(password)}
        metadata.saveConnection(metadata.createConnection(uri.uri(False), configuration), name)
        saved.append(name)
        return name

    yield save
    for name in saved:
        metadata.deleteConnection(name)


@pytest.mark.usefixtures("provider")
def test_connection_without_stored_credentials_is_explained(save_connection: Any) -> None:
    name = save_connection("pv-no-credentials", "", "")
    _, _, errors = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": name,
            "SCHEMA": "parcelvigor",
            "YEAR": 2025,
            "THRESHOLD": 15,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    assert any("no stored user name or password" in error for error in errors)
    assert any("Edit Connection" in error for error in errors)


@pytest.mark.usefixtures("provider")
def test_refused_login_points_to_the_qgis_connection(save_connection: Any, test_dsn: str) -> None:
    from psycopg.conninfo import conninfo_to_dict

    user = str(conninfo_to_dict(test_dsn).get("user", ""))
    name = save_connection("pv-wrong-password", user, "not-the-password")
    _, _, errors = run_algorithm(
        "parcelvigor:vigor_drop",
        {
            "CONNECTION": name,
            "SCHEMA": "parcelvigor",
            "YEAR": 2025,
            "THRESHOLD": 15,
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        expect_success=False,
    )
    text = "\n".join(errors)
    assert "password authentication failed" in text
    assert "pv-wrong-password" in text and "Edit Connection" in text
    assert "PV_DB_DSN" not in text
