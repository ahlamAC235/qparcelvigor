# SPDX-License-Identifier: GPL-2.0-or-later
"""Seasonal NDVI, year-on-year change and drop detection on hand-made data.

Every expected value below can be checked by hand from the DATASET table.
NDVI values were chosen to be exact in binary floating point where a
threshold boundary is tested (0.5, 0.375, 0.125...).
"""

from __future__ import annotations

import io
from datetime import date
from typing import Any

import psycopg
import pytest

from parcelvigor import report
from parcelvigor.cli import EXIT_OK, main
from tests.integration.helpers import insert_parcel, square_wkt

SCENES = {
    "S24_MAR": date(2024, 3, 15),  # before the April-September season
    "S24_MAY": date(2024, 5, 10),
    "S24_JUL": date(2024, 7, 10),
    "S24_AUG": date(2024, 8, 20),
    "S25_MAY": date(2025, 5, 12),
    "S25_JUL": date(2025, 7, 12),
    "S25_AUG": date(2025, 8, 22),
    "S25_OCT": date(2025, 10, 1),  # after the season
}

# parcel -> scene -> (ndvi_median, valid_pixel_ratio)
DATASET: dict[str, dict[str, tuple[float, float]]] = {
    # 2024: median(0.8, 0.7, 0.9) = 0.8, March ignored.
    # 2025: median(0.60, 0.62, 0.64) = 0.62. Change -0.18, i.e. -22.5 %.
    "P1": {
        "S24_MAR": (0.1, 1.0),
        "S24_MAY": (0.8, 1.0),
        "S24_JUL": (0.7, 1.0),
        "S24_AUG": (0.9, 1.0),
        "S25_MAY": (0.60, 1.0),
        "S25_JUL": (0.62, 1.0),
        "S25_AUG": (0.64, 1.0),
    },
    # 0.5 -> median(0.45, 0.44, 0.46) = 0.45: -10 %. October ignored.
    "P2": {
        "S24_MAY": (0.5, 1.0),
        "S24_JUL": (0.5, 1.0),
        "S24_AUG": (0.5, 1.0),
        "S25_MAY": (0.45, 1.0),
        "S25_JUL": (0.44, 1.0),
        "S25_AUG": (0.46, 0.9),
        "S25_OCT": (0.95, 1.0),
    },
    # 0.6 -> 2025 median(0.57, 0.6) = 0.585: -2.5 %. The 0.3 observation is
    # cloudy (40 % valid) and ignored; with it the median would be 0.57.
    "P3": {
        "S24_MAY": (0.6, 1.0),
        "S24_JUL": (0.6, 1.0),
        "S25_MAY": (0.3, 0.4),
        "S25_JUL": (0.57, 1.0),
        "S25_AUG": (0.6, 0.5),
    },
    # 2025 only: no year-on-year change.
    "P4": {"S25_JUL": (0.7, 1.0)},
    # 0.5 -> 0.375: exactly -25 %, to test the strict threshold.
    "P5": {"S24_JUL": (0.5, 1.0), "S25_JUL": (0.375, 1.0)},
    # Previous NDVI of 0 (water): absolute change only.
    "P6": {"S24_JUL": (0.0, 1.0), "S25_JUL": (0.125, 1.0)},
}


@pytest.fixture
def parcel_ids(conn: psycopg.Connection[Any], schema: str) -> dict[str, int]:
    ids = {}
    for index, name in enumerate(DATASET):
        source_id = f"770220000A{index + 1:04d}"
        ids[name] = insert_parcel(
            conn, source_id, square_wkt(663_000 + 200 * index, 6_814_000, 100)
        )
    conn.cursor().executemany(
        "INSERT INTO scenes (scene_id, acquired_on, cloud_cover) VALUES (%s, %s, 5)",
        list(SCENES.items()),
    )
    conn.cursor().executemany(
        "INSERT INTO ndvi_observations (parcel_id, scene_id, ndvi_mean, ndvi_median, ndvi_std, "
        "valid_pixel_ratio, n_pixels) VALUES (%s, %s, %s, %s, 0.01, %s, 100)",
        [
            (ids[name], scene_id, median, median, ratio)
            for name, observations in DATASET.items()
            for scene_id, (median, ratio) in observations.items()
        ],
    )
    conn.commit()
    return ids


def season(conn: psycopg.Connection[Any], ids: dict[str, int], *args: Any) -> dict[str, Any]:
    placeholders = ", ".join(["%s"] * len(args))
    rows = conn.execute(
        f"SELECT parcel_id, ndvi_season, n_observations FROM season_ndvi({placeholders})", args
    ).fetchall()
    names = {parcel_id: name for name, parcel_id in ids.items()}
    return {names[parcel_id]: (value, count) for parcel_id, value, count in rows}


def test_season_ndvi_uses_april_to_september_and_valid_observations(
    conn: psycopg.Connection[Any], parcel_ids: dict[str, int]
) -> None:
    assert season(conn, parcel_ids, 2024) == {
        "P1": (pytest.approx(0.8), 3),
        "P2": (pytest.approx(0.5), 3),
        "P3": (pytest.approx(0.6), 2),
        "P5": (pytest.approx(0.5), 1),
        "P6": (pytest.approx(0.0), 1),
    }
    seasons_2025 = season(conn, parcel_ids, 2025)
    assert seasons_2025["P1"] == (pytest.approx(0.62), 3)
    assert seasons_2025["P2"] == (pytest.approx(0.45), 3)
    assert seasons_2025["P3"] == (pytest.approx(0.585), 2)
    assert seasons_2025["P4"] == (pytest.approx(0.7), 1)


def test_season_window_and_validity_threshold_are_parameters(
    conn: psycopg.Connection[Any], parcel_ids: dict[str, int]
) -> None:
    # March included: median(0.1, 0.8, 0.7, 0.9) = 0.75.
    assert season(conn, parcel_ids, 2024, 3, 9)["P1"] == (pytest.approx(0.75), 4)
    # Cloudy observation accepted: median(0.3, 0.57, 0.6) = 0.57.
    assert season(conn, parcel_ids, 2025, 4, 9, 0.3)["P3"] == (pytest.approx(0.57), 3)
    # Up to October: median(0.45, 0.44, 0.46, 0.95) = 0.455.
    assert season(conn, parcel_ids, 2025, 4, 10)["P2"] == (pytest.approx(0.455), 4)


@pytest.mark.usefixtures("parcel_ids")
@pytest.mark.parametrize(("start", "end"), [(0, 9), (4, 13), (9, 4)])
def test_season_rejects_invalid_months(
    conn: psycopg.Connection[Any], start: int, end: int
) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="start_month <= end_month"):
        conn.execute("SELECT * FROM season_ndvi(2025, %s, %s)", (start, end))


def test_vigor_change_compares_each_year_with_the_previous_one(
    conn: psycopg.Connection[Any], parcel_ids: dict[str, int]
) -> None:
    rows = conn.execute(
        "SELECT parcel_id, year, ndvi_previous, ndvi_season, ndvi_change, ndvi_change_pct "
        "FROM v_vigor_change ORDER BY parcel_id"
    ).fetchall()
    names = {parcel_id: name for name, parcel_id in parcel_ids.items()}
    by_name = {names[row[0]]: row[1:] for row in rows}

    assert set(by_name) == {"P1", "P2", "P3", "P5", "P6"}, "P4 has no 2024 season"
    assert by_name["P1"] == (
        2025,
        pytest.approx(0.8),
        pytest.approx(0.62),
        pytest.approx(-0.18),
        pytest.approx(-22.5),
    )
    assert by_name["P5"][4] == -25.0
    assert by_name["P6"][3:] == (pytest.approx(0.125), None)


def test_vigor_drop_applies_a_strict_threshold(
    conn: psycopg.Connection[Any], parcel_ids: dict[str, int]
) -> None:
    def drops(threshold: float, year: int | None = 2025) -> list[int]:
        rows = conn.execute(
            "SELECT parcel_id FROM vigor_drop(%s, %s)", (threshold, year)
        ).fetchall()
        return [row[0] for row in rows]

    ids = parcel_ids
    assert drops(15) == [ids["P5"], ids["P1"]], "largest drop first"
    assert drops(25) == [], "neither -25 % nor -22.5 % exceeds 25 %"
    assert drops(24.9) == [ids["P5"]]
    assert drops(22) == [ids["P5"], ids["P1"]]
    assert drops(5) == [ids["P5"], ids["P1"], ids["P2"]]
    assert drops(15, 2024) == []
    assert drops(15, None) == [ids["P5"], ids["P1"]]


def test_default_drop_view_uses_15_percent(
    conn: psycopg.Connection[Any], parcel_ids: dict[str, int]
) -> None:
    rows = conn.execute("SELECT parcel_id FROM v_vigor_drop").fetchall()
    assert [row[0] for row in rows] == [parcel_ids["P5"], parcel_ids["P1"]]


@pytest.mark.usefixtures("parcel_ids")
@pytest.mark.parametrize("threshold", [0, -5, 150])
def test_vigor_drop_rejects_out_of_range_thresholds(
    conn: psycopg.Connection[Any], threshold: float
) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="threshold_percent"):
        conn.execute("SELECT * FROM vigor_drop(%s)", (threshold,))


def test_report_module_returns_typed_rows(
    conn: psycopg.Connection[Any], schema: str, parcel_ids: dict[str, int]
) -> None:
    drops = report.vigor_drops(conn, schema, 2025, 15.0)
    assert [drop.parcel_id for drop in drops] == [parcel_ids["P5"], parcel_ids["P1"]]
    first = drops[0]
    assert (first.source_id, first.section_code, first.year) == ("770220000A0005", "0000A", 2025)
    assert (first.ndvi_previous, first.ndvi_season, first.ndvi_change_pct) == (0.5, 0.375, -25.0)
    assert first.area_m2 == 10_000.0
    assert len(report.vigor_drops(conn, schema, 2025, 15.0, limit=1)) == 1
    assert report.vigor_drops(conn, schema, 2025, 15.0, commune_code="77023") == []


def test_time_series_is_ordered_by_date(
    conn: psycopg.Connection[Any], schema: str, parcel_ids: dict[str, int]
) -> None:
    series = report.parcel_time_series(conn, schema, parcel_ids["P3"])
    assert [point.acquired_on for point in series] == [
        date(2024, 5, 10),
        date(2024, 7, 10),
        date(2025, 5, 12),
        date(2025, 7, 12),
        date(2025, 8, 22),
    ]
    assert series[2].valid_pixel_ratio == pytest.approx(0.4)
    assert report.parcel_time_series(conn, schema, -1) == []


def test_text_and_csv_rendering(
    conn: psycopg.Connection[Any], schema: str, parcel_ids: dict[str, int]
) -> None:
    drops = report.vigor_drops(conn, schema, 2025, 15.0)
    table = report.format_table(drops).splitlines()
    assert table[0].split() == [
        "Parcel",
        "Section",
        "NDVI",
        "N-1",
        "NDVI",
        "N",
        "Change",
        "%",
        "Area",
        "m2",
    ]
    assert table[2].split() == ["770220000A0005", "0000A", "0.500", "0.375", "-25.0", "10000"]

    buffer = io.StringIO()
    report.write_csv(drops, buffer)
    lines = buffer.getvalue().splitlines()
    assert lines[0].startswith("parcel_id,source_id,commune_code,section_code,year")
    assert len(lines) == 3


def test_report_command_prints_the_drops(
    schema: str,
    parcel_ids: dict[str, int],
    test_dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("PV_DB_DSN", test_dsn)
    assert main(["--schema", schema, "report", "--year", "2025"]) == EXIT_OK
    output = capsys.readouterr().out
    assert "770220000A0005" in output and "770220000A0001" in output
    assert "770220000A0002" not in output

    assert main(["--schema", schema, "report", "--year", "2025", "--format", "csv"]) == EXIT_OK
    assert capsys.readouterr().out.count("\n") == 3
