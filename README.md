# QParcelVigor

[![CI](https://github.com/ahlamAC235/qparcelvigor/actions/workflows/ci.yml/badge.svg)](https://github.com/ahlamAC235/qparcelvigor/actions/workflows/ci.yml)
[![Licence: GPL v2+](https://img.shields.io/badge/licence-GPL--2.0--or--later-blue.svg)](LICENSE)

Which cadastral parcels have lost vegetation vigor since last year?
QParcelVigor measures it with Sentinel-2 NDVI, stores one value per parcel and
per satellite pass in PostGIS, and compares each growing season with the one
before. The parcels that dropped the most show up on a map in QGIS, with
their NDVI history one click away.

It was written for woodland and farmland monitoring in France, on top of the
open Etalab cadastre, but the database and the pipeline only assume polygons
in EPSG:2154.

## What it does

- **Loads cadastral parcels** from the Etalab GeoJSON files, repairing and
  reprojecting geometries on the way in.
- **Finds Sentinel-2 L2A scenes** in the public Earth Search catalogue and
  reads only the pixels it needs from the Cloud-Optimised GeoTIFFs.
- **Masks clouds, shadows and snow** with the scene classification layer and
  stores mean, median and standard deviation of NDVI for each parcel and scene.
- **Compares growing seasons** (median NDVI from April to September) in SQL,
  and lists the parcels whose NDVI fell by more than a threshold.
- **In QGIS**: two Processing algorithms, and a panel with the list of drops,
  zoom to parcel and an NDVI time series chart. English and French.

```mermaid
flowchart LR
    A[Etalab cadastre] -->|load-parcels| D[(PostGIS)]
    B[Sentinel-2 L2A<br/>Earth Search] -->|compute| D
    D -->|season_ndvi · vigor_drop| E[report / CSV]
    D --> F[QGIS plugin<br/>map · table · chart]
```

## Quick start

Requirements: Python 3.10+, Docker (or any PostgreSQL 14+ with PostGIS 3).

```bash
git clone https://github.com/ahlamAC235/qparcelvigor && cd qparcelvigor
python -m pip install -e .
cp .env.example .env              # choose a password
docker compose --env-file .env -f docker/docker-compose.yml up -d --wait

parcelvigor --env-file .env init-db
curl -L -o cadastre-77022.json.gz \
  https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/77/77022/cadastre-77022-parcelles.json.gz
parcelvigor --env-file .env load-parcels cadastre-77022.json.gz --commune 77022
parcelvigor --env-file .env refresh-units
parcelvigor --env-file .env compute --start 2024-04-01 --end 2025-09-30 --max-cloud 20
parcelvigor --env-file .env report --year 2025 --limit 5
```

```text
        Parcel  Section  NDVI N-1  NDVI N  Change %  Area m2
--------------  -------  --------  ------  --------  -------
77022000AK0031    000AK     0.602   0.326     -45.8     1855
770220000V0130    0000V     0.858   0.467     -45.5    61745
770220000V0053    0000V     0.814   0.447     -45.2     1020
770220000V0131    0000V     0.867   0.479     -44.8    31125
770220000V0054    0000V     0.868   0.486     -43.9    46999
```

These are real figures for Barbizon (Seine-et-Marne). Most of them are
farmland in crop rotation rather than declining vegetation, and the 2024
season rests on only two clear scenes, which is why the
[limitations](docs/limitations.md) are worth a read before acting on a list.

### QGIS plugin

Download `qparcelvigor-<version>.zip` from the
[releases](https://github.com/ahlamAC235/qparcelvigor/releases) and install it
with *Plugins › Manage and Install Plugins › Install from ZIP*. It works with
QGIS 3.34 and later, including QGIS 4. The
[user guide](docs/user_guide.md#6-use-the-qgis-plugin) lists the Python
packages to add to QGIS.

## Documentation

| | |
|---|---|
| [User guide](docs/user_guide.md) | From an empty database to a map of drops, CLI and QGIS |
| [Limitations](docs/limitations.md) | What NDVI at 10 m can and cannot tell you |
| [Data sources](docs/data_sources.md) | Cadastre, Sentinel-2, licences and download methods |
| [Database schema](docs/database_schema.md) | Tables, triggers, functions and views |
| [Architecture](docs/architecture.md) | How the pieces fit and why |
| [Developer guide](docs/developer_guide.md) | Tests, conventions, translations, releases |

## Project status

Version 0.1.0, experimental. The database schema may still change between
minor versions; `parcelvigor init-db` upgrades an existing database in place.
See the [changelog](CHANGELOG.md).

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and data

The code is licensed under the GNU General Public License, version 2 or (at
your option) any later version. See [LICENSE](LICENSE).

The tool downloads data it does not redistribute. Results derived from it
should credit the sources:

- Cadastral parcels: *Plan cadastral informatisé, DGFiP, via Etalab*,
  [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
- Imagery: *Contains modified Copernicus Sentinel data [year]*, processed by
  ESA, catalogued by Element 84 on Earth Search.
