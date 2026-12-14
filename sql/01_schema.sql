-- 在独立数据库内初始化。所有长度和面积计算统一使用 WGS 84 / UTM 50N。
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgrouting;
CREATE SCHEMA flood;
SET search_path=flood,public;

CREATE FUNCTION xy(lon float8,lat float8) RETURNS geometry LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT ST_Transform(ST_SetSRID(ST_Point(lon,lat),4326),32650) $$;
CREATE FUNCTION geo(g geometry) RETURNS jsonb LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT ST_AsGeoJSON(ST_Transform(g,4326),7)::jsonb $$;
CREATE FUNCTION coords(g geometry) RETURNS jsonb LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT geo(g)->'coordinates' $$;

CREATE TABLE study_area(
 id smallint PRIMARY KEY CHECK(id=1), name text NOT NULL, geom geometry(Polygon,32650) NOT NULL CHECK(ST_IsValid(geom))
);
CREATE TABLE backdrop(
 osm_key text PRIMARY KEY, name text NOT NULL, kind text NOT NULL,
 geom geometry(Geometry,32650) NOT NULL CHECK(ST_IsValid(geom))
);
CREATE TABLE poi(
 osm_key text PRIMARY KEY, name text NOT NULL, kind text NOT NULL, geom geometry(Point,32650) NOT NULL
);
CREATE TABLE vertex(id bigint PRIMARY KEY, geom geometry(Point,32650) NOT NULL);
CREATE TABLE edge(
 id serial PRIMARY KEY, way_id bigint NOT NULL, source bigint NOT NULL REFERENCES vertex, target bigint NOT NULL REFERENCES vertex,
 name text NOT NULL, kind text NOT NULL, geom geometry(LineString,32650) NOT NULL,
 cost float8 GENERATED ALWAYS AS(ST_Length(geom)) STORED,
 CHECK(source<>target AND ST_Length(geom)>0), UNIQUE(source,target)
);
CREATE TABLE shelter(
 id serial PRIMARY KEY, name varchar(32) UNIQUE NOT NULL CHECK(length(trim(name))>0),
 vertex_id bigint NOT NULL UNIQUE REFERENCES vertex, capacity integer NOT NULL CHECK(capacity BETWEEN 1 AND 100000),
 occupied integer NOT NULL CHECK(occupied BETWEEN 0 AND capacity), enabled boolean NOT NULL DEFAULT true,
 revision integer NOT NULL DEFAULT 1 CHECK(revision>0)
);
CREATE TABLE change_log(
 id bigserial PRIMARY KEY, changed_at timestamptz NOT NULL DEFAULT now(), action text NOT NULL,
 before_row jsonb, after_row jsonb
);
CREATE FUNCTION audit_shelter() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO change_log(action,before_row,after_row) VALUES(TG_OP,to_jsonb(OLD),to_jsonb(NEW));
 RETURN NULL;
END $$;
CREATE TABLE scenario(
 id smallint PRIMARY KEY, name text UNIQUE NOT NULL, factor numeric(4,2) NOT NULL CHECK(factor>0)
);
CREATE TABLE hydrograph(
 minute smallint PRIMARY KEY CHECK(minute BETWEEN 0 AND 180), factor numeric(4,2) NOT NULL CHECK(factor BETWEEN 0 AND 1)
);
CREATE TABLE site(
 id serial PRIMARY KEY,name text UNIQUE NOT NULL,peak_cm smallint NOT NULL CHECK(peak_cm>0),
 radius_x smallint NOT NULL CHECK(radius_x>0),radius_y smallint NOT NULL CHECK(radius_y>0),
 angle smallint NOT NULL,geom geometry(Point,32650) NOT NULL
);
CREATE TABLE inundation(
 scenario_id smallint REFERENCES scenario, minute smallint REFERENCES hydrograph, site_id integer REFERENCES site,
 depth_cm smallint NOT NULL CHECK(depth_cm>0),geom geometry(MultiPolygon,32650) NOT NULL,
 PRIMARY KEY(scenario_id,minute,site_id), CHECK(ST_IsValid(geom) AND NOT ST_IsEmpty(geom))
);
CREATE TABLE demand(
 id serial PRIMARY KEY, people smallint NOT NULL CHECK(people>=0), geom geometry(Point,32650) NOT NULL
);
CREATE INDEX backdrop_gix ON backdrop USING gist(geom);
CREATE INDEX poi_gix ON poi USING gist(geom);
CREATE INDEX vertex_gix ON vertex USING gist(geom);
CREATE INDEX edge_gix ON edge USING gist(geom);
CREATE INDEX site_gix ON site USING gist(geom);
CREATE INDEX flood_gix ON inundation USING gist(geom);
CREATE INDEX demand_gix ON demand USING gist(geom);
CREATE INDEX edge_target ON edge(target);
CREATE INDEX edge_way ON edge(way_id);
CREATE INDEX flood_site ON inundation(site_id);
