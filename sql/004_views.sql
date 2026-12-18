-- SPDX-License-Identifier: GPL-2.0-or-later
--
-- 004_views.sql: season-to-season comparison of NDVI.
--
--   v_season_ndvi      seasonal NDVI per parcel, for every year with scenes
--   v_vigor_change     year N against year N-1, for every parcel
--   vigor_drop(...)    parcels whose relative drop exceeds a threshold
--   v_vigor_drop       vigor_drop() with its default threshold of 15 %
--
-- The season is April to September, the default of season_ndvi(). Call the
-- function directly for another window.

CREATE OR REPLACE VIEW v_season_ndvi AS
SELECT years.year,
       season.parcel_id,
       season.ndvi_season,
       season.n_observations
FROM (
    SELECT DISTINCT extract(year FROM acquired_on)::integer AS year FROM scenes
) AS years
CROSS JOIN LATERAL season_ndvi(years.year) AS season;

COMMENT ON VIEW v_season_ndvi IS
'Seasonal NDVI (April to September) per parcel and year, from season_ndvi().';


CREATE OR REPLACE VIEW v_vigor_change AS
WITH seasons AS (
    SELECT year, parcel_id, ndvi_season FROM v_season_ndvi
)
SELECT p.id AS parcel_id,
       p.source_id,
       p.commune_code,
       p.section_code,
       p.is_forest,
       p.area_m2,
       current_season.year,
       current_season.ndvi_season,
       previous_season.ndvi_season AS ndvi_previous,
       current_season.ndvi_season - previous_season.ndvi_season AS ndvi_change,
       -- A relative change is meaningless against a zero or negative NDVI
       -- (water, bare soil), so it is left NULL there.
       CASE
           WHEN previous_season.ndvi_season > 0 THEN
               100.0 * (current_season.ndvi_season - previous_season.ndvi_season)
                     / previous_season.ndvi_season
       END AS ndvi_change_pct,
       -- The cast gives the view a typed geometry column, so QGIS can add it
       -- as a MultiPolygon layer in EPSG:2154 without guessing.
       p.geom::geometry(MultiPolygon, 2154) AS geom
FROM seasons AS current_season
JOIN seasons AS previous_season
  ON previous_season.parcel_id = current_season.parcel_id
 AND previous_season.year = current_season.year - 1
JOIN parcels AS p ON p.id = current_season.parcel_id;

COMMENT ON VIEW v_vigor_change IS
'Seasonal NDVI of each parcel for year N and N-1, with the absolute change and the relative '
'change in percent of year N-1.';


CREATE OR REPLACE FUNCTION vigor_drop(
    threshold_percent double precision DEFAULT 15,
    reference_year integer DEFAULT NULL
)
RETURNS SETOF v_vigor_change
LANGUAGE plpgsql
STABLE
SET search_path FROM CURRENT
AS $$
BEGIN
    IF threshold_percent <= 0 OR threshold_percent > 100 THEN
        RAISE EXCEPTION 'vigor_drop: threshold_percent must be in (0, 100], got %',
            threshold_percent;
    END IF;

    RETURN QUERY
    SELECT *
    FROM v_vigor_change AS c
    WHERE c.ndvi_change_pct < -vigor_drop.threshold_percent
      AND (vigor_drop.reference_year IS NULL OR c.year = vigor_drop.reference_year)
    ORDER BY c.ndvi_change_pct, c.parcel_id;
END;
$$;

COMMENT ON FUNCTION vigor_drop(double precision, integer) IS
'Rows of v_vigor_change whose seasonal NDVI fell by more than threshold_percent percent compared '
'with the previous year, optionally restricted to one reference year, largest drops first.';


CREATE OR REPLACE VIEW v_vigor_drop AS
SELECT * FROM vigor_drop();

COMMENT ON VIEW v_vigor_drop IS
'Parcels whose seasonal NDVI fell by more than 15 % from one year to the next. '
'Call vigor_drop(threshold_percent, reference_year) for another threshold.';
