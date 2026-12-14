-- 在原来的共享节点路网上建立机动车子图。方向以 OSM way 的节点序为准。
SET search_path=flood,public;
CREATE TABLE vehicle_way(
 way_id bigint PRIMARY KEY,
 direction smallint NOT NULL CHECK(direction IN (-1,0,1))
);
INSERT INTO vehicle_way SELECT (i->>0)::bigint,(i->>1)::smallint
 FROM source_file CROSS JOIN LATERAL jsonb_array_elements(doc->'vehicle') i;
CREATE VIEW v_drive_edge AS
 SELECT e.id,e.source,e.target,e.name,e.geom,e.cost AS length_m,
 CASE WHEN w.direction=-1 THEN -1 ELSE e.cost END AS cost,
 CASE WHEN w.direction=1 THEN -1 ELSE e.cost END AS reverse_cost
 FROM edge e JOIN vehicle_way w USING(way_id);
CREATE MATERIALIZED VIEW drive_vertex AS
 SELECT v.* FROM vertex v JOIN (
 SELECT source AS id FROM v_drive_edge UNION SELECT target FROM v_drive_edge) n USING(id);
CREATE UNIQUE INDEX drive_vertex_id ON drive_vertex(id);
CREATE INDEX drive_vertex_gix ON drive_vertex USING gist(geom);
ANALYZE vehicle_way;
ANALYZE drive_vertex;

ALTER TABLE shelter ADD COLUMN spaces integer NOT NULL DEFAULT 0 CHECK(spaces BETWEEN 0 AND 100000),
 ADD COLUMN parked integer NOT NULL DEFAULT 0 CHECK(parked BETWEEN 0 AND spaces);
-- 仅给原始未移动的场所设置推演车位，避免修改用户自定义的点或产生虚假业务日志。
ALTER TABLE shelter DISABLE TRIGGER shelter_audit;
UPDATE shelter s SET spaces=d.total,parked=d.used FROM (VALUES
 (6700942411,86,28),(6697895454,45,16),(6720456606,64,30),(6697895287,50,33),
 (6702598150,26,10),(6697895194,36,12),(6699466998,72,18),(6697895824,40,12),
 (6698263489,30,0),(6702598189,45,14),(6720455675,65,19)
) AS d(vid,total,used) JOIN drive_vertex v ON v.id=d.vid WHERE s.vertex_id=d.vid AND s.revision=1;
ALTER TABLE shelter ENABLE TRIGGER shelter_audit;

CREATE VIEW v_mobility AS
 SELECT a.*,s.spaces,s.parked,s.spaces-s.parked AS parking,
 d.id IS NOT NULL AS connected,
 a.available AND d.id IS NOT NULL AND s.spaces>s.parked AS drivable
 FROM v_availability a JOIN shelter s USING(id) LEFT JOIN drive_vertex d ON d.id=a.vertex_id;

-- 内部查询只拼接强类型整数。倒置有向边的代价，用于求到达指定避险点的服务范围。
CREATE FUNCTION network_sql(sid int,t int,driving boolean,inbound boolean DEFAULT false)
RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
 SELECT format('SELECT id,source,target,%s FROM flood.%s e WHERE NOT EXISTS
  (SELECT 1 FROM flood.wet_edge w WHERE w.scenario_id=%s AND w.minute=%s AND w.edge_id=e.id)',
 CASE WHEN NOT driving THEN 'cost,cost AS reverse_cost'
      WHEN inbound THEN 'reverse_cost AS cost,cost AS reverse_cost' ELSE 'cost,reverse_cost' END,
 CASE WHEN driving THEN 'v_drive_edge' ELSE 'edge' END,sid,t)
$$;

CREATE FUNCTION plan_drive(sid int,t int,x float8,y float8,party int,cars int)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE v drive_vertex%ROWTYPE; origin geometry=xy(x,y); ends bigint[]; result jsonb;
BEGIN
 IF cars<1 OR party<cars THEN RETURN jsonb_build_object('error','同行人数不能少于车辆数'); END IF;
 IF NOT (SELECT ST_Covers(geom,origin) FROM study_area) THEN RETURN jsonb_build_object('error','起点超出古城片区'); END IF;
 SELECT * INTO v FROM drive_vertex ORDER BY geom <-> origin,id LIMIT 1;
 IF v.id IS NULL OR NOT ST_DWithin(v.geom,origin,150) THEN
 RETURN jsonb_build_object('error','附近没有机动车道路，请重新选点'); END IF;
 IF EXISTS(SELECT 1 FROM backdrop WHERE kind='water' AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
 RETURN jsonb_build_object('error','起点或接入位置在水面上，请重新选点'); END IF;
 IF EXISTS(SELECT 1 FROM inundation WHERE scenario_id=sid AND minute=t
 AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
 RETURN jsonb_build_object('error','起点附近积水，请重新选点'); END IF;
 SELECT array_agg(vertex_id) INTO ends FROM v_mobility
 WHERE scenario_id=sid AND minute=t AND drivable AND free>=party AND parking>=cars;
 IF ends IS NULL THEN RETURN jsonb_build_object('error','没有同时满足人数和车位需求的避险点'); END IF;
 WITH steps AS (
  SELECT r.end_vid,r.path_seq,r.cost,CASE WHEN r.node=e.source THEN e.geom ELSE ST_Reverse(e.geom) END g,
  NULLIF(e.name,'') road FROM pgr_dijkstra(network_sql(sid,t,true),v.id,ends,true) r JOIN edge e ON e.id=r.edge
 ), paths AS (
  SELECT end_vid,sum(cost) meters,ST_MakeLine(g ORDER BY path_seq) geom,
  array_remove(array_agg(road ORDER BY path_seq) FILTER(WHERE prev IS DISTINCT FROM road),NULL) roads
  FROM (SELECT *,lag(road) OVER(PARTITION BY end_vid ORDER BY path_seq) prev FROM steps) q GROUP BY end_vid
  UNION ALL SELECT v.id,0::float8,v.geom,ARRAY[]::text[] WHERE v.id=ANY(ends)
 )
 SELECT jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'free',s.free,'parking',s.parking,
 'line',geo(a.geom),'meters',round(a.meters),'roads',a.roads) ORDER BY a.meters,s.id)
 INTO result FROM paths a JOIN v_mobility s ON s.vertex_id=a.end_vid AND s.scenario_id=sid AND s.minute=t;
 IF result IS NULL THEN RETURN jsonb_build_object('error','当前没有可达的停车避险点'); END IF;
 RETURN jsonb_build_object('point',coords(v.geom),'routes',result,'eligible',cardinality(ends));
END $$;

-- 就地计算每条道路中能在限定里程内抵达场所的部分，避免把往返方向或两端重叠部分重复计算。
CREATE FUNCTION coverage(sid int,t int,facility int,budget int,driving boolean)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH src AS (SELECT vertex_id FROM v_mobility WHERE scenario_id=sid AND minute=t AND id=facility
 AND available AND (NOT driving OR drivable)),
 tree AS MATERIALIZED (
 SELECT q.node,q.agg_cost FROM src s CROSS JOIN LATERAL
 pgr_drivingDistance(network_sql(sid,t,driving,true),s.vertex_id,budget,true) q
 ), roads AS (
 SELECT id,source,target,name,geom,length_m,cost,reverse_cost FROM v_drive_edge WHERE driving
 UNION ALL SELECT id,source,target,name,geom,cost,cost,cost FROM edge WHERE NOT driving
 ), portions AS (
 SELECT e.id,e.name,e.geom,
 CASE WHEN e.reverse_cost>=0 AND a.node IS NOT NULL THEN least(1,(budget-a.agg_cost)/e.length_m) ELSE 0 END lo,
 CASE WHEN e.cost>=0 AND b.node IS NOT NULL THEN least(1,(budget-b.agg_cost)/e.length_m) ELSE 0 END hi
 FROM roads e LEFT JOIN tree a ON a.node=e.source LEFT JOIN tree b ON b.node=e.target
 WHERE (a.node IS NOT NULL OR b.node IS NOT NULL) AND NOT EXISTS (
 SELECT 1 FROM wet_edge w WHERE w.scenario_id=sid AND w.minute=t AND w.edge_id=e.id)
 ), parts AS (
 SELECT name,geom FROM portions WHERE lo+hi>=1
 UNION ALL SELECT name,ST_LineSubstring(geom,0,lo) FROM portions WHERE lo+hi<1 AND lo>0
 UNION ALL SELECT name,ST_LineSubstring(geom,1-hi,1) FROM portions WHERE lo+hi<1 AND hi>0
 ), grouped AS (
 SELECT name,sum(ST_Length(geom)) m,ST_LineMerge(ST_Collect(geom)) g FROM parts GROUP BY name
 )
 SELECT jsonb_build_object('km',round(coalesce(sum(m),0)::numeric/1000,2),
 'streets',coalesce(jsonb_agg(jsonb_build_object('name',coalesce(nullif(name,''),'未命名道路'),
 'meters',round(m),'shape',geo(g)) ORDER BY name='',m DESC,name),'[]'::jsonb)) FROM grouped
$$;
