-- 人员到集合点，车辆到停车场。保留旧场所的历史车位字段，新规划只读停车场的库存。
SET search_path=flood,public;
CREATE TABLE parking_lot(
 id integer PRIMARY KEY,
 osm_way bigint UNIQUE NOT NULL,
 vertex_id bigint UNIQUE NOT NULL REFERENCES terrain(vertex_id),
 name varchar(32) UNIQUE NOT NULL CHECK(length(trim(name))>0),
 spaces int NOT NULL CHECK(spaces BETWEEN 0 AND 100000),
 parked int NOT NULL CHECK(parked BETWEEN 0 AND spaces),
 enabled boolean NOT NULL DEFAULT true,
 revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 geom geometry(MultiPolygon,32650) NOT NULL CHECK(ST_IsValid(geom) AND NOT ST_IsEmpty(geom))
);
WITH seed AS (
 SELECT a,ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(a->4),4326),32650) g
 FROM source_file CROSS JOIN LATERAL jsonb_array_elements(doc->'lots') a
), lots AS (
 SELECT a,g,greatest(1,floor(ST_Area(g)/30)::int) n FROM seed
)
INSERT INTO parking_lot(id,osm_way,vertex_id,name,spaces,parked,geom)
 SELECT (a->>0)::int,(a->>1)::bigint,(a->>2)::bigint,a->>3,n,n/3,g FROM lots;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM parking_lot) OR EXISTS(
  SELECT 1 FROM parking_lot p LEFT JOIN drive_vertex v ON v.id=p.vertex_id
  WHERE v.id IS NULL OR NOT ST_DWithin(v.geom,p.geom,150)
 ) THEN RAISE EXCEPTION '停车场与机动车路网快照不一致'; END IF;
END $$;
CREATE INDEX parking_lot_gix ON parking_lot USING gist(geom);
ALTER TABLE change_log DROP CONSTRAINT change_log_entity_check;
ALTER TABLE change_log ADD CONSTRAINT change_log_entity_check CHECK(entity IN ('shelter','site','parking'));
CREATE FUNCTION audit_parking() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO change_log(action,entity,before_row,after_row)
 VALUES(TG_OP,'parking',to_jsonb(OLD)-'geom',to_jsonb(NEW)-'geom');
 RETURN NULL;
END $$;
CREATE TRIGGER parking_audit AFTER INSERT OR UPDATE OR DELETE ON parking_lot
 FOR EACH ROW EXECUTE FUNCTION audit_parking();

CREATE VIEW v_parking AS
 SELECT f.scenario_id,f.minute,p.id,p.vertex_id,p.name,p.spaces,p.parked,p.enabled,p.revision,
 p.spaces-p.parked parking,v.geom,p.geom AS footprint_geom,h.elevation_m,h.nearby_m,h.relief_m,
 h.relief_m<=-2 low_ground,
 CASE WHEN NOT p.enabled THEN '暂停开放' WHEN p.spaces=p.parked THEN '车位已满'
  WHEN ST_Intersects(f.geom,p.geom) OR ST_Intersects(f.geom,ST_ShortestLine(v.geom,p.geom))
       OR ST_Covers(f.geom,v.geom) THEN '积水影响' ELSE '可用' END state,
 coalesce((SELECT max(e.width_dm) FROM v_drive_edge e
  WHERE ((e.source=p.vertex_id AND e.reverse_cost>=0) OR (e.target=p.vertex_id AND e.cost>=0))
   AND NOT EXISTS(SELECT 1 FROM wet_edge w WHERE (w.scenario_id,w.minute,w.edge_id)=(f.scenario_id,f.minute,e.id))),0) inbound_dm
 FROM parking_lot p JOIN vertex v ON v.id=p.vertex_id JOIN terrain h USING(vertex_id) CROSS JOIN footprint f;

-- 用同一时刻的干燥步行图连接停车点与集合点。每个停车场可以有多个下车去向。
CREATE FUNCTION parking_links(sid int,t int)
RETURNS TABLE(lot_id int,shelter_id int,walk_m float8) LANGUAGE sql STABLE AS $$
 WITH lots AS MATERIALIZED (SELECT id,vertex_id FROM v_parking WHERE scenario_id=sid AND minute=t AND state='可用'),
 places AS MATERIALIZED (SELECT id,vertex_id FROM v_availability WHERE scenario_id=sid AND minute=t AND available),
 sets AS (SELECT (SELECT array_agg(vertex_id) FROM lots) starts,(SELECT array_agg(vertex_id) FROM places) ends)
 SELECT p.id,s.id,q.agg_cost FROM sets CROSS JOIN LATERAL
 pgr_dijkstraCost(travel_sql(sid,t,0,false),starts,ends,true) q
 JOIN lots p ON p.vertex_id=q.start_vid JOIN places s ON s.vertex_id=q.end_vid
 WHERE q.start_vid<>q.end_vid AND q.agg_cost<'Infinity'::float8
$$;

CREATE FUNCTION parking_choices(sid int,t int,party int,seat_count int,avoid_low boolean,facility int)
RETURNS TABLE(lot_id int,park_node bigint,shelter_id int,walk_node bigint,walk_m float8) LANGUAGE sql STABLE AS $$
 SELECT DISTINCT ON (p.id) p.id,p.vertex_id,s.id,s.vertex_id,l.walk_m
 FROM parking_links(sid,t) l JOIN v_parking p ON p.id=l.lot_id
 JOIN v_availability s ON s.id=l.shelter_id JOIN terrain h ON h.vertex_id=s.vertex_id
 JOIN car_profile c ON c.seats=seat_count
 WHERE (p.scenario_id,p.minute)=(sid,t) AND (s.scenario_id,s.minute)=(sid,t)
 AND (facility=0 OR p.id=facility) AND party BETWEEN 1 AND seat_count
 AND p.state='可用' AND p.inbound_dm>=c.min_dm AND s.available AND s.free>=party
 AND (NOT avoid_low OR (NOT p.low_ground AND h.relief_m > -2))
 ORDER BY p.id,l.walk_m,s.id
$$;

ALTER FUNCTION dashboard(int,int) RENAME TO dashboard_before_parking;
CREATE FUNCTION dashboard(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH links AS MATERIALIZED (SELECT * FROM parking_links(sid,t)),
 v AS MATERIALIZED (SELECT dashboard_before_parking(sid,t) obj)
 SELECT obj||jsonb_build_object(
  'shelters',coalesce((SELECT jsonb_agg(s-ARRAY['spaces','parked','parking','connected','drivable','inbound_dm'])
    FROM jsonb_array_elements(obj->'shelters') s),'[]'::jsonb),
  'lots',coalesce((SELECT jsonb_agg((to_jsonb(p)-'geom'-'footprint_geom')||
    jsonb_build_object('point',coords(p.geom),'shape',geo(p.footprint_geom),'available',p.state='可用',
    'links',coalesce((SELECT jsonb_agg(jsonb_build_object('id',shelter_id,'meters',round(walk_m))
       ORDER BY walk_m,shelter_id) FROM links WHERE lot_id=p.id),'[]'::jsonb)) ORDER BY p.id)
    FROM v_parking p WHERE scenario_id=sid AND minute=t),'[]'::jsonb)) FROM v
$$;

-- 分段规划。驾车里程预算只限到停车点；在同一停车点选择最近的可接收集合点。
ALTER FUNCTION plan_trip(int,int,float8,float8,int,int,int,boolean,int,int,int) RENAME TO plan_before_parking;
CREATE FUNCTION plan_trip(sid int,t int,x float8,y float8,party int,cars int,seats int,avoid_low boolean,
                          facility int DEFAULT 0,cutoff int DEFAULT 1,max_m int DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE v vertex%ROWTYPE; origin geometry=xy(x,y); result jsonb; min_width int;
BEGIN
 IF cars=0 THEN
  RETURN plan_before_parking(sid,t,x,y,party,0,seats,avoid_low,facility,cutoff,max_m);
 END IF;
 IF cars<>1 THEN RETURN jsonb_build_object('error','驾车仅支持一辆车'); END IF;
 SELECT c.min_dm INTO min_width FROM car_profile c WHERE c.seats=$7;
 IF min_width IS NULL THEN RETURN jsonb_build_object('error','车型无效'); END IF;
 IF party NOT BETWEEN 1 AND seats THEN
  RETURN jsonb_build_object('error',format('乘车人数须为 1 至 %s 人，含驾驶员',seats)); END IF;
 IF NOT (SELECT ST_Covers(geom,origin) FROM study_area) THEN RETURN jsonb_build_object('error','起点超出古城片区'); END IF;
 SELECT * INTO v FROM drive_vertex ORDER BY geom <-> origin,id LIMIT 1;
 IF v.id IS NULL OR NOT ST_DWithin(origin,v.geom,150) THEN RETURN jsonb_build_object('error','150 米内没有机动车道路'); END IF;
 IF EXISTS(SELECT 1 FROM backdrop WHERE kind='water' AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
  RETURN jsonb_build_object('error','起点或接入位置在湖面上'); END IF;
 IF EXISTS(SELECT 1 FROM inundation WHERE scenario_id=sid AND minute=t AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
  RETURN jsonb_build_object('error','起点或接入位置积水'); END IF;
 IF NOT EXISTS(SELECT 1 FROM v_drive_edge e WHERE (e.source=v.id OR e.target=v.id) AND e.width_dm>=min_width)
 THEN RETURN jsonb_build_object('error','起点所在道路估宽不足，请改选车型或起点'); END IF;
 WITH choices AS MATERIALIZED (
  SELECT * FROM parking_choices(sid,t,party,seats,avoid_low,facility)
 ), steps AS (
  SELECT r.end_vid,r.path_seq,r.cost,CASE WHEN r.node=e.source THEN e.geom ELSE ST_Reverse(e.geom) END g,
    nullif(e.name,'') road,e.width_dm,(e.cost<0 OR e.reverse_cost<0) oneway
  FROM pgr_dijkstra(travel_sql(sid,t,min_width,false),v.id,ARRAY(SELECT park_node FROM choices),true) r
  JOIN v_drive_edge e ON e.id=r.edge
 ), drive AS (
  SELECT end_vid,sum(cost) meters,ST_MakeLine(g ORDER BY path_seq) geom,
    array_remove(array_agg(road ORDER BY path_seq) FILTER(WHERE prev IS DISTINCT FROM road),NULL) roads,
    min(width_dm) narrow,coalesce(sum(cost) FILTER(WHERE oneway),0) one_m
  FROM (SELECT *,lag(road) OVER(PARTITION BY end_vid ORDER BY path_seq) prev FROM steps) q GROUP BY end_vid
  UNION ALL SELECT v.id,0::float8,v.geom,ARRAY[]::text[],NULL,0 WHERE EXISTS(SELECT 1 FROM choices WHERE park_node=v.id)
 ), matched AS MATERIALIZED (
  SELECT * FROM choices JOIN drive ON park_node=end_vid WHERE max_m IS NULL OR meters<=max_m
 ), walk AS (
  SELECT r.start_vid,ST_MakeLine(CASE WHEN r.node=e.source THEN e.geom ELSE ST_Reverse(e.geom) END ORDER BY path_seq) g
  FROM pgr_dijkstra(travel_sql(sid,t,0,false),ARRAY(SELECT park_node FROM matched),
    ARRAY(SELECT DISTINCT walk_node FROM matched),true) r
  JOIN matched m ON (r.start_vid,r.end_vid)=(m.park_node,m.walk_node) JOIN edge e ON e.id=r.edge
  GROUP BY r.start_vid
 )
 SELECT jsonb_agg(jsonb_build_object('id',p.id,'name',p.name,'parking',p.parking,'parking_after',p.parking-1,
   'line',geo(m.geom),'meters',round(m.meters),'roads',m.roads,'width_dm',m.narrow,'oneway_m',round(m.one_m),
   'elevation_m',p.elevation_m,'relief_m',p.relief_m,'walk_line',geo(w.g),'walk_m',round(m.walk_m),
   'walk_id',s.id,'walk_name',s.name,'free',s.free,'free_after',s.free-party,'total_m',round(m.meters+m.walk_m))
   ORDER BY m.meters+m.walk_m,m.walk_m,p.id)
 INTO result FROM matched m JOIN walk w ON w.start_vid=m.park_node
 JOIN v_parking p ON p.id=m.lot_id AND (p.scenario_id,p.minute)=(sid,t)
 JOIN v_shelter s ON s.id=m.shelter_id;
 IF result IS NULL THEN RETURN jsonb_build_object('error',CASE WHEN max_m IS NOT NULL
  THEN format('%s 米内没有符合条件的停车点',max_m) ELSE '未找到可停车并步行至集合点的路线' END); END IF;
 RETURN jsonb_build_object('point',coords(v.geom),'snap',round(ST_Distance(origin,v.geom)),'routes',result);
END $$;
CREATE OR REPLACE FUNCTION plan_drive(sid int,t int,x float8,y float8,party int,cars int)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT CASE WHEN cars<>1 THEN jsonb_build_object('error','驾车仅支持一辆车')
 ELSE plan_trip(sid,t,x,y,party,1,5,true) END
$$;
-- 多源反向最短路先取每个节点的最小代价，再按原子边从两端裁切并去重。
-- 未覆盖段只包含无积水且符合车型限制的道路，不含禁行路段。
CREATE OR REPLACE FUNCTION service_area(sid int,t int,facility int,budget int,party int,cars int,seats int,
                             avoid_low boolean,show_gap boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE min_width int=0; dests bigint[]; result jsonb;
BEGIN
 IF cars=1 THEN
  SELECT p.min_dm INTO min_width FROM car_profile p WHERE p.seats=$7;
  IF min_width IS NULL OR party NOT BETWEEN 1 AND seats THEN
   RETURN jsonb_build_object('error','请检查乘车人数和车型'); END IF;
  SELECT array_agg(park_node) INTO dests FROM parking_choices(sid,t,party,seats,avoid_low,facility);
 ELSIF cars=0 THEN
  SELECT array_agg(vertex_id) INTO dests FROM candidates(sid,t,party,0,seats,avoid_low,facility);
 ELSE
  RETURN jsonb_build_object('error','驾车仅支持一辆车');
 END IF;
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

