# Known limitations

QParcelVigor flags parcels whose vegetation looks weaker than the year before.
It is a screening tool: a flagged parcel deserves a look, not a conclusion.
These are the reasons why.

## Resolution

- **10 m pixels.** Sentinel-2 red and near-infrared bands have 10 m pixels,
  so a parcel of 1,000 m² holds about ten of them. Small parcels give noisy
  statistics; parcels without any pixel centre inside them are not measured at
  all. On Barbizon, about one parcel in ten (269 of 2,681, all under 1,000 m²)
  got no observation.
- **Edge pixels.** A pixel counts for a parcel when its centre is inside it, so
  along the boundary a pixel may mix the parcel with a road, a hedge or the
  neighbouring field. The narrower the parcel, the stronger the effect.
- **Slivers.** Geometry repair can leave very thin parcels (a few square
  metres after reprojection). They are stored, but they are too small to be
  measured.

## Atmosphere and clouds

- **Cloud masking relies on the Scene Classification Layer** (SCL) produced by
  ESA's Sen2Cor. It misses thin cirrus and the edges of clouds and shadows
  fairly often. Residual cloud lowers NDVI, which can look like a drop.
  Median aggregation over a season limits the damage but does not remove it.
- **Scene filtering uses the catalogue's cloud cover**, computed over the
  whole tile. A scene at 35 % cover can be clear over the commune, and a scene
  at 5 % can be cloudy right over it.
- **No topographic correction.** Slopes facing away from the sun look darker.
  The comparison is year on year on the same parcel, so the effect largely
  cancels out, but values from steep parcels should not be compared with flat
  ones.

## The index itself

- **NDVI saturates over dense canopy.** Above about 0.8, a further increase in
  biomass barely changes NDVI; a drop in a dense forest can stay hidden until
  it is substantial.
- **NDVI depends on the date.** Vegetation follows a seasonal cycle and the
  dates of usable scenes differ every year. The seasonal value is the median
  over April to September, so one year with mostly early-spring scenes and
  another with mostly summer scenes are not strictly comparable. Check the
  time series of a flagged parcel before drawing conclusions.
- **A season can rest on very few scenes.** In a cloudy year, the cloud
  filter may leave only a handful of usable dates (2 for Barbizon in 2024 at
  20 % maximum cover). The seasonal value is then close to a single
  observation. `season_ndvi()` returns `n_observations` for this reason.
- **A relative change needs a meaningful baseline.** The percentage is
  computed only when the previous season's NDVI is above zero; for water and
  bare surfaces, only the absolute change is given.

## What a drop means

- **Crop rotation is the most common false positive.** A field in wheat one
  year and in spring crops or fallow the next shows a large drop with nothing
  wrong. On Barbizon, the largest drops of 2025 (around -45 %) are farmland in
  section V, almost certainly rotation. Use `flag-forest` and filter on
  `is_forest` to focus on woodland.
- **Harvest, mowing and logging** are drops too, and legitimate ones.
- **Building work, new roads and other land-use changes** appear as drops on
  the parcels concerned.

## Data

- **Duplicate tiles.** A parcel near a tile boundary can be covered by two
  Sentinel-2 tiles on the same date, since neighbouring tiles overlap by about
  10 km. Each tile is stored as its own scene, so that date weighs twice in
  the seasonal median. (Barbizon lies entirely in tile 31UDP and is not
  affected.)
- **The cadastre is not a land cover map.** Parcel boundaries follow ownership,
  not vegetation; a single parcel can hold a wood, a lawn and a house.
- **Earth Search is a third-party catalogue.** Its availability, its
  processing baseline and its asset names can change. The pipeline was
  checked against it on 2026-12-18. See [data_sources.md](data_sources.md).
