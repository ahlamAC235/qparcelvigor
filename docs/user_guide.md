# User guide

This guide takes one commune from an empty database to a map of the parcels
whose vegetation declined. The example is Barbizon (INSEE code 77022), at the
edge of the Fontainebleau forest; replace the code with your own commune.

You need:

- PostgreSQL 14 or later with PostGIS 3 (tested with PostgreSQL 16 and
  PostGIS 3.4). Docker can provide one, see below.
- Python 3.10 or later for the command-line tool.
- QGIS 3.34 or later (QGIS 4 included) for the plugin.
- Internet access to download the cadastre and to read Sentinel-2 imagery.

No account or API key is needed: every data source is open.

## 1. Install the command-line tool

```bash
python -m pip install "parcelvigor @ git+https://github.com/ahlamAC235/qparcelvigor"
parcelvigor --version
```

Using a virtual environment is a good idea. On Windows, if the `parcelvigor`
command is not found, `python -m parcelvigor` works the same way.

## 2. Prepare the database

### With Docker

From a clone of the repository:

```bash
cp .env.example .env      # then choose a password in POSTGRES_PASSWORD and PV_DB_DSN
docker compose --env-file .env -f docker/docker-compose.yml up -d --wait
```

The database listens on `localhost:5434` (change `PV_DB_PORT` in `.env` if
that port is taken).

### With an existing PostgreSQL server

Create a database and make sure the role you connect with may create schemas,
and that PostGIS is installed (`CREATE EXTENSION postgis` needs to have been
run, or the role needs the right to run it).

### Settings

The tool reads its settings from environment variables, or from a dotenv file
passed with `--env-file`. Process variables take precedence over the file.

| Variable | Default | Meaning |
|----------|---------|---------|
| `PV_DB_DSN` | *(required)* | libpq connection string or URL |
| `PV_DB_SCHEMA` | `parcelvigor` | schema holding the tables |
| `PV_MAX_CLOUD` | `40` | maximum cloud cover of a scene, in percent |
| `PV_STAC_URL` | Earth Search v1 | STAC API to search |
| `PV_STAC_COLLECTION` | `sentinel-2-l2a` | collection to search |
| `PV_BATCH_SIZE` | `500` | rows per database batch |
| `PV_HTTP_RETRIES` | `3` | retries of a failed STAC search |
| `PV_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

Keep the password out of shell history and scripts: put it in `.env` (which
git ignores) or in a [libpq password file](https://www.postgresql.org/docs/current/libpq-pgpass.html).

Create the schema:

```bash
parcelvigor --env-file .env init-db
```

Running it again later is safe, and is how you upgrade the schema after
installing a new version.

## 3. Load the parcels

Download the parcels of the commune from the Etalab cadastre (see
[data_sources.md](data_sources.md) for the details and the licence):

```bash
mkdir -p data
curl -L -o data/cadastre-77022-parcelles.json.gz \
  https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/77/77022/cadastre-77022-parcelles.json.gz

parcelvigor --env-file .env load-parcels data/cadastre-77022-parcelles.json.gz --commune 77022
```

```text
12:02:41 INFO    Parcels of 77022: 2681 inserted, 0 updated, 0 rejected
```

Loading the same file again updates the parcels in place. A feature that is
not a valid parcel of the commune (wrong identifier, another commune, a line
instead of a polygon, a polygon that repairs to nothing) is rejected and the
reason is printed; the other features are loaded.

Then group the parcels by cadastral section:

```bash
parcelvigor --env-file .env refresh-units
```

### Optional: mark the forest parcels

If you have a forest layer in the same database, for example IGN BD Forêt
imported into a `bdforet.formation` table, flag the parcels it covers by at
least half of their area:

```bash
parcelvigor --env-file .env flag-forest --table bdforet.formation --min-share 0.5
```

The `is_forest` column then lets you set crop rotation aside (see
[limitations](limitations.md)).

## 4. Compute NDVI

The comparison works on growing seasons (April to September), so compute two
of them:

```bash
parcelvigor --env-file .env compute --start 2024-04-01 --end 2024-09-30 --max-cloud 20
parcelvigor --env-file .env compute --start 2025-04-01 --end 2025-09-30 --max-cloud 20
```

For each scene, the tool reads only the area around the parcels, so a commune
takes seconds per scene rather than minutes. On Barbizon, the 2025 season at
20 % maximum cloud cover gave 16 scenes. Interrupting with Ctrl+C keeps the
scenes already processed; running the same dates again updates them in place.

Check that both seasons have enough scenes: the same filter kept only 2 scenes
for the cloudy 2024 season, a fragile baseline. Raising `--max-cloud` to 40 for
that season brings more scenes in, and the per-pixel cloud mask takes care of
the rest. `SELECT * FROM parcelvigor.season_ndvi(2024)` shows how many
observations each seasonal value rests on.

`--max-cloud` filters on the cover of the whole tile, as given by the
catalogue. 20 to 40 is a reasonable range: lower keeps fewer but cleaner
scenes, higher keeps more scenes and relies on the per-pixel cloud mask.

## 5. Find the drops

```bash
parcelvigor --env-file .env report --year 2025 --threshold 15 --limit 5
```

```text
12:45:19 INFO    Showing the 5 largest drops of more than 15 % between 2024 and 2025
        Parcel  Section  NDVI N-1  NDVI N  Change %  Area m2
--------------  -------  --------  ------  --------  -------
77022000AK0031    000AK     0.602   0.326     -45.8     1855
770220000V0130    0000V     0.858   0.467     -45.5    61745
770220000V0053    0000V     0.814   0.447     -45.2     1020
770220000V0131    0000V     0.867   0.479     -44.8    31125
770220000V0054    0000V     0.868   0.486     -43.9    46999
```

`NDVI N-1` and `NDVI N` are the seasonal values: the median, over April to
September, of the parcel's per-scene median NDVI, keeping only the scenes
where at least half of the parcel was cloud-free. `Change %` is the change
relative to the previous year; a parcel is listed when it lost more than the
threshold.

`--format csv` writes CSV to standard output, for a spreadsheet:

```bash
parcelvigor --env-file .env report --year 2025 --format csv > drops-2025.csv
```

The same data is available in SQL, from any client:

```sql
SELECT * FROM parcelvigor.vigor_drop(15, 2025);     -- threshold, year
SELECT * FROM parcelvigor.v_vigor_change WHERE year = 2025;
SELECT * FROM parcelvigor.season_ndvi(2025);        -- one row per parcel
```

## 6. Use the QGIS plugin

### Install

Until the plugin is approved on the official repository, install it from the
ZIP attached to the [latest release](https://github.com/ahlamAC235/qparcelvigor/releases):
*Plugins › Manage and Install Plugins › Install from ZIP*. Once it is listed
there, search for *QParcelVigor* in the same dialog (tick *Show also
experimental plugins* in the settings tab while the plugin is experimental).

### Python packages

Detecting drops needs **psycopg 3**. Computing NDVI also needs **rasterio**
and **pystac-client**. QGIS 4 ships psycopg; the others must be added to the
Python environment of QGIS once:

- **Windows**: open the *OSGeo4W Shell* from the Start menu and run
  `python -m pip install --user "psycopg[binary]" rasterio pystac-client`
- **Linux**: `python3 -m pip install --user "psycopg[binary]" rasterio pystac-client`
  (add `--break-system-packages` on distributions that require it)
- **macOS**: from the QGIS Python console, `import sys; print(sys.executable)`
  gives the interpreter to call with `-m pip install --user ...`

Restart QGIS afterwards. If something is missing, the algorithms say which
package and give the command.

### Connect to the database

The plugin uses the PostgreSQL connections saved in QGIS: in the *Browser*
panel, right-click *PostgreSQL › New Connection...*, fill in the host, port
and database, and either store the user name and password or use an
authentication configuration. The plugin never asks for a password itself.

### Processing algorithms

In the *Processing Toolbox*, under *QParcelVigor - parcel vegetation vigor ›
Vegetation vigor*:

- **Compute NDVI for parcels** does what `parcelvigor compute` does. It runs in
  the background; *Cancel* keeps the scenes already processed.
- **Detect vigor drops** returns a polygon layer of the parcels that dropped
  more than the threshold, styled with a colour-blind-safe palette in four
  classes: 0 to -20 %, -20 to -30 %, -30 to -40 % and beyond -40 %.

Both work in the graphical modeler, in batch mode and with `qgis_process`.

### The dock panel

*Plugins › QParcelVigor › Parcel vigor panel*, or the toolbar button, opens a
panel that combines the two:

1. Choose the connection (*Refresh* reloads the list), the schema, the year
   and the threshold.
2. Press *Run*. The search runs in the background; the result layer is added
   to the map and the table lists the parcels, largest drops first. Click a
   column header to sort.
3. Select a row: the map zooms to the parcel and the chart shows its NDVI
   time series. Hover over a point to read the date and the value.

Every control has a keyboard shortcut: Alt+O (connection), Alt+E (refresh),
Alt+S (schema), Alt+Y (year), Alt+T (threshold), Alt+R (run), Alt+C (cancel).

The plugin is available in English and French and follows the QGIS language.

## Troubleshooting

| Message | What to do |
|---------|------------|
| `PV_DB_DSN is not set` | Pass `--env-file .env` or export the variable |
| `Cannot connect to PostgreSQL ...` | Check that the database runs and the DSN (host, port, password) |
| `... Has init-db been run?` | Run `parcelvigor init-db` with the same `--schema` |
| `No parcel found for ...; run load-parcels first.` | Load parcels first, or check `--commune` |
| `0 scenes found` | Widen the dates or raise `--max-cloud` |
| `Missing Python packages: ...` (QGIS) | Install them as shown above, then restart QGIS |
| No PostGIS connection (dock panel) | Create one in the Browser panel, then press *Refresh* |

Run with `--log-level DEBUG` for details, including the parcels that were too
small to measure.
