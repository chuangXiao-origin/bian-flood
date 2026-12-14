-- 模拟通行条件、车辆暴露与相对高程。高程采样方法与署名见 data/SOURCES.md。
SET search_path=flood,public;
CREATE TABLE terrain (
 vertex_id bigint PRIMARY KEY REFERENCES vertex,
 elevation_m numeric(6,1) NOT NULL,
 nearby_m numeric(6,1) NOT NULL,
 relief_m numeric(6,1) GENERATED ALWAYS AS (elevation_m-nearby_m) STORED
);
INSERT INTO terrain SELECT (a->>0)::bigint,(a->>1)::numeric,(a->>2)::numeric
 FROM source_file CROSS JOIN LATERAL jsonb_array_elements(doc->'terrain') a;
ALTER TABLE vehicle_way ADD COLUMN width_dm smallint CHECK(width_dm>0);
UPDATE vehicle_way v SET width_dm=(a->>1)::int
 FROM source_file CROSS JOIN LATERAL jsonb_array_elements(doc->'widths') a WHERE v.way_id=(a->>0)::bigint;
ALTER TABLE vehicle_way ALTER COLUMN width_dm SET NOT NULL;
DO $$ BEGIN
 IF (SELECT count(*) FROM vertex)<>(SELECT count(*) FROM terrain) THEN
  RAISE EXCEPTION '节点与高程快照不一致，请核对 data/access.json';
 END IF;
END $$;
CREATE TABLE car_profile(
 seats smallint PRIMARY KEY CHECK(seats>0), min_dm smallint NOT NULL CHECK(min_dm>0)
);
INSERT INTO car_profile VALUES (5,30),(7,35),(9,40);
ANALYZE terrain;
ANALYZE vehicle_way;
CREATE OR REPLACE VIEW v_drive_edge AS
 SELECT e.id,e.source,e.target,e.name,e.geom,e.cost AS length_m,
 CASE WHEN w.direction=-1 THEN -1 ELSE e.cost END AS cost,
 CASE WHEN w.direction=1 THEN -1 ELSE e.cost END AS reverse_cost,w.width_dm
 FROM edge e JOIN vehicle_way w USING(way_id);

-- 车辆暴露情景。格心 50 米内有机动车道路才分配静态车辆，按格四舍五入。
ALTER TABLE demand ADD COLUMN vehicles smallint NOT NULL DEFAULT 0 CHECK(vehicles>=0);
UPDATE demand d SET vehicles=round(d.people/4.0)
 WHERE EXISTS(SELECT 1 FROM v_drive_edge e WHERE ST_DWithin(d.geom,e.geom,50));
CREATE VIEW v_vehicle_impact AS
 SELECT f.scenario_id,f.minute,
 coalesce((SELECT sum(d.vehicles) FROM demand d WHERE ST_Covers(f.geom,d.geom)),0) vehicles,
 round(coalesce((SELECT sum(ST_Length(ST_Intersection(f.geom,e.geom))) FROM v_drive_edge e
  WHERE ST_Intersects(f.geom,e.geom)),0)::numeric/1000,2) motor_km
 FROM footprint f;

-- 场所高程随吸附节点更新。只计当前时段允许驶入且无积水的最宽接入边。
CREATE VIEW v_access AS
 SELECT a.*,h.elevation_m,h.nearby_m,h.relief_m,h.relief_m<=-2 AS low_ground,
 coalesce((SELECT max(e.width_dm) FROM v_drive_edge e
   WHERE ((e.source=a.vertex_id AND e.reverse_cost>=0) OR (e.target=a.vertex_id AND e.cost>=0))
   AND NOT EXISTS(SELECT 1 FROM wet_edge w WHERE (w.scenario_id,w.minute,w.edge_id)=(a.scenario_id,a.minute,e.id))),0) inbound_dm
 FROM v_mobility a JOIN terrain h USING(vertex_id);

CREATE OR REPLACE FUNCTION dashboard(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH v AS MATERIALIZED (SELECT overview(sid,t) AS obj)
 SELECT obj || jsonb_build_object(
  'metrics',(obj->'metrics')||to_jsonb(m),
  'profiles',(SELECT jsonb_agg(to_jsonb(p) ORDER BY seats) FROM car_profile p),
  'shelters',COALESCE((SELECT jsonb_agg((to_jsonb(a)-'geom')||jsonb_build_object('point',coords(geom)) ORDER BY id)
  FROM v_access a WHERE scenario_id=sid AND minute=t),'[]'::jsonb),
  'sites',COALESCE((SELECT jsonb_agg(item||(to_jsonb(p)-'geom') ORDER BY seq)
  FROM jsonb_array_elements(obj->'sites') WITH ORDINALITY a(item,seq) JOIN site p ON p.id=(item->>'id')::int),'[]'::jsonb)
 ) FROM v CROSS JOIN v_vehicle_impact m WHERE (m.scenario_id,m.minute)=(sid,t)
$$;

-- 步行使用原图，驾车检查方向、估算宽度和车位。两个入口共享候选集。
CREATE FUNCTION candidates(sid int,t int,party int,cars int,seats int,avoid_low boolean,facility int)
RETURNS SETOF v_access LANGUAGE sql STABLE AS $$
 SELECT a.* FROM v_access a
 WHERE a.scenario_id=sid AND a.minute=t AND a.available AND a.free>=party
 AND (facility=0 OR a.id=facility) AND (NOT avoid_low OR NOT a.low_ground)
 AND (cars=0 OR (a.drivable AND a.parking>=cars AND party BETWEEN cars AND cars*seats
                  AND a.inbound_dm>=(SELECT min_dm FROM car_profile p WHERE p.seats=$5)))
$$;

-- pgRouting 动态参数仅包含强类型整数，入向覆盖对调行驶方向。
CREATE FUNCTION travel_sql(sid int,t int,min_width int,inbound boolean,cutoff int DEFAULT 1)
RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
 SELECT format('SELECT id,source,target,%s FROM flood.%s e WHERE %s NOT EXISTS
  (SELECT 1 FROM flood.wet_edge w WHERE w.scenario_id=%s AND w.minute=%s AND w.edge_id=e.id AND w.depth_cm>=%s)',
 CASE WHEN min_width=0 THEN 'cost,cost AS reverse_cost'
      WHEN inbound THEN 'reverse_cost AS cost,cost AS reverse_cost' ELSE 'cost,reverse_cost' END,
 CASE WHEN min_width>0 THEN 'v_drive_edge' ELSE 'edge' END,
 CASE WHEN min_width>0 THEN format('width_dm>=%s AND',min_width) ELSE '' END,sid,t,cutoff)
$$;

CREATE FUNCTION plan_trip(sid int,t int,x float8,y float8,party int,cars int,seats int,avoid_low boolean,
                          facility int DEFAULT 0,cutoff int DEFAULT 1,max_m int DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE v vertex%ROWTYPE; origin geometry=xy(x,y); ends bigint[]; result jsonb;
 min_width int=0; snap float8;
BEGIN
 IF party<1 OR cars<0 OR party<cars THEN RETURN jsonb_build_object('error','每辆车至少需要 1 名驾驶员，同行人数含驾驶员'); END IF;
 IF cars>0 THEN
  SELECT p.min_dm INTO min_width FROM car_profile p WHERE p.seats=$7;
  IF min_width IS NULL THEN RETURN jsonb_build_object('error','车型无效'); END IF;
  IF party>cars*seats THEN RETURN jsonb_build_object('error',format('座位不足，%s 人至少需要 %s 辆 %s 座车（含驾驶员）',party,ceil(party::numeric/seats),seats)); END IF;
  cutoff=1;
 END IF;
 IF NOT (SELECT ST_Covers(geom,origin) FROM study_area) THEN RETURN jsonb_build_object('error','起点超出古城片区'); END IF;
 IF cars>0 THEN
  SELECT * INTO v FROM drive_vertex ORDER BY geom <-> origin,id LIMIT 1;
 ELSE
  SELECT * INTO v FROM vertex ORDER BY geom <-> origin,id LIMIT 1;
 END IF;
 snap=ST_Distance(origin,v.geom);
 IF v.id IS NULL OR snap>(CASE WHEN cars>0 THEN 150 ELSE 250 END) THEN
  RETURN jsonb_build_object('error',CASE WHEN cars>0 THEN '150 米内没有机动车道路，请重新选点' ELSE '250 米内没有步行道路，请重新选点' END);
 END IF;
 IF EXISTS(SELECT 1 FROM backdrop WHERE kind='water' AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
  RETURN jsonb_build_object('error','起点或接入位置在湖面上，请重新选点'); END IF;
 IF EXISTS(SELECT 1 FROM inundation WHERE scenario_id=sid AND minute=t AND depth_cm>=cutoff
  AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
  RETURN jsonb_build_object('error','起点或接入位置积水，请重新选点'); END IF;
 SELECT array_agg(vertex_id) INTO ends FROM candidates(sid,t,party,cars,seats,avoid_low,facility);
 IF ends IS NULL THEN RETURN jsonb_build_object('error',CASE WHEN cars>0 THEN '没有同时满足人数、车位、路宽与高程条件的避险点'
 ELSE '没有满足人数和高程条件的可用避险点' END); END IF;
 IF cars>0 AND NOT v.id=ANY(ends) AND NOT EXISTS(
  SELECT 1 FROM v_drive_edge e WHERE (e.source=v.id OR e.target=v.id) AND e.width_dm>=min_width)
 THEN RETURN jsonb_build_object('error',format('起点所在道路估宽不足 %s 米，请改选车型或起点',(min_width/10.0)::numeric(4,1))); END IF;

 WITH steps AS (
  SELECT r.end_vid,r.path_seq,r.cost,CASE WHEN r.node=e.source THEN e.geom ELSE ST_Reverse(e.geom) END g,
    nullif(e.name,'') road,w.width_dm,(w.direction<>0) oneway,
    e.kind IN ('footway','steps','pedestrian','path') foot,(wet.edge_id IS NOT NULL) wet
  FROM pgr_dijkstra(travel_sql(sid,t,min_width,false,cutoff),v.id,ends,true) r JOIN edge e ON e.id=r.edge
  LEFT JOIN vehicle_way w ON w.way_id=e.way_id
  LEFT JOIN wet_edge wet ON (wet.scenario_id,wet.minute,wet.edge_id)=(sid,t,e.id)
 ), paths AS (
  SELECT end_vid,sum(cost) meters,ST_MakeLine(g ORDER BY path_seq) geom,
   array_remove(array_agg(road ORDER BY path_seq) FILTER(WHERE prev IS DISTINCT FROM road),NULL) roads,
   min(width_dm) narrow,coalesce(sum(cost) FILTER(WHERE oneway),0) one_m,
   coalesce(sum(cost) FILTER(WHERE foot),0) foot_m,count(*) FILTER(WHERE wet) wet_n
  FROM (SELECT *,lag(road) OVER(PARTITION BY end_vid ORDER BY path_seq) prev FROM steps) q GROUP BY end_vid
  UNION ALL SELECT v.id,0::float8,v.geom,ARRAY[]::text[],NULL,0,0,0 WHERE v.id=ANY(ends)
 ), base AS MATERIALIZED (
  SELECT * FROM path_options(v.id,ends,sid,t,10000) WHERE cars=0
 )
 SELECT jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'free',s.free,'parking',s.parking,
  'free_after',s.free-party,'parking_after',s.parking-cars,'elevation_m',s.elevation_m,'relief_m',s.relief_m,
  'line',geo(a.geom),'meters',round(a.meters),'roads',a.roads,'wet',a.wet_n) ||
  CASE WHEN cars>0 THEN jsonb_build_object('width_dm',a.narrow,'oneway_m',round(a.one_m))
       ELSE jsonb_build_object('foot_m',round(a.foot_m),'standard',geo(b.geom),'regular',round(b.meters),'regularWet',b.wet_count) END
  ORDER BY a.meters,s.id)
 INTO result FROM paths a JOIN v_access s ON s.vertex_id=a.end_vid AND s.scenario_id=sid AND s.minute=t
 LEFT JOIN base b ON b.dest=a.end_vid WHERE max_m IS NULL OR a.meters<=max_m;
 IF result IS NULL AND max_m IS NOT NULL THEN
  RETURN jsonb_build_object('error',format('从接入节点出发，%s 米内没有可达的候选点。可解除限制查看其他路线。',max_m)); END IF;
 IF result IS NULL THEN RETURN jsonb_build_object('error',CASE WHEN cars>0 THEN '受单行、路宽或积水限制，当前没有可达的停车避险点'
 ELSE '受积水限制，当前没有可达的避险点' END); END IF;
 RETURN jsonb_build_object('point',coords(v.geom),'snap',round(snap),'routes',result,'eligible',cardinality(ends),
  'blocked',(SELECT count(*) FROM wet_edge w JOIN edge e ON e.id=w.edge_id
    LEFT JOIN vehicle_way vw ON vw.way_id=e.way_id WHERE w.scenario_id=sid AND w.minute=t AND w.depth_cm>=cutoff
    AND (cars=0 OR vw.width_dm>=min_width)));
END $$;

-- 多源反向最短路先取每个节点的最小代价，再按原子边从两端裁切并去重。
-- 未覆盖段只包含无积水且符合车型限制的道路，不含禁行路段。
CREATE FUNCTION service_area(sid int,t int,facility int,budget int,party int,cars int,seats int,
                             avoid_low boolean,show_gap boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE min_width int=0; dests bigint[]; result jsonb;
BEGIN
 IF cars>0 THEN
  SELECT p.min_dm INTO min_width FROM car_profile p WHERE p.seats=$7;
  IF min_width IS NULL OR party NOT BETWEEN cars AND cars*seats THEN
   RETURN jsonb_build_object('error','请检查驾车人数、车辆数和座位数'); END IF;
 END IF;
 SELECT array_agg(vertex_id) INTO dests FROM candidates(sid,t,party,cars,seats,avoid_low,facility);
 IF dests IS NULL THEN RETURN jsonb_build_object('count',0,'km',0,'total_km',0,'gap_km',0,'streets','[]'::jsonb); END IF;
 WITH tree AS MATERIALIZED (
  SELECT node,min(agg_cost) dist FROM pgr_drivingDistance(travel_sql(sid,t,min_width,true),dests,budget,true,true)
  GROUP BY node
 ), roads AS (
  SELECT id,source,target,name,geom,length_m,cost,reverse_cost FROM v_drive_edge WHERE cars>0 AND width_dm>=min_width
  UNION ALL SELECT id,source,target,name,geom,cost,cost,cost FROM edge WHERE cars=0
 ), portions AS MATERIALIZED (
  SELECT e.id,e.name,e.geom,e.length_m,
   CASE WHEN e.reverse_cost>=0 AND a.node IS NOT NULL THEN least(1,(budget-a.dist)/e.length_m) ELSE 0 END lo,
   CASE WHEN e.cost>=0 AND b.node IS NOT NULL THEN least(1,(budget-b.dist)/e.length_m) ELSE 0 END hi
  FROM roads e LEFT JOIN tree a ON a.node=e.source LEFT JOIN tree b ON b.node=e.target
  WHERE NOT EXISTS (SELECT 1 FROM wet_edge w WHERE w.scenario_id=sid AND w.minute=t AND w.edge_id=e.id)
 ), parts AS (
  SELECT name,geom FROM portions WHERE NOT show_gap AND lo+hi>=1
  UNION ALL SELECT name,ST_LineSubstring(geom,0,lo) FROM portions WHERE NOT show_gap AND lo+hi<1 AND lo>0
  UNION ALL SELECT name,ST_LineSubstring(geom,1-hi,1) FROM portions WHERE NOT show_gap AND lo+hi<1 AND hi>0
  UNION ALL SELECT name,ST_LineSubstring(geom,lo,1-hi) FROM portions WHERE show_gap AND lo+hi<1
 ), grouped AS (
  SELECT name,sum(ST_Length(geom)) m,ST_LineMerge(ST_Collect(geom)) g FROM parts GROUP BY name
 ), totals AS (
  SELECT coalesce(sum(length_m),0) total,coalesce(sum(length_m*least(1,lo+hi)),0) covered FROM portions
 )
 SELECT jsonb_build_object('count',cardinality(dests),'km',round(covered::numeric/1000,2),
  'total_km',round(total::numeric/1000,2),'gap_km',round((total-covered)::numeric/1000,2),
  'pct',coalesce(round((100*covered/nullif(total,0))::numeric,1),0),
  'streets',coalesce((SELECT jsonb_agg(jsonb_build_object('name',coalesce(nullif(name,''),'未命名道路'),
  'meters',round(m),'shape',geo(g)) ORDER BY name='',m DESC,name) FROM grouped),'[]'::jsonb))
 INTO result FROM totals;
 RETURN result;
END $$;

-- 兼容原 SQL 演示入口，驾车默认五座，地势筛选默认开启。
CREATE OR REPLACE FUNCTION plan_drive(sid int,t int,x float8,y float8,party int,cars int)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT CASE WHEN cars<1 THEN jsonb_build_object('error','请填写车辆数')
 ELSE plan_trip(sid,t,x,y,party,cars,5,true) END
$$;
CREATE OR REPLACE FUNCTION plan_route(sid int,t int,x float8,y float8,cutoff int,party int)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT plan_trip(sid,t,x,y,party,0,5,true,0,cutoff)
$$;
CREATE OR REPLACE FUNCTION coverage(sid int,t int,facility int,budget int,driving boolean)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT service_area(sid,t,facility,budget,1,driving::int,5,true,false)
$$;
CREATE OR REPLACE FUNCTION network_sql(sid int,t int,driving boolean,inbound boolean DEFAULT false)
RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
 SELECT travel_sql(sid,t,CASE WHEN driving THEN 30 ELSE 0 END,inbound)
$$;
