# Data sources

QParcelVigor uses public data only. Nothing in this repository comes from a
private or restricted source. The test fixtures are either synthetic or a
trimmed recording of a public STAC response.

Addresses that may change are kept in one place,
[`src/parcelvigor/config.py`](../src/parcelvigor/config.py), next to the date
they were last checked.

| Dataset | Used for | Required |
|---------|----------|----------|
| Cadastre Etalab | Parcel geometries, commune and section codes | Yes |
| Sentinel-2 L2A (Earth Search) | Red, near-infrared and scene classification bands | Yes |
| IGN BD Forêt | Flagging forest parcels (`flag-forest`) | No |
| IGN Admin Express | Choosing a commune code, drawing commune outlines | No |

## Cadastre Etalab (parcels)

| | |
|---|---|
| Publisher | Etalab / DGFiP, on data.gouv.fr |
| Licence | [Licence Ouverte / Open Licence 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) |
| Page | <https://cadastre.data.gouv.fr/datasets/cadastre-etalab> |
| Format | GeoJSON, gzipped, one file per commune and layer |
| CRS | EPSG:4326 (WGS84 longitude/latitude, as GeoJSON requires) |
| Update | Quarterly editions; `latest/` redirects to the newest one |
| Last checked | 2026-12-18 |

Download method, for the parcels of one commune (Barbizon, 77022):

```bash
curl -L -o data/cadastre-77022-parcelles.json.gz \
  https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/77/77022/cadastre-77022-parcelles.json.gz
```

The path is `communes/<department>/<commune>/`. The department folder has two
characters (`77`, `2A`), or three for overseas departments (`974`).
`parcelvigor.config.cadastre_parcels_url("77022")` builds it.

Fields used: `id` (14-character cadastral identifier), `commune`, `prefixe`
and `section`. The section code stored in the database is
`prefixe + section` padded to five characters (`0000A`), which is unique
within a commune even after communes merged.

Barbizon, the default area of interest, has 2,681 parcels (2026-09 edition).

## Sentinel-2 L2A (vegetation)

| | |
|---|---|
| Producer | ESA, Copernicus programme |
| Licence | Free, full and open access under the [Copernicus Sentinel data terms](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice); credit "Contains modified Copernicus Sentinel data [year]" |
| Catalogue | Element 84 Earth Search, STAC API <https://earth-search.aws.element84.com/v1>, collection `sentinel-2-l2a` |
| Hosting | AWS Registry of Open Data, [sentinel-2-l2a-cogs](https://registry.opendata.aws/sentinel-2-l2a-cogs/), public bucket, no account needed |
| Format | Cloud Optimized GeoTIFF, one file per band |
| CRS | UTM zones on WGS84, EPSG:326xx. Barbizon falls in tile 31UDP, EPSG:32631 |
| Resolution | 10 m for red (B04) and near-infrared (B08), 20 m for the scene classification (SCL) |
| Last checked | 2026-12-18 |

Download method: no manual download. `parcelvigor compute` searches the
catalogue with pystac-client and reads only the window covering the parcels
from each COG over HTTP ranges.

Assets read: `red`, `nir` and `scl`.

Reflectance conversion: the `raster:bands` metadata gives `scale = 0.0001`
and `offset = -0.1`. Items flagged `earthsearch:boa_offset_applied: true`
already have the processing-baseline offset removed from their pixels, so the
offset is not applied a second time (see `parcelvigor.stac.reflectance_conversion`).
This was checked against real pixels: the darkest red values over Barbizon
in June 2025 are around DN 280, impossible if the +1000 shift were still
present.

Planetary Computer is a possible alternative catalogue, but its assets need
a signing step with an extra package. It is not supported, to keep the
dependencies small.

## IGN BD Forêt (optional)

| | |
|---|---|
| Producer | IGN |
| Licence | Licence Ouverte / Open Licence 2.0 (IGN data are free since 2021) |
| Page | <https://cartes.gouv.fr/rechercher-une-donnee/dataset/IGNF_BD-FORET> |
| Format | Shapefile or GeoPackage, by department, in a 7z archive |
| CRS | EPSG:2154 (Lambert-93) for metropolitan France |
| Last checked | 2026-12-18 |

Download method: download the department archive (77 for Barbizon) from the
page above, then import the formation layer into PostGIS, for example:

```bash
ogr2ogr -f PostgreSQL "PG:$PV_DB_DSN" FORMATION_VEGETALE.shp \
  -nln bdforet.formation_vegetale -lco GEOMETRY_NAME=geom -nlt PROMOTE_TO_MULTI
parcelvigor flag-forest --table bdforet.formation_vegetale --min-share 0.5
```

The layer can be stored in any CRS: `flag_forest_parcels` reprojects it to
EPSG:2154 on the fly. Its polygons must not overlap, which is the case in
BD Forêt.

## IGN Admin Express (optional)

| | |
|---|---|
| Producer | IGN |
| Licence | Licence Ouverte / Open Licence 2.0 |
| Page | <https://cartes.gouv.fr/rechercher-une-donnee/dataset/IGNF_ADMIN-EXPRESS> |
| Format | Shapefile or GeoPackage, national, in a 7z archive |
| CRS | EPSG:2154 for metropolitan France (a WGS84 edition also exists) |
| Last checked | 2026-12-18 |

The pipeline filters on the INSEE code stored with each parcel, so Admin
Express is not needed to run it. It is handy to find a commune code and to
show commune outlines under the results in QGIS.
