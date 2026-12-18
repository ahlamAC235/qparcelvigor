# SPDX-License-Identifier: GPL-2.0-or-later
"""The pipeline end to end: recorded STAC items, synthetic rasters, real PostGIS."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import psycopg
import pystac
import pytest

from parcelvigor import pipeline
from parcelvigor.cadastre import load_parcels
from parcelvigor.config import Settings
from parcelvigor.errors import ParcelVigorError, PipelineCancelledError
from parcelvigor.stac import SceneRef, scenes_from_items
from tests.synthetic import with_local_assets, write_scene

START, END = date(2025, 6, 1), date(2025, 6, 30)


def recorded_scenes(test_data: Path) -> list[SceneRef]:
    document = json.loads((test_data / "earth_search_items.json").read_text(encoding="utf-8"))
    return scenes_from_items(pystac.Item.from_dict(f) for f in document["features"])


def all_cloud(scl: npt.NDArray[np.uint8]) -> None:
    scl[:] = 9


@pytest.fixture
def settings(schema: str) -> Settings:
    return Settings(db_dsn="unused", db_schema=schema, batch_size=3)


@pytest.fixture
def parcels_extent(conn: psycopg.Connection[Any], schema: str, test_data: Path) -> Any:
    load_parcels(conn, test_data / "parcels_77022_sample.geojson", "77022", schema=schema)
    conn.commit()
    geometries = pipeline.parcel_geometries(conn, schema, 32631, None)
    return pipeline._union_bounds(geometries)


@pytest.fixture
def scenes(tmp_path: Path, test_data: Path, parcels_extent: Any) -> list[SceneRef]:
    """The three June 2025 scenes: NDVI 0.5, NDVI 0.8, fully clouded."""
    clear, bright, cloudy = recorded_scenes(test_data)
    return [
        with_local_assets(clear, write_scene(tmp_path / "a", parcels_extent, 1000, 3000)),
        with_local_assets(bright, write_scene(tmp_path / "b", parcels_extent, 500, 4500)),
        with_local_assets(
            cloudy, write_scene(tmp_path / "c", parcels_extent, 1000, 3000, paint_scl=all_cloud)
        ),
    ]


def source_of(scenes: list[SceneRef]) -> pipeline.SceneSource:
    def source(bbox: Any, start: date, end: date, max_cloud: float) -> list[SceneRef]:
        # The search is made around Barbizon, in WGS84 degrees.
        assert 2.5 < bbox[0] < bbox[2] < 2.7
        assert 48.4 < bbox[1] < bbox[3] < 48.5
        return scenes

    return source


def table_contents(conn: psycopg.Connection[Any]) -> dict[str, list[Any]]:
    return {
        "scenes": conn.execute("SELECT * FROM scenes ORDER BY scene_id").fetchall(),
        "observations": conn.execute(
            "SELECT * FROM ndvi_observations ORDER BY parcel_id, scene_id"
        ).fetchall(),
    }


def test_observations_have_the_expected_values(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef]
) -> None:
    report = pipeline.run(conn, settings, START, END, scene_source=source_of(scenes))

    assert (report.scenes_found, report.scenes_processed, report.scenes_skipped) == (3, 3, 0)
    assert report.parcels_measured == 7
    assert report.observations_written == 14
    rows = conn.execute(
        "SELECT o.scene_id, count(*), min(ndvi_median), max(ndvi_median), max(ndvi_std), "
        "min(valid_pixel_ratio), min(n_pixels) "
        "FROM ndvi_observations o GROUP BY o.scene_id ORDER BY o.scene_id"
    ).fetchall()
    by_scene = {row[0]: row[1:] for row in rows}
    clear, bright, cloudy = (scene.scene_id for scene in scenes)
    count, low, high, spread, ratio, pixels = by_scene[clear]
    assert (count, ratio) == (7, 1.0)
    assert low == pytest.approx(0.5) and high == pytest.approx(0.5)
    assert spread == pytest.approx(0.0, abs=1e-6)
    assert pixels >= 20, "each fixture parcel is about 75 m x 78 m"
    assert by_scene[bright][1] == pytest.approx(0.8)
    assert cloudy not in by_scene
    # The fully clouded scene is still recorded as processed.
    assert conn.execute("SELECT count(*) FROM scenes").fetchone() == (3,)


def test_running_twice_leaves_the_same_rows(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef]
) -> None:
    pipeline.run(conn, settings, START, END, scene_source=source_of(scenes))
    first = table_contents(conn)

    second_report = pipeline.run(conn, settings, START, END, scene_source=source_of(scenes))

    assert table_contents(conn) == first
    assert second_report.observations_written == 14


def test_commune_filter_limits_the_parcels(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef]
) -> None:
    with pytest.raises(ParcelVigorError, match="No parcel found for commune 77023"):
        pipeline.run(
            conn, settings, START, END, commune_code="77023", scene_source=source_of(scenes)
        )
    report = pipeline.run(
        conn, settings, START, END, commune_code="77022", scene_source=source_of(scenes)
    )
    assert report.parcels_measured == 7


def test_scene_outside_the_parcels_is_skipped(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef], tmp_path: Path
) -> None:
    far_away = (700_000.0, 5_000_000.0, 700_500.0, 5_000_500.0)
    outside = with_local_assets(scenes[0], write_scene(tmp_path / "far", far_away, 1000, 3000))

    report = pipeline.run(conn, settings, START, END, scene_source=source_of([outside]))

    assert (report.scenes_processed, report.scenes_skipped) == (0, 1)
    assert conn.execute("SELECT count(*) FROM scenes").fetchone() == (0,)


def test_progress_is_reported_up_to_completion(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef]
) -> None:
    steps: list[float] = []
    pipeline.run(
        conn,
        settings,
        START,
        END,
        scene_source=source_of(scenes),
        on_progress=lambda fraction, message: steps.append(fraction),
    )
    assert steps[0] == 0.0
    assert steps[-1] == 1.0
    assert steps == sorted(steps)


def test_cancellation_keeps_the_scenes_already_committed(
    conn: psycopg.Connection[Any], settings: Settings, scenes: list[SceneRef]
) -> None:
    polls: list[bool] = []

    def cancel_after_first_scene() -> bool:
        # Polled once before each scene and once at the start of its parcels.
        polls.append(True)
        return len(polls) > 2

    with pytest.raises(PipelineCancelledError, match="after 1 of 3 scenes") as error:
        pipeline.run(
            conn,
            settings,
            START,
            END,
            scene_source=source_of(scenes),
            is_cancelled=cancel_after_first_scene,
        )
    partial = error.value.partial_report
    assert isinstance(partial, pipeline.PipelineReport)
    assert (partial.scenes_found, partial.scenes_processed) == (3, 1)
    conn.rollback()
    assert conn.execute("SELECT count(*) FROM scenes").fetchone() == (1,)


def test_reversed_dates_are_refused(conn: psycopg.Connection[Any], settings: Settings) -> None:
    with pytest.raises(ParcelVigorError, match="before start date"):
        pipeline.run(conn, settings, END, START, scene_source=source_of([]))


def test_empty_database_is_reported(conn: psycopg.Connection[Any], settings: Settings) -> None:
    with pytest.raises(ParcelVigorError, match="run load-parcels first"):
        pipeline.run(conn, settings, START, END, scene_source=source_of([]))
