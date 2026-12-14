-- 保留旧点位及其历史结果。当前情景仅由网格计算生成。
SET search_path=flood,public;
CREATE TEMP TABLE previous_views ON COMMIT DROP AS
 SELECT relname,pg_get_viewdef(oid,true) definition FROM pg_class
 WHERE relnamespace='flood'::regnamespace AND relname IN ('v_availability','v_access','v_parking');
ALTER TABLE inundation RENAME TO historic_inundation;
ALTER MATERIALIZED VIEW wet_edge RENAME TO historic_wet_edge;
ALTER MATERIALIZED VIEW footprint RENAME TO historic_footprint;
ALTER MATERIALIZED VIEW impact RENAME TO historic_impact;
ALTER FUNCTION rebuild_site(int) RENAME TO historic_rebuild_site;
-- 旧版写入入口停用，历史数据只用于回看。
CREATE OR REPLACE FUNCTION historic_rebuild_site(chosen int) RETURNS void LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '旧点位已归档，请重算降雨情景'; END $$;

CREATE TABLE flow_cell(
 id int PRIMARY KEY, z numeric(6,2) NOT NULL,cover smallint NOT NULL,
 drain_ratio numeric(4,2) NOT NULL, shore_m real NOT NULL,
 geom geometry(MultiPolygon,32650) NOT NULL CHECK(NOT ST_IsEmpty(geom) AND ST_IsValid(geom))
);
WITH g AS MATERIALIZED (
 SELECT doc,(doc->>'left')::int l,(doc->>'top')::int b,(doc->>'width')::int w
 FROM source_file WHERE doc ? 'elevation'
), inputs AS MATERIALIZED (
 SELECT (ord-1)::int i,q.*,l,b,w FROM g CROSS JOIN LATERAL ROWS FROM(
  jsonb_array_elements_text(doc->'elevation'),jsonb_array_elements_text(doc->'cover'),
  jsonb_array_elements_text(doc->'drain'),jsonb_array_elements_text(doc->'shore'),
  jsonb_array_elements_text(doc->'area'),jsonb_array_elements_text(doc->'clipped'))
  WITH ORDINALITY q(z,cover,drain,shore,area,clip,ord)
 WHERE area::float8>0
)
INSERT INTO flow_cell SELECT i,z::numeric,cover::int,drain::numeric,shore::float8,
 ST_Multi(CASE WHEN clip IS NULL THEN ST_MakeEnvelope(l+30*(i%w),b-30*(1+i/w),l+30*(1+i%w),b-30*(i/w),32650)
  ELSE ST_CollectionExtract(ST_SetSRID(ST_GeomFromWKB(decode(clip,'hex')),32650),3) END)
 FROM inputs;
CREATE INDEX flow_cell_geom ON flow_cell USING gist(geom);
ANALYZE flow_cell;

CREATE TABLE storm (
 scenario_id smallint PRIMARY KEY REFERENCES scenario, rain jsonb NOT NULL,drain numeric NOT NULL,
 revision int NOT NULL, threshold_mm int NOT NULL
);
ALTER TABLE change_log DROP CONSTRAINT change_log_entity_check;
ALTER TABLE change_log ADD CONSTRAINT change_log_entity_check CHECK(entity IN ('shelter','site','parking','storm'));
CREATE TABLE footprint (
 scenario_id smallint REFERENCES storm, minute smallint REFERENCES hydrograph, geom geometry(Geometry,32650) NOT NULL,
 balance jsonb NOT NULL,depths int[] NOT NULL, bands jsonb NOT NULL DEFAULT '[]',
 PRIMARY KEY(scenario_id,minute)
);
CREATE TABLE inundation (
 scenario_id smallint,minute smallint,site_id int REFERENCES flow_cell, patch int NOT NULL,
 depth_cm int NOT NULL,depth_mm int NOT NULL,geom geometry(MultiPolygon,32650) NOT NULL,
 PRIMARY KEY(scenario_id,minute,site_id),FOREIGN KEY(scenario_id,minute) REFERENCES footprint ON DELETE CASCADE
);
CREATE INDEX flow_gix ON inundation USING gist(geom);
CREATE TABLE wet_edge (
 scenario_id smallint,minute smallint,edge_id int REFERENCES edge,depth_cm int NOT NULL,wet_geom geometry(Geometry,32650),
 PRIMARY KEY(scenario_id,minute,edge_id),FOREIGN KEY(scenario_id,minute) REFERENCES footprint ON DELETE CASCADE
);
CREATE TABLE impact (
 scenario_id smallint,minute smallint,area numeric,people bigint,km numeric,affected bigint,facilities bigint,
 vehicles bigint,motor_km numeric,
 PRIMARY KEY(scenario_id,minute),FOREIGN KEY(scenario_id,minute) REFERENCES footprint ON DELETE CASCADE
);
CREATE TABLE pond (
 scenario_id smallint,minute smallint,site_id int REFERENCES flow_cell,name text,depth_cm smallint,
 geom geometry(MultiPolygon,32650),center_pt geometry(Point,32650),depth_mm int,
 PRIMARY KEY(scenario_id,minute,site_id),FOREIGN KEY(scenario_id,minute) REFERENCES footprint ON DELETE CASCADE
);
DO $$ DECLARE r record; BEGIN
 FOR r IN SELECT * FROM previous_views LOOP
  EXECUTE format('CREATE OR REPLACE VIEW %I AS %s',r.relname,r.definition);
 END LOOP;
END $$;
CREATE OR REPLACE VIEW v_vehicle_impact AS SELECT scenario_id,minute,vehicles,motor_km FROM impact;
CREATE OR REPLACE VIEW v_exposure AS
 SELECT scenario_id,minute,site_id,name,depth_cm,geom,center_pt,
 CASE WHEN depth_mm>=300 THEN '高' WHEN depth_mm>=150 THEN '中' ELSE '低' END risk FROM pond;

-- 同一事务内重算一个情景。把七帧整片替换，其他情景、场所、车位不受影响。
CREATE FUNCTION apply_run(sid int,run jsonb) RETURNS void LANGUAGE plpgsql AS $$
DECLARE frame jsonb; t int; field int[]; dry geometry=ST_GeomFromText('MULTIPOLYGON EMPTY',32650);
BEGIN
 IF jsonb_array_length(run->'frames')<>7 OR jsonb_array_length(run->'rain')<>6 THEN
  RAISE EXCEPTION '雨量或时序数据缺失';
 END IF;
 INSERT INTO storm VALUES(sid,run->'rain',(run->>'drain')::numeric,1,(run->>'threshold')::int)
 ON CONFLICT(scenario_id) DO UPDATE SET rain=excluded.rain,drain=excluded.drain,
  threshold_mm=excluded.threshold_mm,revision=storm.revision+1;
 DELETE FROM footprint WHERE scenario_id=sid;
 FOR frame IN SELECT * FROM jsonb_array_elements(run->'frames') LOOP
  t=(frame->>'minute')::int;
  field=ARRAY(SELECT value::int FROM jsonb_array_elements_text(frame->'depths'));
  INSERT INTO footprint(scenario_id,minute,geom,balance,depths)
   VALUES(sid,t,dry,frame-'wet'-'depths',field);
  INSERT INTO inundation
   SELECT sid,t,c.id,(a->>1)::int,field[c.id+1]/10,field[c.id+1],c.geom
   FROM jsonb_array_elements(frame->'wet') a JOIN flow_cell c ON c.id=(a->>0)::int;
  WITH b AS MATERIALIZED (
    SELECT CASE WHEN depth_mm>=300 THEN 30 WHEN depth_mm>=150 THEN 15 ELSE 5 END d,ST_Union(geom) g
    FROM inundation WHERE scenario_id=sid AND minute=t GROUP BY 1
  )
  UPDATE footprint SET geom=coalesce((SELECT ST_Union(g) FROM b),dry),
   bands=coalesce((SELECT jsonb_agg(jsonb_build_object('depth',d,'shape',geo(g)) ORDER BY d) FROM b),'[]')
   WHERE scenario_id=sid AND minute=t;
  INSERT INTO wet_edge
   SELECT sid,t,e.id,max(i.depth_cm),ST_UnaryUnion(ST_Collect(ST_Intersection(i.geom,e.geom)))
   FROM inundation i JOIN edge e ON ST_Intersects(i.geom,e.geom)
   WHERE i.scenario_id=sid AND i.minute=t GROUP BY e.id;
  INSERT INTO impact
   SELECT sid,t,round(ST_Area(f.geom)::numeric/1e6,3),d.people,r.km,r.n,
    (SELECT count(*) FROM poi p WHERE p.kind IN ('学校','医疗') AND ST_Covers(f.geom,p.geom)),
    d.vehicles,r.motor_km
   FROM footprint f CROSS JOIN LATERAL (
     SELECT coalesce(sum(people),0) people,coalesce(sum(vehicles),0) vehicles
     FROM (SELECT DISTINCT d0.id,d0.people,d0.vehicles FROM inundation i JOIN demand d0 ON ST_Covers(i.geom,d0.geom)
       WHERE i.scenario_id=sid AND i.minute=t) samples
   ) d CROSS JOIN LATERAL (
     SELECT round(coalesce(sum(ST_Length(w.wet_geom)),0)::numeric/1000,2) km,count(*) n,
      round(coalesce(sum(ST_Length(w.wet_geom)) FILTER(WHERE v.way_id IS NOT NULL),0)::numeric/1000,2) motor_km
     FROM wet_edge w JOIN edge e ON e.id=w.edge_id LEFT JOIN vehicle_way v USING(way_id)
     WHERE w.scenario_id=sid AND w.minute=t
   ) r WHERE f.scenario_id=sid AND f.minute=t;
  WITH groups AS (
   SELECT patch,ST_Multi(ST_Union(geom)) geom,(array_agg(site_id ORDER BY depth_mm DESC,site_id))[1] cell,
     max(depth_mm) mm FROM inundation WHERE scenario_id=sid AND minute=t GROUP BY patch
  ), peaks AS MATERIALIZED (
    SELECT g.*,ST_PointOnSurface(c.geom) pt FROM groups g JOIN flow_cell c ON c.id=g.cell
  )
  INSERT INTO pond
   SELECT sid,t,cell,coalesce(r.name||'附近','网格 '||cell),mm/10,p.geom,pt,mm
   FROM peaks p LEFT JOIN LATERAL (SELECT name FROM edge WHERE name<>'' AND ST_DWithin(geom,pt,250)
    ORDER BY geom <-> pt LIMIT 1) r ON true;
 END LOOP;
END $$;
DO $$ DECLARE runs jsonb; BEGIN
 SELECT doc->'runs' INTO STRICT runs FROM source_file WHERE doc?'runs';
 FOR i IN 1..3 LOOP PERFORM apply_run(i,runs->(i::text)); END LOOP;
END $$;
ANALYZE footprint;
ANALYZE inundation;
ANALYZE wet_edge;
ANALYZE pond;

CREATE FUNCTION flow_details(sid int,t int,cell int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('cell',c.id,'elevation_m',c.z,'cover',c.cover,'ratio',c.drain_ratio,'shore',c.shore_m,
  'series',(SELECT jsonb_agg(round(k.depths[c.id+1]/10.,1) ORDER BY minute) FROM footprint k WHERE k.scenario_id=sid),
  'depth',round(f.depths[c.id+1]/10.,1))
 FROM flow_cell c JOIN footprint f ON f.scenario_id=sid AND f.minute=t WHERE c.id=cell
$$;
CREATE OR REPLACE FUNCTION overview(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object(
 'metrics',(SELECT to_jsonb(m) FROM impact m WHERE (scenario_id,minute)=(sid,t)),
 'trend',(SELECT jsonb_agg(to_jsonb(m) ORDER BY minute) FROM impact m WHERE scenario_id=sid),
 'model',(SELECT to_jsonb(s)||f.balance||jsonb_build_object('pattern',s.rain,'land_cells',(SELECT count(*) FROM flow_cell)) FROM storm s WHERE s.scenario_id=sid),
 'bands',f.bands,
 'sites',coalesce((SELECT jsonb_agg(jsonb_build_object('id',p.site_id,'name',p.name,'point',coords(p.center_pt),
 'depth',round(p.depth_mm/10.,1),'area',round(ST_Area(p.geom)),'elevation_m',c.z) ORDER BY p.depth_mm DESC,p.site_id)
 FROM pond p JOIN flow_cell c ON p.site_id=c.id WHERE p.scenario_id=sid AND p.minute=t),'[]'::jsonb),
 'shelters',coalesce((SELECT jsonb_agg((to_jsonb(a)-'geom')||jsonb_build_object('point',coords(geom)) ORDER BY id)
 FROM v_availability a WHERE (scenario_id,minute)=(sid,t)),'[]'::jsonb))
 FROM footprint f WHERE scenario_id=sid AND minute=t
$$;
CREATE OR REPLACE FUNCTION dashboard_before_parking(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT overview(sid,t)||jsonb_build_object(
  'profiles',(SELECT jsonb_agg(to_jsonb(p) ORDER BY seats) FROM car_profile p),
  'shelters',coalesce((SELECT jsonb_agg((to_jsonb(a)-'geom')||jsonb_build_object('point',coords(geom)) ORDER BY id)
   FROM v_access a WHERE scenario_id=sid AND minute=t),'[]'::jsonb))
$$;
CREATE OR REPLACE FUNCTION ranking_basis(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('basis',jsonb_build_object('resolution_m',30,'threshold_mm',threshold_mm,
  'source','Copernicus GLO-30 · OSM · 情景雨量与排水参数')) FROM storm WHERE scenario_id=sid
$$;
