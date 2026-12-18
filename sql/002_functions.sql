-- SPDX-License-Identifier: GPL-2.0-or-later
--
-- 002_functions.sql: functions called by users and by the pipeline.
--
--   refresh_management_units()  rebuilds the geometry of stale units
--   season_ndvi(year, ...)      seasonal NDVI per parcel
--   flag_forest_parcels(...)    sets parcels.is_forest from a forest layer
--
-- Every function is declared with SET search_path FROM CURRENT. The value is
-- captured when init-db creates the function (our schema, then public), so
-- unqualified table names keep resolving to the right schema whatever the
-- caller's own search_path is.

CREATE OR REPLACE FUNCTION refresh_management_units()
RETURNS integer
LANGUAGE plpgsql
SET search_path FROM CURRENT
AS $$
DECLARE
    refreshed integer;
BEGIN
    -- A unit whose parcels were all deleted or moved to another section is
    -- removed rather than kept with an empty geometry.
    DELETE FROM management_units AS u
    WHERE u.is_stale
      AND NOT EXISTS (
          SELECT 1 FROM parcels AS p
          WHERE p.commune_code = u.commune_code AND p.section_code = u.section_code
      );

    UPDATE management_units AS u
    SET geom = merged.geom,
        is_stale = false,
        refreshed_at = now()
    FROM (
        -- ST_UnaryUnion dissolves the shared boundaries between neighbouring
        -- parcels. It can return slivers as lines or points, hence the
        -- extraction of the polygonal part before ST_Multi.
        SELECT p.commune_code,
               p.section_code,
               ST_Multi(ST_CollectionExtract(ST_UnaryUnion(ST_Collect(p.geom)), 3)) AS geom
        FROM parcels AS p
        JOIN management_units AS m
          ON m.commune_code = p.commune_code
         AND m.section_code = p.section_code
         AND m.is_stale
        GROUP BY p.commune_code, p.section_code
    ) AS merged
    WHERE u.commune_code = merged.commune_code
      AND u.section_code = merged.section_code;

    GET DIAGNOSTICS refreshed = ROW_COUNT;
    RETURN refreshed;
END;
$$;

COMMENT ON FUNCTION refresh_management_units() IS
'Rebuilds the geometry of every stale management unit as the union of its parcels, '
'clears is_stale and removes units left without parcels. Returns the number of units rebuilt.';


CREATE OR REPLACE FUNCTION season_ndvi(
    year integer,
    start_month integer DEFAULT 4,
    end_month integer DEFAULT 9,
    -- double precision rather than real: client libraries send Python and
    -- JavaScript floats as double, which PostgreSQL will not narrow implicitly.
    min_valid_ratio double precision DEFAULT 0.5
)
RETURNS TABLE (parcel_id bigint, ndvi_season double precision, n_observations integer)
LANGUAGE plpgsql
STABLE
SET search_path FROM CURRENT
AS $$
BEGIN
    IF start_month NOT BETWEEN 1 AND 12
       OR end_month NOT BETWEEN 1 AND 12
       OR start_month > end_month THEN
        RAISE EXCEPTION
            'season_ndvi: expected 1 <= start_month <= end_month <= 12, got % and %',
            start_month, end_month
            USING HINT = 'Seasons that cross the new year are not supported.';
    END IF;

    -- The median of the per-scene medians resists the occasional hazy scene
    -- that slips through the cloud mask better than a mean would.
    RETURN QUERY
    SELECT o.parcel_id,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY o.ndvi_median),
           count(*)::integer
    FROM ndvi_observations AS o
    JOIN scenes AS s ON s.scene_id = o.scene_id
    WHERE o.valid_pixel_ratio >= season_ndvi.min_valid_ratio
      AND o.ndvi_median IS NOT NULL
      AND s.acquired_on >= make_date(season_ndvi.year, season_ndvi.start_month, 1)
      AND s.acquired_on < make_date(season_ndvi.year, season_ndvi.end_month, 1)
                          + interval '1 month'
    GROUP BY o.parcel_id;
END;
$$;

COMMENT ON FUNCTION season_ndvi(integer, integer, integer, double precision) IS
'Seasonal NDVI per parcel: median of ndvi_median over the scenes acquired between the first day '
'of start_month and the last day of end_month of the given year, counting only observations whose '
'valid_pixel_ratio is at least min_valid_ratio (0.5 by default).';


CREATE OR REPLACE FUNCTION flag_forest_parcels(
    forest_table regclass,
    geom_column name DEFAULT 'geom',
    min_share double precision DEFAULT 0.5
)
RETURNS integer
LANGUAGE plpgsql
SET search_path FROM CURRENT
AS $$
DECLARE
    forest_count integer;
BEGIN
    IF min_share <= 0 OR min_share > 1 THEN
        RAISE EXCEPTION 'flag_forest_parcels: min_share must be in (0, 1], got %', min_share;
    END IF;

    -- format(): %I quotes the column name, and a regclass prints as an
    -- already-quoted, schema-qualified table name. The forest layer is
    -- reprojected on the fly so it can be stored in any CRS.
    EXECUTE format($sql$
        WITH cover AS (
            SELECT p.id,
                   sum(ST_Area(ST_Intersection(p.geom, ST_Transform(f.%1$I, 2154)))) AS forest_m2
            FROM parcels AS p
            JOIN %2$s AS f ON ST_Intersects(p.geom, ST_Transform(f.%1$I, 2154))
            GROUP BY p.id
        ),
        share AS (
            SELECT p.id,
                   coalesce(c.forest_m2 / NULLIF(p.area_m2::double precision, 0), 0) >= $1
                       AS is_forest
            FROM parcels AS p
            LEFT JOIN cover AS c ON c.id = p.id
        )
        UPDATE parcels AS p
        SET is_forest = share.is_forest
        FROM share
        WHERE p.id = share.id
          AND p.is_forest IS DISTINCT FROM share.is_forest
    $sql$, geom_column, forest_table)
    USING min_share;

    SELECT count(*) INTO forest_count FROM parcels WHERE is_forest;
    RETURN forest_count;
END;
$$;

COMMENT ON FUNCTION flag_forest_parcels(regclass, name, double precision) IS
'Sets parcels.is_forest to true when at least min_share of the parcel area is covered by the '
'polygons of forest_table (for example IGN BD Foret), false otherwise. Returns the number of '
'forest parcels after the update.';
