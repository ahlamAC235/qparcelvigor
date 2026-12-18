# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-18

First public release.

### Added

- PostGIS schema `parcelvigor`: parcels, management units, scenes and NDVI
  observations, with geometry normalisation to EPSG:2154 on insert,
  management units flagged stale when their parcels change, the
  `season_ndvi()` and `vigor_drop()` functions and the `v_vigor_change` and
  `v_vigor_drop` views.
- `parcelvigor` command-line tool: `init-db`, `load-parcels`, `refresh-units`,
  `flag-forest`, `compute` and `report` (table or CSV).
- Loading of Etalab cadastre GeoJSON files, with per-feature validation and
  rejection reasons.
- Sentinel-2 L2A search on Earth Search with retries, windowed reads of the
  red, near-infrared and scene classification bands, cloud and shadow
  masking, and per-parcel mean, median and standard deviation of NDVI.
- QGIS plugin for QGIS 3.34 to 4.x: Processing algorithms *Compute NDVI for
  parcels* and *Detect vigor drops*, a dock panel with the list of drops, zoom
  to parcel and an NDVI time series chart, a colour-blind-safe layer style,
  and English and French translations.
- Documentation: user guide, architecture, database schema, data sources,
  limitations and developer guide.
- Continuous integration: lint, unit tests on Python 3.10 and 3.11,
  integration tests on PostGIS, plugin tests on QGIS 3.34 and 4.0, and
  packaging of the plugin ZIP; GitHub release on tag.

[Unreleased]: https://github.com/ahlamAC235/qparcelvigor/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ahlamAC235/qparcelvigor/releases/tag/v0.1.0
