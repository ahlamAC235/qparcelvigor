# QParcelVigor

How does the vegetation vigour of each cadastral parcel change from one season
to the next, and which parcels show a marked drop? QParcelVigor answers that
with Sentinel-2 NDVI, a PostGIS database and a QGIS plugin.

> Work in progress: the database layer is in place, the pipeline and the
> plugin follow.

## Quick start: database

Requirements: Docker with the compose plugin.

```bash
cp .env.example .env            # then change POSTGRES_PASSWORD and PV_DB_DSN
docker compose --env-file .env -f docker/docker-compose.yml up -d --wait
```

The database listens on `localhost:5434`. Run the schema tests with:

```bash
python -m pip install -e ".[dev]"
pytest tests/integration
```

The tables, triggers and views are described in
[docs/database_schema.md](docs/database_schema.md).

## Licence

GPL-2.0-or-later. See [LICENSE](LICENSE).
