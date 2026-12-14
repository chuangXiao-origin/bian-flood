-- 在同一范围比较两个情景时刻。radius 为 -1 表示全片区，0 表示矩形，正数为半径（米）。
SET search_path=flood,public;

CREATE OR REPLACE FUNCTION compare_impact(sid int,t int,ref_sid int,ref_t int,
 radius int DEFAULT -1,x float8 DEFAULT NULL,y float8 DEFAULT NULL,
 x2 float8 DEFAULT NULL,y2 float8 DEFAULT NULL)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH region AS MATERIALIZED (
  SELECT CASE WHEN radius<0 THEN geom
   WHEN radius>0 THEN ST_Intersection(geom,ST_Buffer(xy(x,y),radius,48))
   ELSE ST_Intersection(geom,ST_Transform(ST_MakeEnvelope(
    least(x,x2),least(y,y2),greatest(x,x2),greatest(y,y2),4326),32650)) END geom
  FROM study_area
 ), wet AS MATERIALIZED (
  SELECT a.phase,f.scenario_id,f.minute,CASE WHEN radius<0 THEN f.geom
    ELSE ST_CollectionExtract(ST_Intersection(f.geom,r.geom),3) END geom
  FROM (VALUES ('current',sid,t),('reference',ref_sid,ref_t)) a(phase,scenario_id,minute)
  JOIN footprint f USING(scenario_id,minute) CROSS JOIN region r
 ), pair AS (
  SELECT a.geom curr,b.geom previous_geom FROM wet a CROSS JOIN wet b
  WHERE a.phase='current' AND b.phase='reference'
 ), zones AS (
  SELECT k,ST_CollectionExtract(g,3) geom FROM pair CROSS JOIN LATERAL (VALUES
    ('added',ST_Difference(curr,previous_geom)),('shared',ST_Intersection(curr,previous_geom)),
    ('removed',ST_Difference(previous_geom,curr))) z(k,g)
 ), places AS MATERIALIZED (
  SELECT p.name,p.osm_key,p.kind,p.geom,ST_Covers(a.curr,p.geom) active,ST_Covers(a.previous_geom,p.geom) was_wet
  FROM poi p CROSS JOIN region r CROSS JOIN pair a
  WHERE p.kind IN ('学校','医疗') AND ST_Covers(r.geom,p.geom)
 ), parts AS MATERIALIZED (
  SELECT w.phase,coalesce(nullif(e.name,''),'未命名道路') AS name, v.way_id IS NOT NULL motor,
   ST_CollectionExtract(CASE WHEN radius<0 THEN u.wet_geom ELSE ST_Intersection(u.wet_geom,r.geom) END,2) geom
  FROM wet w JOIN wet_edge u USING(scenario_id,minute) CROSS JOIN region r
  JOIN edge e ON e.id=u.edge_id AND e.geom && w.geom LEFT JOIN vehicle_way v USING(way_id)
 ), lengths AS MATERIALIZED (
  SELECT phase,name,motor,geom,ST_Length(geom) m FROM parts WHERE NOT ST_IsEmpty(geom)
 ), totals AS (
  SELECT phase,round(ST_Area(w.geom)) area_m2,d.people,d.vehicles,a.road_m,a.motor_m,
   (SELECT count(*) FROM places p WHERE CASE WHEN w.phase='current' THEN active ELSE was_wet END) facilities
  FROM wet w CROSS JOIN LATERAL (
   SELECT coalesce(sum(people),0) people,coalesce(sum(vehicles),0) vehicles
   FROM (SELECT DISTINCT d.id,d.people,d.vehicles FROM inundation i
    JOIN demand d ON ST_Covers(i.geom,d.geom) CROSS JOIN region r
    WHERE i.scenario_id=w.scenario_id AND i.minute=w.minute AND (radius<0 OR ST_Covers(r.geom,d.geom))) a
  ) d CROSS JOIN LATERAL (
   SELECT round(coalesce(sum(m),0)) road_m,round(coalesce(sum(m) FILTER(WHERE motor),0)) motor_m
   FROM lengths l WHERE l.phase=w.phase
  ) a
 ), streets AS (
  SELECT name,round(coalesce(sum(m) FILTER(WHERE phase='current'),0)) current_m,
   round(coalesce(sum(m) FILTER(WHERE phase='reference'),0)) ref_m,
   geo(ST_Collect(geom) FILTER(WHERE phase='current')) current_shape,
   geo(ST_Collect(geom) FILTER(WHERE phase='reference')) ref_shape
  FROM lengths GROUP BY name
 )
 SELECT jsonb_build_object(
  'shape',geo(r.geom),'area_m2',round(ST_Area(r.geom)),
  'metrics',(SELECT jsonb_object_agg(phase,to_jsonb(n)-'phase') FROM totals n),
  'zones',(SELECT jsonb_object_agg(k,jsonb_build_object('area_m2',round(ST_Area(geom)),
    'shape',CASE WHEN NOT ST_IsEmpty(geom) THEN geo(geom) END)) FROM zones),
  'places',coalesce((SELECT jsonb_agg(jsonb_build_object(
    'name',name,'kind',kind,'point',coords(p.geom),'active',active,'was_wet',was_wet,
    'series',(SELECT jsonb_agg(ST_Covers(f.geom,p.geom) ORDER BY minute) FROM footprint f WHERE scenario_id=sid))
    ORDER BY active DESC,was_wet,kind,name,osm_key) FROM places p),'[]'::jsonb),
  'streets',coalesce((SELECT jsonb_agg(to_jsonb(s) ORDER BY name='未命名道路',
    abs(current_m-ref_m) DESC,current_m DESC,name) FROM streets s),'[]'::jsonb))
 FROM region r
$$;


CREATE OR REPLACE FUNCTION inspect_region(sid int,t int,x float8,y float8,r float8,x2 float8,y2 float8)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH region AS MATERIALIZED (
 SELECT ST_Intersection(a.geom,CASE WHEN r>0 THEN ST_Buffer(xy(x,y),r,48)
 ELSE ST_Transform(ST_MakeEnvelope(least(x,x2),least(y,y2),greatest(x,x2),greatest(y,y2),4326),32650) END) geom
 FROM study_area a
 ), pts AS (
 SELECT '避险点' kind,name,geom,state info,id FROM v_availability WHERE (scenario_id,minute)=(sid,t)
 UNION ALL SELECT '积水区',name,center_pt,depth_cm||' cm',site_id FROM v_exposure WHERE (scenario_id,minute)=(sid,t)
 UNION ALL SELECT kind,name,geom,''::text,NULL::int FROM poi WHERE kind IN ('学校','医疗','地标')
 ), found AS (
 SELECT p.*,round(ST_Distance(p.geom,xy(x,y))) dist FROM pts p CROSS JOIN region a
 WHERE CASE WHEN r>0 THEN ST_DWithin(p.geom,xy(x,y),r) ELSE ST_Covers(a.geom,p.geom) END
 ), flooded AS MATERIALIZED (SELECT ST_Intersection(a.geom,f.geom) geom FROM region a CROSS JOIN footprint f WHERE (scenario_id,minute)=(sid,t))
 SELECT jsonb_build_object('shape',geo(a.geom),'area',round(ST_Area(a.geom)),'wet',round(ST_Area(w.geom)),
 'people',COALESCE((SELECT sum(people) FROM demand d WHERE ST_Covers(a.geom,d.geom)
    AND EXISTS (SELECT 1 FROM inundation i WHERE i.scenario_id=sid AND i.minute=t AND ST_Covers(i.geom,d.geom))),0),
 'km',round(COALESCE((SELECT sum(ST_Length(ST_Intersection(e.wet_geom,a.geom))) FROM wet_edge e
    WHERE e.scenario_id=sid AND e.minute=t AND e.wet_geom && a.geom),0)::numeric/1000,3),
 'items',COALESCE((SELECT jsonb_agg((to_jsonb(p)-'geom')||jsonb_build_object('point',coords(p.geom)) ORDER BY dist,name) FROM found p),'[]'::jsonb))
 FROM region a CROSS JOIN flooded w
$$;
