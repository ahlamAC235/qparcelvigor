# Database schema

Everything lives in one PostgreSQL schema, `parcelvigor` by default
(`PV_DB_SCHEMA` to change it). `parcelvigor init-db` creates it by running the
four scripts of [`sql/`](../sql) in order, inside a single transaction:

| File | Content |
|------|---------|
| `001_schema.sql` | PostGIS extension, tables, indexes, constraints |
| `002_functions.sql` | `refresh_management_units`, `season_ndvi`, `flag_forest_parcels` |
| `003_triggers.sql` | Trigger functions and the two triggers on `parcels` |
| `004_views.sql` | `v_season_ndvi`, `v_vigor_change`, `vigor_drop`, `v_vigor_drop` |

Each script can be run again safely (`IF NOT EXISTS`, `CREATE OR REPLACE`),
so `init-db` doubles as an upgrade command. Data is never touched.

## Entity-relationship diagram

```mermaid
erDiagram
    parcels ||--o{ ndvi_observations : "observed in"
    scenes  ||--o{ ndvi_observations : "provides"
    management_units ||--|{ parcels : "groups (commune_code, section_code)"

    parcels {
        bigserial id PK
        text source_id UK "cadastral identifier (IDU)"
        char5 commune_code "INSEE code"
        text section_code "prefix + section, e.g. 0000A"
        boolean is_forest
        numeric area_m2 "set by trigger"
        geometry geom "MultiPolygon, EPSG:2154"
        timestamptz created_at
        timestamptz updated_at
    }
    management_units {
        bigserial id PK
        char5 commune_code UK
        text section_code UK
        geometry geom "MultiPolygon, EPSG:2154"
        boolean is_stale
        timestamptz refreshed_at
    }
    scenes {
        text scene_id PK "STAC item id"
        date acquired_on
        numeric cloud_cover "percent"
        text item_url
    }
    ndvi_observations {
        bigint parcel_id PK, FK
        text scene_id PK, FK
        double ndvi_mean
        double ndvi_median
        double ndvi_std
        real valid_pixel_ratio "0 to 1"
        integer n_pixels
    }
```

`management_units` is linked to `parcels` by the pair
`(commune_code, section_code)` rather than by a foreign key. A unit is a
derived object that is rebuilt from its parcels, never the other way round.

## Tables

### `parcels`

One row per cadastral parcel.

| Column | Type | Notes |
|--------|------|-------|
| `id` | `bigserial` | Primary key, referenced by observations |
| `source_id` | `text` | Unique. The 14-character Etalab identifier (`770220000A0001`) |
| `commune_code` | `char(5)` | INSEE code, checked against `^([0-9]{2}\|2[AB])[0-9]{3}$` |
| `section_code` | `text` | Cadastral prefix and section, five characters (`0000A`) |
| `is_forest` | `boolean` | `false` by default, set by `flag_forest_parcels()` |
| `area_m2` | `numeric(14,2)` | Set by the trigger, square metres in EPSG:2154 |
| `geom` | `geometry` | MultiPolygon in EPSG:2154, GiST index |
| `created_at`, `updated_at` | `timestamptz` | `updated_at` is refreshed whenever `geom` changes |

The geometry column is a plain `geometry` guarded by two CHECK constraints
(`enforce_srid_geom`, `enforce_geotype_geom`) instead of the typed
`geometry(MultiPolygon, 2154)`. PostgreSQL converts an incoming value to the
column type *before* BEFORE triggers run. With a typed column, inserting a
WGS84 polygon would fail before the trigger could reproject it. CHECK
constraints run after the trigger. PostGIS reads constraints with these names
to fill `geometry_columns`, so QGIS still sees a MultiPolygon layer in
EPSG:2154.

### `management_units`

Parcels grouped by cadastral section, the level at which a land manager
usually plans work.

| Column | Type | Notes |
|--------|------|-------|
| `id` | `bigserial` | Primary key |
| `commune_code`, `section_code` | | Unique together |
| `geom` | `geometry(MultiPolygon, 2154)` | Union of the section's parcels; NULL until the first refresh |
| `is_stale` | `boolean` | `true` when a parcel changed since the last refresh |
| `refreshed_at` | `timestamptz` | Time of the last rebuild |

### `scenes`

One row per Sentinel-2 L2A item that was processed.

| Column | Type | Notes |
|--------|------|-------|
| `scene_id` | `text` | STAC item id, e.g. `S2A_31UDP_20250625_0_L2A` |
| `acquired_on` | `date` | Acquisition date (UTC) |
| `cloud_cover` | `numeric(5,2)` | Scene-level cloud cover in percent, from the catalogue |
| `item_url` | `text` | Link to the STAC item, for traceability |

### `ndvi_observations`

Zonal statistics of one parcel in one scene.

| Column | Type | Notes |
|--------|------|-------|
| `parcel_id` | `bigint` | FK to `parcels`, `ON DELETE CASCADE` |
| `scene_id` | `text` | FK to `scenes`, `ON DELETE CASCADE` |
| `ndvi_mean`, `ndvi_median`, `ndvi_std` | `double precision` | Over the valid pixels; std is the population standard deviation |
| `valid_pixel_ratio` | `real` | Valid pixels divided by `n_pixels`, between 0 and 1 |
| `n_pixels` | `integer` | Pixels whose centre lies inside the parcel |

Primary key `(parcel_id, scene_id)`, with extra indexes on `parcel_id` and
`scene_id`. Only observations with at least one valid pixel are stored.

## Triggers

### `parcels_prepare_geometry` (BEFORE INSERT OR UPDATE OF geom)

1. Rejects a geometry whose SRID is 0, with a hint to use `ST_SetSRID`.
2. Reprojects to EPSG:2154 when the SRID is different.
3. Repairs it with `ST_MakeValid` and keeps the polygonal part
   (`ST_CollectionExtract(..., 3)`), then converts it to MultiPolygon.
4. Rejects an empty result (a line, a point, or a polygon of zero area).
5. Sets `area_m2` and `updated_at`.

The normalisation lives in the database rather than in the loader, so a parcel
edited by hand in QGIS gets the same treatment as one loaded by the CLI.

### `parcels_flag_management_unit` (AFTER INSERT OR UPDATE OR DELETE)

Marks the unit of the parcel's section as stale, creating it if needed. On an
update both the old and the new section are flagged, because moving a parcel
changes both outlines. The geometry is not rebuilt here: a bulk load of
thousands of parcels would otherwise compute thousands of unions.

## Functions

| Function | Returns | Purpose |
|----------|---------|---------|
| `refresh_management_units()` | `integer` | Rebuilds every stale unit with `ST_UnaryUnion` of its parcels, clears `is_stale`, deletes units left without parcels. Returns the number of rebuilt units. |
| `season_ndvi(year, start_month = 4, end_month = 9, min_valid_ratio = 0.5)` | table `(parcel_id, ndvi_season, n_observations)` | Median of `ndvi_median` per parcel over the season, ignoring observations with `valid_pixel_ratio` below `min_valid_ratio`. |
| `vigor_drop(threshold_percent = 15, reference_year = NULL)` | rows of `v_vigor_change` | Parcels whose seasonal NDVI fell by **more than** `threshold_percent` %, largest drops first. |
| `flag_forest_parcels(forest_table, geom_column = 'geom', min_share = 0.5)` | `integer` | Sets `is_forest` from a forest layer such as BD Forêt. Returns the number of forest parcels. |
| `mark_management_unit_stale(commune_code, section_code)` | `void` | Used by the trigger. |

Every function is created with `SET search_path FROM CURRENT`. `init-db` sets
the search path to `<schema>, public` before creating them, so the functions
always find their own tables whatever the caller's search path is.

## Views

| View | Content |
|------|---------|
| `v_season_ndvi` | `season_ndvi(year)` for every year that has scenes: `year, parcel_id, ndvi_season, n_observations` |
| `v_vigor_change` | For each parcel and year N with a season in N-1: `ndvi_season`, `ndvi_previous`, `ndvi_change` (N minus N-1) and `ndvi_change_pct` (relative to N-1, in percent), plus parcel attributes and geometry |
| `v_vigor_drop` | `vigor_drop()` with its default threshold of 15 % |

`ndvi_change_pct` is NULL when the previous season's NDVI is zero or negative
(water, bare soil): a relative change has no meaning there.

## Useful queries

```sql
-- Seasonal NDVI for 2025, May to August only
SELECT * FROM parcelvigor.season_ndvi(2025, 5, 8);

-- Parcels that lost more than 25 % between 2024 and 2025
SELECT source_id, ndvi_previous, ndvi_season, ndvi_change_pct
FROM parcelvigor.vigor_drop(25, 2025);

-- Time series of one parcel
SELECT s.acquired_on, o.ndvi_median, o.valid_pixel_ratio
FROM parcelvigor.ndvi_observations o
JOIN parcelvigor.scenes s USING (scene_id)
WHERE o.parcel_id = 42
ORDER BY s.acquired_on;
```
