# Developer guide

## Repository layout

```text
sql/                    schema scripts, applied in order by init-db
src/parcelvigor/        pipeline package and CLI (no QGIS import)
plugin/qparcelvigor/    QGIS plugin
  algorithms/           Processing algorithms
  gui/                  dock panel (.ui + Python) and chart
  i18n/                 Qt Linguist sources (.ts)
  resources/            icon and layer style
tests/
  unit/                 no network, no database
  integration/          need PV_TEST_DSN (PostGIS)
  plugin/               need a QGIS Python environment (and PV_TEST_DSN)
  data/                 small fixtures (< 1 MB in total)
scripts/                build, translation and test helpers
docker/                 local PostGIS
docs/                   documentation
```

## Set up

```bash
git clone https://github.com/ahlamAC235/qparcelvigor
cd qparcelvigor
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
pre-commit install

cp .env.example .env                               # choose a password
docker compose --env-file .env -f docker/docker-compose.yml up -d --wait
```

`.env` also defines `PV_TEST_DSN`, the database used by the tests. Each test
works in its own temporary schema (`pvtest_<random>`), dropped at the end, so
the tests can share a database with real data without touching it.

## Run the tests

```bash
pytest tests/unit                        # seconds, no network, no database
pytest tests/unit tests/integration      # needs PV_TEST_DSN
pytest --cov --cov-branch                # with coverage (80 % minimum in CI)
```

Integration tests are skipped, not failed, when `PV_TEST_DSN` is not set.
No test reaches the network: STAC responses are recorded in
`tests/data/earth_search_items.json`, and imagery is generated on the fly by
`tests/synthetic.py` as small GeoTIFFs with known values.

### Plugin tests

They run with the Python interpreter of QGIS, which already provides `qgis`
and PyQt, plus the packages listed below.

**Linux, with Docker** (what CI does):

```bash
docker run --rm -it --network host -v "$PWD:/src" -w /src \
  -e QT_QPA_PLATFORM=offscreen -e PIP_BREAK_SYSTEM_PACKAGES=1 \
  -e PV_TEST_DSN="postgresql://parcelvigor:<password>@localhost:5434/parcelvigor" \
  qgis/qgis:3.34 bash -c '
    python3 -m pip install --user "psycopg[binary]" rasterio pystac-client pytest pytest-cov &&
    python3 -m pip install --user --no-deps -e . &&
    python3 -m pytest tests/plugin'
```

**Windows, with an installed QGIS**: install the extra packages once in a
separate folder, then use the launcher, which sets up the QGIS environment:

```bat
"C:\Program Files\QGIS 4.0.0\bin\python-qgis.bat" -m pip install ^
    --target "%USERPROFILE%\.venvs\qgis4-plugin-deps" pytest pytest-cov rasterio pystac-client
scripts\run_plugin_tests.bat
```

Set `QGIS_ROOT` and `PV_PLUGIN_DEPS` if your paths differ. Do not let numpy
land in that folder: QGIS ships its own, and two copies conflict. If pip
installed one, delete `numpy*` from the folder.

### Try the plugin in QGIS

Point QGIS at the working copy instead of copying files around: add the
absolute path of `plugin/` to the `QGIS_PLUGINPATH` environment variable
(*Settings › Options › System › Environment*), restart QGIS and enable
*QParcelVigor*. With the package installed in editable mode in the QGIS
Python environment, edits to `src/parcelvigor` are picked up too. The
*Plugin Reloader* plugin saves restarts.

## Code conventions

- **Style**: `ruff check` and `ruff format` (configured in `pyproject.toml`),
  enforced by pre-commit and CI. Line length 99.
- **Docstrings**: Google style, on every public module, class and function.
  Comments explain why, not what.
- **Licence header**: every source file starts with
  `# SPDX-License-Identifier: GPL-2.0-or-later` (or `--` in SQL).
- **SQL from Python**: identifiers through `psycopg.sql.Identifier`, values as
  parameters. Never format SQL strings.
- **SQL scripts** must be idempotent (`IF NOT EXISTS`, `CREATE OR REPLACE`)
  because `init-db` is also the upgrade path. A new function must set
  `SET search_path FROM CURRENT` and have a `COMMENT`.
- **Coordinates**: distances and areas are computed in EPSG:2154 (Lambert-93),
  never in degrees.
- **Secrets**: none in the repository, in logs or in error messages. The
  plugin takes credentials only from the QGIS connection settings.
- **The pipeline does not import QGIS.** Anything QGIS-specific goes in
  `plugin/`.
- **Qt5 and Qt6**: import from `qgis.PyQt`, use fully qualified enums
  (`Qt.AlignmentFlag.AlignLeft`), and put any remaining version difference in
  `plugin/qparcelvigor/compat.py`.

## Common tasks

### Change the database schema

1. Edit the right script in `sql/` (or add `005_<topic>.sql`), keeping it
   idempotent. For a column added to an existing table, use
   `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`.
2. Add a test in `tests/integration/test_schema.py` or `test_triggers.py`.
3. Update [database_schema.md](database_schema.md).

### Add a Processing algorithm

1. Create `plugin/qparcelvigor/algorithms/<name>.py` with a class derived
   from `ParcelVigorAlgorithm` (`algorithms/base.py`). It inherits the group,
   the icon, the help link and the connection and schema parameters
   (`add_database_parameters`).
2. Implement `name`, `displayName`, `shortHelpString`, `initAlgorithm`,
   `processAlgorithm` and `createInstance`. Wrap user-facing strings in
   `self.tr()`. Keep the logic in `parcelvigor`; the algorithm only maps
   parameters and results.
3. Call `self.require(...)` first with the modules it needs, so a missing
   package gives an install hint rather than a traceback.
4. Return it from `ParcelVigorProvider.loadAlgorithms`.
5. Add its parameters to `tests/plugin/test_provider.py` and a run to
   `tests/plugin/test_algorithms.py`.
6. Update the translations (below).

### Update the translations

```bash
python scripts/update_translations.py
```

collects every `tr()` string and every string of the `.ui` forms into
`plugin/qparcelvigor/i18n/qparcelvigor_{en,fr}.ts`. Translations already done
are kept; new strings are marked unfinished. Translate them in Qt Linguist or
in a text editor (each `<translation type="unfinished">` needs a text and the
`type` attribute removed). `tests/unit/test_translations.py` fails while a
file is out of date, a string is untranslated, a `{placeholder}` is missing
from a translation or two controls of the panel share a keyboard shortcut.

Mark strings that must not be translated in the `.ui` file with
`notr="true"`.

To add a language, add its code to `LANGUAGES` in the script and run it.

The `.ts` files are compiled to `.qm` by the build script. That needs
`lrelease` from the Qt Linguist tools: `qt6-l10n-tools` on Debian and Ubuntu
(`/usr/lib/qt6/bin/lrelease`), or `pyside6-lrelease` from
`pip install pyside6-essentials`. Set `LRELEASE` to its path if it is not on
the `PATH`. CI installs it, so a contributor without it can still build with
`--skip-translations`.

### Build the plugin ZIP

```bash
python scripts/build_plugin.py                       # dist/qparcelvigor-<version>.zip
python scripts/build_plugin.py --skip-translations   # without lrelease
```

The script checks that the versions in `pyproject.toml`, `metadata.txt` and
`parcelvigor/__init__.py` agree, vendors the `parcelvigor` package and its
SQL scripts under `vendor/`, adds the licence and the compiled translations,
and leaves out caches and hidden files (plugins.qgis.org refuses them).

## Release

1. Update the version in `pyproject.toml`, `src/parcelvigor/__init__.py` and
   `plugin/qparcelvigor/metadata.txt` (including its `changelog` line), and
   move the *Unreleased* entries of `CHANGELOG.md` under the new version.
2. Commit (`chore(release): 0.2.0`), push and wait for CI to pass on `main`.
3. Tag and push the tag:

   ```bash
   git tag -a v0.2.0 -m "QParcelVigor 0.2.0"
   git push origin v0.2.0
   ```

   The *Release* workflow runs the whole CI again, builds the ZIP (failing if
   the tag and the version differ) and publishes a GitHub release with the ZIP
   and the CHANGELOG section as notes.
4. Upload the ZIP to the QGIS plugin repository: sign in on
   <https://plugins.qgis.org> with an OSGeo ID, then *Plugins › Upload a
   plugin* (the first time) or *Add version* on the plugin page. New plugins
   and new versions are reviewed by the QGIS team before they are listed.

## Commit messages

`type(scope): summary`, in the imperative, lower case, no final full stop:

```text
feat(plugin): add a button to export the drops as CSV
fix(sql): keep parcels without observations in v_vigor_change
docs(user-guide): explain the cloud cover filter
```

Types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`,
`chore`. Scopes follow the layout: `sql`, `db`, `cadastre`, `stac`, `ndvi`,
`zonal`, `pipeline`, `cli`, `report`, `plugin`, `i18n`, ...
