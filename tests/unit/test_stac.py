# SPDX-License-Identifier: GPL-2.0-or-later
"""Scene search, against a recorded Earth Search response instead of the network."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pystac
import pytest
from pystac_client.exceptions import APIError

from parcelvigor.errors import StacSearchError
from parcelvigor.stac import (
    MAX_BACKOFF_SECONDS,
    reflectance_conversion,
    scene_from_item,
    scenes_from_items,
    search_scenes,
)

BBOX = (2.58, 48.43, 2.64, 48.46)


@pytest.fixture
def recorded(test_data: Path) -> list[dict[str, Any]]:
    """Three Sentinel-2 L2A items over Barbizon, June 2025, trimmed to what is used."""
    document = json.loads((test_data / "earth_search_items.json").read_text(encoding="utf-8"))
    return document["features"]


def items_of(features: list[dict[str, Any]]) -> list[pystac.Item]:
    return [pystac.Item.from_dict(copy.deepcopy(feature)) for feature in features]


class FakeSearch:
    def __init__(self, items: list[pystac.Item]) -> None:
        self._items = items

    def items(self) -> list[pystac.Item]:
        return self._items


class FakeClient:
    """Replays a list of outcomes: an exception to raise or items to return."""

    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    def open(self, url: str) -> FakeClient:
        return self

    def search(self, **parameters: Any) -> FakeSearch:
        self.calls.append(parameters)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeSearch(outcome)


def test_recorded_items_become_sorted_scenes(recorded: list[dict[str, Any]]) -> None:
    scenes = scenes_from_items(items_of(recorded))
    assert [scene.acquired_on for scene in scenes] == [
        date(2025, 6, 13),
        date(2025, 6, 18),
        date(2025, 6, 25),
    ]
    first = scenes[0]
    assert first.scene_id == "S2C_31UDP_20250613_0_L2A"
    assert first.red_href.endswith("/B04.tif")
    assert first.nir_href.endswith("/B08.tif")
    assert first.scl_href.endswith("/SCL.tif")
    assert first.item_url is not None and first.item_url.endswith(first.scene_id)
    assert 0 <= (first.cloud_cover or 0) <= 100


def test_earth_search_flag_cancels_the_published_offset(recorded: list[dict[str, Any]]) -> None:
    item = items_of(recorded[:1])[0]
    assert item.assets["red"].extra_fields["raster:bands"][0]["offset"] == -0.1
    assert reflectance_conversion(item, item.assets["red"]) == (0.0001, 0.0)


def test_published_offset_is_used_without_the_flag(recorded: list[dict[str, Any]]) -> None:
    feature = copy.deepcopy(recorded[0])
    del feature["properties"]["earthsearch:boa_offset_applied"]
    scene = scene_from_item(pystac.Item.from_dict(feature))
    assert scene is not None
    assert (scene.reflectance_scale, scene.reflectance_offset) == (0.0001, -0.1)


def test_defaults_apply_without_raster_metadata(recorded: list[dict[str, Any]]) -> None:
    feature = copy.deepcopy(recorded[0])
    del feature["assets"]["red"]["raster:bands"]
    del feature["properties"]["earthsearch:boa_offset_applied"]
    scene = scene_from_item(pystac.Item.from_dict(feature))
    assert scene is not None
    assert (scene.reflectance_scale, scene.reflectance_offset) == (0.0001, 0.0)


def test_item_without_scl_is_skipped_with_a_warning(
    recorded: list[dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    feature = copy.deepcopy(recorded[0])
    del feature["assets"]["scl"]
    assert scene_from_item(pystac.Item.from_dict(feature)) is None
    assert "missing scl" in caplog.text


def test_duplicate_items_are_merged(recorded: list[dict[str, Any]]) -> None:
    assert len(scenes_from_items(items_of(recorded + recorded))) == 3


def test_search_sends_the_expected_query(recorded: list[dict[str, Any]]) -> None:
    client = FakeClient([items_of(recorded)])
    scenes = search_scenes(
        BBOX, date(2025, 6, 1), date(2025, 6, 30), 20.0, open_client=client.open
    )
    assert len(scenes) == 3
    assert client.calls == [
        {
            "collections": ["sentinel-2-l2a"],
            "bbox": list(BBOX),
            "datetime": "2025-06-01T00:00:00Z/2025-06-30T23:59:59Z",
            "query": {"eo:cloud_cover": {"lte": 20.0}},
            "limit": 100,
        }
    ]


def test_transient_failures_are_retried_with_a_growing_pause(
    recorded: list[dict[str, Any]],
) -> None:
    client = FakeClient([APIError("503"), ConnectionError("reset"), items_of(recorded)])
    pauses: list[float] = []
    scenes = search_scenes(
        BBOX,
        date(2025, 6, 1),
        date(2025, 6, 30),
        20.0,
        retries=3,
        backoff_seconds=2.0,
        open_client=client.open,
        sleep=pauses.append,
    )
    assert len(scenes) == 3
    assert pauses == [2.0, 4.0]


def test_search_gives_up_after_the_last_retry() -> None:
    client = FakeClient([TimeoutError("slow")] * 3)
    pauses: list[float] = []
    with pytest.raises(StacSearchError, match="failed after 3 attempts"):
        search_scenes(
            BBOX,
            date(2025, 6, 1),
            date(2025, 6, 30),
            20.0,
            retries=2,
            open_client=client.open,
            sleep=pauses.append,
        )
    assert len(pauses) == 2


def test_pause_is_capped(recorded: list[dict[str, Any]]) -> None:
    client = FakeClient([OSError("down")] * 5 + [items_of(recorded)])
    pauses: list[float] = []
    search_scenes(
        BBOX,
        date(2025, 6, 1),
        date(2025, 6, 30),
        20.0,
        retries=5,
        backoff_seconds=10.0,
        open_client=client.open,
        sleep=pauses.append,
    )
    assert pauses == [10.0, 20.0, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS, MAX_BACKOFF_SECONDS]


def test_reversed_dates_are_refused_before_any_request() -> None:
    client = FakeClient([])
    with pytest.raises(StacSearchError, match="before start date"):
        search_scenes(BBOX, date(2025, 7, 1), date(2025, 6, 1), 20.0, open_client=client.open)
    assert client.calls == []
