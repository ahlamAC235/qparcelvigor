# SPDX-License-Identifier: GPL-2.0-or-later
"""GeoJSON reading and parcel validation, without a database."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from parcelvigor.cadastre import (
    FeatureRejectedError,
    LoadReport,
    feature_to_record,
    geojson_srid,
    read_feature_collection,
)
from parcelvigor.errors import ParcelLoadError

SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}


def etalab_feature(source_id: str, geometry: Any = SQUARE, **properties: Any) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {"id": source_id, **properties},
    }


def test_record_takes_commune_and_section_from_the_identifier() -> None:
    record = feature_to_record(etalab_feature("770220000V0124"), "77022")
    assert record.source_id == "770220000V0124"
    assert record.commune_code == "77022"
    assert record.section_code == "0000V"
    assert json.loads(record.geometry_json) == SQUARE


def test_two_letter_sections_and_absorbed_commune_prefixes_are_kept() -> None:
    record = feature_to_record(etalab_feature("77022123AB0001"), "77022")
    assert record.section_code == "123AB"


def test_corsican_commune_codes_are_accepted() -> None:
    record = feature_to_record(etalab_feature("2A0040000A0001"), "2A004")
    assert record.commune_code == "2A004"


def test_multipolygons_are_accepted() -> None:
    multi = {"type": "MultiPolygon", "coordinates": [SQUARE["coordinates"]]}
    assert feature_to_record(etalab_feature("770220000A0001", multi), "77022")


@pytest.mark.parametrize(
    ("feature", "message"),
    [
        (
            etalab_feature("770220000A0001", {"type": "LineString", "coordinates": []}),
            "LineString",
        ),
        (etalab_feature("770220000A0001", None), "missing"),
        (etalab_feature("770230000A0001", commune="77023"), "commune 77023"),
        (etalab_feature("not-an-idu"), "not a cadastral identifier"),
        ({"type": "Feature", "geometry": SQUARE, "properties": {}}, "<no id>"),
        ("not a feature", "not a JSON object"),
    ],
)
def test_unusable_features_are_rejected_with_a_reason(feature: Any, message: str) -> None:
    with pytest.raises(FeatureRejectedError, match=message):
        feature_to_record(feature, "77022")


def test_feature_id_is_used_when_properties_have_none() -> None:
    feature = {"type": "Feature", "id": "770220000A0001", "geometry": SQUARE, "properties": {}}
    assert feature_to_record(feature, "77022").source_id == "770220000A0001"


def test_fixture_file_is_read_with_wgs84_coordinates(test_data: Path) -> None:
    features, srid = read_feature_collection(test_data / "parcels_77022_sample.geojson")
    assert len(features) == 11
    assert srid == 4326


def test_gzipped_files_are_read_transparently(test_data: Path, tmp_path: Path) -> None:
    plain = test_data / "parcels_77022_sample.geojson"
    packed = tmp_path / "cadastre-77022-parcelles.json.gz"
    packed.write_bytes(gzip.compress(plain.read_bytes()))
    assert read_feature_collection(packed) == read_feature_collection(plain)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{not json", "Cannot read"),
        ('{"type": "Feature"}', "not a GeoJSON FeatureCollection"),
        ('{"type": "FeatureCollection", "features": 3}', "no 'features' array"),
    ],
)
def test_malformed_files_raise_parcel_load_error(
    tmp_path: Path, content: str, message: str
) -> None:
    path = tmp_path / "broken.geojson"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ParcelLoadError, match=message):
        read_feature_collection(path)


def test_missing_file_raises_parcel_load_error(tmp_path: Path) -> None:
    with pytest.raises(ParcelLoadError, match="Cannot read"):
        read_feature_collection(tmp_path / "absent.geojson")


@pytest.mark.parametrize(
    ("name", "srid"),
    [
        ("urn:ogc:def:crs:EPSG::2154", 2154),
        ("EPSG:3857", 3857),
        ("urn:ogc:def:crs:EPSG:6.6:2154", 2154),
        ("urn:ogc:def:crs:OGC:1.3:CRS84", 4326),
    ],
)
def test_legacy_crs_members_are_honoured(name: str, srid: int) -> None:
    document = {"crs": {"type": "name", "properties": {"name": name}}}
    assert geojson_srid(document) == srid


def test_unknown_crs_is_refused() -> None:
    with pytest.raises(ParcelLoadError, match="Unsupported GeoJSON crs"):
        geojson_srid({"crs": {"type": "link", "properties": {"href": "x"}}})


def test_report_keeps_only_the_first_rejection_messages() -> None:
    report = LoadReport()
    for number in range(30):
        report.reject(f"parcel {number}")
    assert report.rejected == 30
    assert len(report.rejections) == 20
    assert report.rejections[0] == "parcel 0"
