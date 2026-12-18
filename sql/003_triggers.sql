-- SPDX-License-Identifier: GPL-2.0-or-later
--
-- 003_triggers.sql: geometry hygiene and management unit bookkeeping.
--
-- Every parcel geometry is normalised on the way in: Lambert-93
-- (EPSG:2154), repaired, polygonal, multi. Doing it in the database rather
-- than in the loader means a parcel edited by hand in QGIS gets exactly the
-- same treatment as one loaded by the CLI.
--
-- Any change to a parcel marks its management unit as stale. The unit
-- geometry itself is rebuilt later, in bulk, by refresh_management_units():
-- recomputing a union for every row of a bulk load would be quadratic.

CREATE OR REPLACE FUNCTION parcels_prepare_geometry()
RETURNS trigger
LANGUAGE plpgsql
SET search_path FROM CURRENT
AS $$
DECLARE
    polygonal geometry;
BEGIN
    IF NEW.geom IS NULL THEN
        -- Leave the NOT NULL constraint to report the problem.
        RETURN NEW;
    END IF;

    IF ST_SRID(NEW.geom) = 0 THEN
        RAISE EXCEPTION 'parcel %: geometry has no SRID', NEW.source_id
            USING HINT = 'Set it with ST_SetSRID(geom, <epsg>) before inserting; '
                         'GeoJSON from data.gouv.fr is EPSG:4326.';
    END IF;

    -- Areas and distances are computed in Lambert-93, the official
    -- projection for metropolitan France.
    IF ST_SRID(NEW.geom) <> 2154 THEN
        NEW.geom := ST_Transform(NEW.geom, 2154);
    END IF;

    -- Cadastral polygons regularly arrive self-intersecting or with
    -- duplicated rings. ST_MakeValid can return a collection mixing polygons
    -- with the lines and points left over from the repair; only the polygons
    -- are kept.
    polygonal := ST_CollectionExtract(ST_MakeValid(NEW.geom), 3);

    IF polygonal IS NULL OR ST_IsEmpty(polygonal) THEN
        RAISE EXCEPTION 'parcel %: geometry has no polygonal part after repair', NEW.source_id
            USING HINT = 'Check that the source geometry is a polygon with a non-zero area.';
    END IF;

    NEW.geom := ST_Multi(polygonal);
    -- Planimetric area in Lambert-93. The projection is conformal, not
    -- equal-area, but the scale error stays within about 0.1 % over France.
    NEW.area_m2 := round(ST_Area(NEW.geom)::numeric, 2);
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

COMMENT ON FUNCTION parcels_prepare_geometry() IS
'BEFORE trigger on parcels: reprojects to EPSG:2154, repairs the geometry, keeps its polygonal '
'part as a MultiPolygon, rejects empty results and missing SRIDs, and sets area_m2 and updated_at.';


CREATE OR REPLACE FUNCTION mark_management_unit_stale(unit_commune_code char(5), unit_section_code text)
RETURNS void
LANGUAGE sql
SET search_path FROM CURRENT
AS $$
    INSERT INTO management_units (commune_code, section_code, is_stale)
    VALUES (unit_commune_code, unit_section_code, true)
    ON CONFLICT (commune_code, section_code) DO UPDATE SET is_stale = true;
$$;

COMMENT ON FUNCTION mark_management_unit_stale(char, text) IS
'Marks the management unit of a cadastral section as stale, creating the unit if it does not exist yet.';


CREATE OR REPLACE FUNCTION parcels_flag_management_unit()
RETURNS trigger
LANGUAGE plpgsql
SET search_path FROM CURRENT
AS $$
BEGIN
    -- On UPDATE both units are flagged: a parcel moved to another section
    -- changes the outline of the section it left as well.
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM mark_management_unit_stale(OLD.commune_code, OLD.section_code);
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM mark_management_unit_stale(NEW.commune_code, NEW.section_code);
    END IF;
    RETURN NULL;
END;
$$;

COMMENT ON FUNCTION parcels_flag_management_unit() IS
'AFTER trigger on parcels: marks the management unit of the old and new section as stale.';


CREATE OR REPLACE TRIGGER parcels_prepare_geometry
BEFORE INSERT OR UPDATE OF geom ON parcels
FOR EACH ROW EXECUTE FUNCTION parcels_prepare_geometry();

CREATE OR REPLACE TRIGGER parcels_flag_management_unit
AFTER INSERT OR UPDATE OR DELETE ON parcels
FOR EACH ROW EXECUTE FUNCTION parcels_flag_management_unit();
