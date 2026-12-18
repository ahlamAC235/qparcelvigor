# Architecture

QParcelVigor has three layers that can be used separately:

1. **A PostGIS schema** (`sql/`) that stores parcels, scenes and NDVI
   observations, and does the year-on-year comparison in SQL.
2. **A Python package**, `parcelvigor` (`src/parcelvigor/`), with a
   command-line tool. It loads the cadastre, finds Sentinel-2 scenes, computes
   the NDVI statistics and writes them to the database. It never imports QGIS.
3. **A QGIS plugin**, `qparcelvigor` (`plugin/qparcelvigor/`), which puts the
   same pipeline behind two Processing algorithms and a dock panel.

```mermaid
flowchart LR
    subgraph sources[Public data]
        CAD[Etalab cadastre<br/>GeoJSON]
        STAC[Earth Search STAC<br/>Sentinel-2 L2A COGs]
    end
    subgraph pkg[parcelvigor package]
        CLI[cli.py]
        LOAD[cadastre.py]
        PIPE[pipeline.py]
        RAS[raster.py · ndvi.py · zonal.py]
        REP[report.py]
    end
    subgraph db[PostGIS · schema parcelvigor]
        T[(parcels · scenes<br/>ndvi_observations<br/>management_units)]
        V[[season_ndvi · v_vigor_change<br/>vigor_drop]]
    end
    subgraph qgis[QGIS plugin]
        ALG[Processing algorithms]
        DOCK[Dock panel + chart]
    end

    CAD --> LOAD --> T
    STAC --> PIPE
    PIPE --> RAS --> PIPE --> T
    T --> V --> REP
    CLI --> LOAD & PIPE & REP
    ALG --> PIPE & REP
    DOCK --> ALG
    DOCK --> REP
```

## Why this split

The pipeline runs unattended (a cron job, a CI runner) as often as it runs in
QGIS, so it must not depend on QGIS. The plugin imports `parcelvigor` like any
other library; it adds the user interface, the connection handling and the
background tasks, and nothing else.

Year-on-year comparison is done in SQL rather than in Python. The database
already has every observation, the comparison is a grouped median and a join,
and doing it in a view means any client (QGIS, a BI tool, `psql`) gets the
same numbers.

## The database

See [database_schema.md](database_schema.md) for the tables, constraints and
functions. Points that shape the rest of the code:

- **Geometries are normalised by a trigger.** Whatever comes in (any SRID,
  invalid rings, a `Polygon` instead of a `MultiPolygon`) is transformed to
  EPSG:2154, repaired with `ST_MakeValid`, reduced to its polygonal part and
  stored as a `MultiPolygon` with its area. The loader can stay simple, and
  rows inserted by hand get the same treatment.
- **The geometry column is a plain `geometry`** with CHECK constraints on SRID
  and type, not a typmod such as `geometry(MultiPolygon, 2154)`. A typmod is
  enforced before `BEFORE` triggers run, which would reject the geometries the
  trigger is there to fix.
- **Functions pin their `search_path`** (`SET search_path FROM CURRENT`), so
  they behave the same whatever the caller's settings, and the schema name is
  configurable.
- **Every script is idempotent.** `init-db` runs them all again on an existing
  database to upgrade it; data is never dropped.

## The pipeline

`parcelvigor.pipeline.run()` is the only entry point used by both the CLI and
the plugin:

```mermaid
sequenceDiagram
    participant C as Caller (CLI or plugin)
    participant P as pipeline.run
    participant S as STAC search
    participant R as raster / zonal
    participant D as PostGIS

    C->>P: start, end, commune, callbacks
    P->>D: extent of the parcels (WGS84)
    P->>S: scenes intersecting the extent, cloud cover ≤ max
    S-->>P: SceneRef list (deduplicated, sorted)
    loop each scene
        P->>R: read red, NIR, SCL over the parcel extent only
        R-->>P: in-memory NDVI raster, NaN where masked
        loop each parcel
            P->>R: windowed zonal statistics
        end
        P->>D: upsert scene + observations, COMMIT
        P-->>C: progress, cancellation check
    end
    P-->>C: PipelineReport
```

Choices worth knowing about:

- **One read per scene, then one small window per parcel.** The red, NIR and
  SCL bands are read once over the bounding box of the parcels (plus one pixel)
  with HTTP range requests on the Cloud-Optimised GeoTIFFs, so a commune costs a
  few megabytes per scene instead of a whole 110 km tile. The NDVI is kept in
  an in-memory raster, and each parcel then reads only the window around its
  own bounds.
- **Masked pixels are NaN.** Clouds, shadows, snow, saturated and no-data
  pixels (SCL classes 0, 1, 3, 8, 9, 10, 11) become NaN in the NDVI raster.
  The zonal step needs no separate mask: a pixel is valid when it is not NaN.
- **Pixel-centre rule.** A pixel belongs to a parcel when its centre is inside
  the geometry (`all_touched=False`). A parcel without any pixel centre is too
  small to measure at 10 m and is skipped.
- **SCL is resampled, not the bands.** SCL is published at 20 m; it is read
  with nearest-neighbour resampling onto the 10 m grid of the red band, so
  class values are never averaged.
- **Reflectance scale and offset come from the STAC item.** Earth Search
  declares a scale of 0.0001 and an offset of -0.1 in `raster:bands`, but
  items flagged `earthsearch:boa_offset_applied` already have the offset
  removed from the pixel values; the offset is then ignored.
- **Each scene is its own transaction.** A failure or a cancellation keeps the
  scenes already written. Writes are upserts on `(parcel_id, scene_id)`, so a
  run can be repeated over the same dates without creating duplicates.
- **Cancellation is cooperative.** The caller passes `is_cancelled`; it is
  polled between scenes and every 200 parcels. `PipelineCancelledError`
  carries the partial report.

### Loading the cadastre

`cadastre.load_parcels()` reads an Etalab GeoJSON file (gzipped or not),
validates each feature (identifier format, commune, geometry type) and inserts
in batches with `INSERT ... ON CONFLICT (source_id) DO UPDATE`. A batch runs
inside a savepoint; when one row fails at database level (for instance a
polygon that repairs to nothing), the batch is replayed row by row so only the
faulty rows are rejected. The returned `LoadReport` counts inserted, updated
and rejected features and keeps the first rejection messages.

### SQL composition

Every identifier that can vary (schema, table, column) is composed with
`psycopg.sql.Identifier`; values are always bound parameters. No SQL string is
built with f-strings or `%` formatting.

### Errors and exit codes

All errors raised on purpose derive from `ParcelVigorError`. The CLI turns
them into a one-line message on stderr and exit code 1; argument errors give
exit code 2, as argparse does; success is 0.

## The plugin

| Module | Role |
|--------|------|
| `__init__.py` | `classFactory`; makes `parcelvigor` importable (installed copy first, vendored copy otherwise) |
| `plugin.py` | Registers the Processing provider, the menu entry, the toolbar button and the translator |
| `processing_provider.py` | Provider `parcelvigor` |
| `algorithms/compute_ndvi.py` | Runs `pipeline.run()` with Processing feedback and cancellation |
| `algorithms/vigor_drop.py` | Calls `vigor_drop()` and writes a styled polygon layer |
| `gui/dock_widget.py` + `.ui` | The panel: inputs, results table, chart, log |
| `gui/timeseries_chart.py` | NDVI time series drawn with `QPainter` |
| `connections.py` | Turns a saved QGIS PostgreSQL connection into a libpq string |
| `dependencies.py` | Checks third-party modules and explains how to install them |
| `compat.py` | The few API differences between QGIS 3.34 and 4.x |

Design points:

- **No database password in the plugin.** The user picks one of the PostgreSQL
  connections saved in QGIS. Credentials stored there, including those in the
  QGIS authentication database, are expanded only at the moment the libpq
  string is built, and the string is never logged.
- **Nothing blocks the interface.** The dock panel runs the `vigor_drop`
  algorithm through `QgsProcessingAlgRunnerTask` and reads time series through
  `QgsTask.fromFunction`; results come back in the main thread through the
  task signals.
- **The dock panel goes through the Processing algorithm**, so the panel, the
  Processing toolbox, the graphical modeler and `qgis_process` all produce the
  same layer.
- **Graceful degradation.** Without a saved connection the panel explains what
  to do instead of failing. Without rasterio or pystac-client, only the NDVI
  computation is unavailable; drop detection only needs psycopg.
- **Qt5 and Qt6.** All Qt imports go through `qgis.PyQt` and use fully
  qualified enums, so the same code runs on QGIS 3.34 (Qt5) and QGIS 4 (Qt6).

### Packaging

`scripts/build_plugin.py` copies the plugin, adds a copy of the `parcelvigor`
package and its SQL scripts under `vendor/`, compiles the translations and
writes `dist/qparcelvigor-<version>.zip`. Compiled libraries (psycopg,
rasterio, numpy) are not vendored: a plugin ZIP is platform-independent and
must not ship binaries. They come from the QGIS Python environment.
