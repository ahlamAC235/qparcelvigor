-- SPDX-License-Identifier: GPL-2.0-or-later
--
-- 001_schema.sql: tables of the QParcelVigor schema.
--
-- Cadastral parcels, the management units derived from them (one per
-- cadastral section), the Sentinel-2 scenes that were processed and one NDVI
-- observation per parcel and scene.
--
-- These scripts are applied by `parcelvigor init-db`, which creates the
-- target schema and puts it first on the search_path inside the same
-- transaction. Object names are therefore left unqualified, so the same files
-- can build a schema with any name. Every statement can be run again safely.

-- PostGIS goes to public explicitly: without WITH SCHEMA it would land in the
-- first schema of the search_path, which is ours.
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS parcels (
    id           bigserial PRIMARY KEY,
    source_id    text        NOT NULL UNIQUE,
    commune_code char(5)     NOT NULL,
    section_code text        NOT NULL,
    is_forest    boolean     NOT NULL DEFAULT false,
    area_m2      numeric(14, 2),
    -- A plain geometry column guarded by CHECK constraints, rather than the
    -- typmod geometry(MultiPolygon, 2154). PostgreSQL coerces incoming values
    -- to the column type before BEFORE triggers run, so a typmod would refuse
    -- a WGS84 polygon before the trigger could reproject it. CHECK
    -- constraints are evaluated after the trigger. The enforce_* names are
    -- the ones PostGIS reads to fill geometry_columns, so QGIS still sees a
    -- MultiPolygon layer in EPSG:2154.
    geom         geometry    NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT enforce_srid_geom CHECK (ST_SRID(geom) = 2154),
    CONSTRAINT enforce_geotype_geom CHECK (GeometryType(geom) = 'MULTIPOLYGON'),
    -- INSEE commune codes: two digits or 2A/2B for Corsica, then three digits.
    CONSTRAINT parcels_commune_code_format
        CHECK (commune_code ~ '^([0-9]{2}|2[AB])[0-9]{3}$')
);

CREATE INDEX IF NOT EXISTS parcels_geom_idx ON parcels USING gist (geom);
CREATE INDEX IF NOT EXISTS parcels_section_idx ON parcels (commune_code, section_code);

CREATE TABLE IF NOT EXISTS management_units (
    id           bigserial PRIMARY KEY,
    commune_code char(5)     NOT NULL,
    section_code text        NOT NULL,
    -- NULL until refresh_management_units() has run for the first time.
    geom         geometry(MultiPolygon, 2154),
    is_stale     boolean     NOT NULL DEFAULT true,
    refreshed_at timestamptz,
    CONSTRAINT management_units_section_key UNIQUE (commune_code, section_code)
);

CREATE INDEX IF NOT EXISTS management_units_geom_idx ON management_units USING gist (geom);

CREATE TABLE IF NOT EXISTS scenes (
    scene_id    text PRIMARY KEY,
    acquired_on date NOT NULL,
    -- Scene-level cloud cover in percent, as published by the catalogue.
    cloud_cover numeric(5, 2) CHECK (cloud_cover BETWEEN 0 AND 100),
    item_url    text
);

CREATE INDEX IF NOT EXISTS scenes_acquired_on_idx ON scenes (acquired_on);

CREATE TABLE IF NOT EXISTS ndvi_observations (
    parcel_id         bigint NOT NULL REFERENCES parcels (id) ON DELETE CASCADE,
    scene_id          text   NOT NULL REFERENCES scenes (scene_id) ON DELETE CASCADE,
    -- NDVI is dimensionless, in [-1, 1].
    ndvi_mean         double precision,
    ndvi_median       double precision,
    ndvi_std          double precision,
    -- Share of the parcel's pixels that were cloud-free and had data.
    valid_pixel_ratio real    NOT NULL CHECK (valid_pixel_ratio BETWEEN 0 AND 1),
    -- Pixels whose centre falls inside the parcel, valid or not.
    n_pixels          integer NOT NULL CHECK (n_pixels > 0),
    PRIMARY KEY (parcel_id, scene_id)
);

-- The primary key already starts with parcel_id; this index stays narrow so
-- the per-parcel time series read by the plugin does not depend on the key
-- column order if the key ever changes.
CREATE INDEX IF NOT EXISTS ndvi_observations_parcel_idx ON ndvi_observations (parcel_id);
-- Needed by the ON DELETE CASCADE from scenes, which would otherwise scan.
CREATE INDEX IF NOT EXISTS ndvi_observations_scene_idx ON ndvi_observations (scene_id);
