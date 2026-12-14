-- 维护推演点位。应用先在事务内串行化点位写入，重建受影响的 18 个时段面。
SET search_path=flood,public;
ALTER TABLE site ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK(revision>0);
ALTER TABLE change_log ADD COLUMN entity text NOT NULL DEFAULT 'shelter' CHECK(entity IN ('shelter','site'));
CREATE FUNCTION audit_site() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO change_log(action,before_row,after_row,entity)
 VALUES(TG_OP,to_jsonb(OLD)-'geom',to_jsonb(NEW)-'geom','site');
 RETURN NULL;
END $$;
CREATE TRIGGER site_audit AFTER INSERT OR UPDATE OR DELETE ON site FOR EACH ROW EXECUTE FUNCTION audit_site();

CREATE FUNCTION rebuild_site(chosen int) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 DELETE FROM inundation WHERE site_id=chosen;
WITH params AS (
 SELECT s.id sid,h.minute,p.*,round(s.factor*h.factor*p.peak_cm)::int dep,
 sqrt(s.factor*h.factor)::float8 scale FROM scenario s CROSS JOIN hydrograph h CROSS JOIN site p WHERE h.factor>0 AND p.id=chosen
), shapes AS (
 SELECT p.*,ST_MakePolygon(ST_AddPoint(ring,ST_StartPoint(ring))) g FROM params p
 CROSS JOIN LATERAL (
   SELECT ST_MakeLine(ST_Rotate(ST_Translate(p.geom,p.radius_x*cos(a)*r,p.radius_y*sin(a)*r),radians(p.angle),p.geom) ORDER BY a) ring
   FROM (SELECT a,p.scale*(1+0.16*sin(3*a+p.id)+0.09*cos(5*a-p.id)+0.06*sin(8*a+p.id)) r
         FROM (SELECT n*pi()/36 a FROM generate_series(0,71) n) angles) pts
 ) poly
)
INSERT INTO inundation SELECT sid,minute,id,greatest(1,dep),ST_Multi(ST_CollectionExtract(ST_Intersection(s.g,d.geom),3))
 FROM shapes s CROSS JOIN (
 SELECT ST_Difference(a.geom,(SELECT ST_Union(geom) FROM backdrop WHERE kind='water' AND ST_Intersects(geom,a.geom))) geom FROM study_area a
 ) d;

 REFRESH MATERIALIZED VIEW footprint;
 REFRESH MATERIALIZED VIEW wet_edge;
 REFRESH MATERIALIZED VIEW impact;
END $$;

CREATE FUNCTION dashboard(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH v AS (SELECT overview(sid,t) AS obj)
 SELECT obj || jsonb_build_object(
  'shelters',COALESCE((SELECT jsonb_agg((to_jsonb(a)-'geom')||jsonb_build_object('point',coords(geom)) ORDER BY id)
  FROM v_mobility a WHERE scenario_id=sid AND minute=t),'[]'::jsonb),
  'sites',COALESCE((SELECT jsonb_agg(item||(to_jsonb(p)-'geom') ORDER BY seq)
  FROM jsonb_array_elements(obj->'sites') WITH ORDINALITY a(item,seq) JOIN site p ON p.id=(item->>'id')::int),'[]'::jsonb)
 ) FROM v
$$;
