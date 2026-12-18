# SPDX-License-Identifier: GPL-2.0-or-later
"""Searching Sentinel-2 L2A scenes in a STAC API.

The search returns light :class:`SceneRef` records holding only what the
pipeline needs: identifiers, date, cloud cover, the URLs of the three assets
it reads, and the reflectance conversion. Pixels are read later, by
:mod:`parcelvigor.raster`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import pystac
from pystac_client import Client
from pystac_client.exceptions import APIError

from parcelvigor.config import EARTH_SEARCH_URL, SENTINEL2_L2A_COLLECTION
from parcelvigor.errors import StacSearchError
from parcelvigor.ndvi import DEFAULT_REFLECTANCE_OFFSET, DEFAULT_REFLECTANCE_SCALE

logger = logging.getLogger(__name__)

# Asset keys of Earth Search v1 items: B04, B08 and the 20 m SCL band.
RED_ASSET = "red"
NIR_ASSET = "nir"
SCL_ASSET = "scl"
REQUIRED_ASSETS = (RED_ASSET, NIR_ASSET, SCL_ASSET)

# Page size requested from the API; pystac-client follows the "next" links.
PAGE_SIZE = 100
MAX_BACKOFF_SECONDS = 30.0

BoundingBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class SceneRef:
    """What the pipeline needs to know about one Sentinel-2 L2A item.

    Attributes:
        scene_id: STAC item id, e.g. ``S2A_31UDP_20250625_0_L2A``.
        acquired_on: Acquisition date (UTC).
        cloud_cover: Scene cloud cover in percent, if published.
        item_url: URL of the STAC item, if published.
        red_href: URL of the red band (B04, 10 m).
        nir_href: URL of the near-infrared band (B08, 10 m).
        scl_href: URL of the scene classification layer (20 m).
        reflectance_scale: Factor converting DN to reflectance.
        reflectance_offset: Offset added after scaling.
    """

    scene_id: str
    acquired_on: date
    cloud_cover: float | None
    item_url: str | None
    red_href: str
    nir_href: str
    scl_href: str
    reflectance_scale: float = DEFAULT_REFLECTANCE_SCALE
    reflectance_offset: float = DEFAULT_REFLECTANCE_OFFSET


def reflectance_conversion(item: pystac.Item, asset: pystac.Asset) -> tuple[float, float]:
    """Scale and offset turning an asset's DN into surface reflectance.

    They come from the ``raster:bands`` metadata of the asset, with one
    exception. Earth Search publishes ``offset: -0.1`` on every item of
    baseline 04.00 and later, but on items flagged
    ``earthsearch:boa_offset_applied: true`` the +1000 DN shift has already
    been removed from the COGs themselves. Applying the offset again would
    push dark vegetation to negative reflectance (red DN around 280 measured
    in June 2025 over Barbizon, which is 0.028, not -0.072). The flag wins.

    Args:
        item: The STAC item.
        asset: One of its band assets.

    Returns:
        ``(scale, offset)``.
    """
    bands = asset.extra_fields.get("raster:bands") or [{}]
    first_band: dict[str, Any] = bands[0] if isinstance(bands[0], dict) else {}
    scale = float(first_band.get("scale", DEFAULT_REFLECTANCE_SCALE))
    offset = float(first_band.get("offset", DEFAULT_REFLECTANCE_OFFSET))
    if item.properties.get("earthsearch:boa_offset_applied") is True:
        offset = 0.0
    return scale, offset


def scene_from_item(item: pystac.Item) -> SceneRef | None:
    """Turn a STAC item into a :class:`SceneRef`.

    Args:
        item: A Sentinel-2 L2A item.

    Returns:
        The scene, or None (with a warning) when a required asset or the
        acquisition date is missing.
    """
    missing = [key for key in REQUIRED_ASSETS if key not in item.assets]
    if missing or item.datetime is None:
        logger.warning(
            "Skipping item %s: missing %s", item.id, ", ".join(missing) or "acquisition date"
        )
        return None

    scale, offset = reflectance_conversion(item, item.assets[RED_ASSET])
    cloud_cover = item.properties.get("eo:cloud_cover")
    self_link = item.get_single_link("self")
    return SceneRef(
        scene_id=item.id,
        acquired_on=item.datetime.date(),
        cloud_cover=float(cloud_cover) if cloud_cover is not None else None,
        item_url=self_link.href if self_link else None,
        red_href=item.assets[RED_ASSET].href,
        nir_href=item.assets[NIR_ASSET].href,
        scl_href=item.assets[SCL_ASSET].href,
        reflectance_scale=scale,
        reflectance_offset=offset,
    )


def scenes_from_items(items: Iterable[pystac.Item]) -> list[SceneRef]:
    """Convert items to scenes, dropping unusable ones and duplicates.

    Args:
        items: STAC items, in any order. The same item can appear on two
            pages when the catalogue changes during pagination.

    Returns:
        Scenes sorted by date, then id.
    """
    scenes: dict[str, SceneRef] = {}
    for item in items:
        scene = scene_from_item(item)
        if scene is not None:
            scenes[scene.scene_id] = scene
    return sorted(scenes.values(), key=lambda scene: (scene.acquired_on, scene.scene_id))


def search_scenes(
    bbox: BoundingBox,
    start: date,
    end: date,
    max_cloud: float,
    *,
    stac_url: str = EARTH_SEARCH_URL,
    collection: str = SENTINEL2_L2A_COLLECTION,
    retries: int = 3,
    backoff_seconds: float = 2.0,
    open_client: Callable[[str], Client] = Client.open,
    sleep: Callable[[float], None] = time.sleep,
) -> list[SceneRef]:
    """Find the Sentinel-2 L2A scenes covering a bounding box.

    Pagination is handled by pystac-client, which follows the API's "next"
    links. A failed attempt (HTTP error, timeout, connection reset) restarts
    the whole search after a pause that doubles each time, capped at
    :data:`MAX_BACKOFF_SECONDS`.

    Args:
        bbox: ``(west, south, east, north)`` in WGS84 degrees.
        start: First acquisition date, included.
        end: Last acquisition date, included.
        max_cloud: Maximum scene cloud cover, in percent.
        stac_url: Root of the STAC API.
        collection: Collection id.
        retries: Attempts after the first failure.
        backoff_seconds: Pause before the first retry.
        open_client: Factory of the STAC client. Tests replace it.
        sleep: Function used to wait between attempts. Tests replace it.

    Returns:
        The scenes, sorted by date.

    Raises:
        StacSearchError: Every attempt failed, or the arguments are invalid.
    """
    if end < start:
        raise StacSearchError(f"End date {end} is before start date {start}.")
    parameters = _search_parameters(bbox, start, end, max_cloud, collection)
    attempt = 0
    while True:
        try:
            items = list(open_client(stac_url).search(**parameters).items())
            break
        except (APIError, OSError) as exc:
            if attempt >= retries:
                raise StacSearchError(
                    f"STAC search at {stac_url} failed after {attempt + 1} attempts: {exc}"
                ) from exc
            delay = min(backoff_seconds * 2**attempt, MAX_BACKOFF_SECONDS)
            logger.warning("STAC search failed (%s), retrying in %.0f s", exc, delay)
            sleep(delay)
            attempt += 1
    scenes = scenes_from_items(items)
    logger.info("%d scenes found between %s and %s", len(scenes), start, end)
    return scenes


def _search_parameters(
    bbox: Sequence[float], start: date, end: date, max_cloud: float, collection: str
) -> dict[str, Any]:
    return {
        "collections": [collection],
        "bbox": list(bbox),
        # A bare date as the end of an interval is read as its first instant
        # by some servers; spelling out the last second keeps `end` included.
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lte": max_cloud}},
        "limit": PAGE_SIZE,
    }
