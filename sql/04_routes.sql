-- pgRouting 内部 SQL 的动态项均为整型，路径按遍历方向恢复几何。
CREATE FUNCTION path_options(start_id bigint, ends bigint[],sid int,t int,cutoff int)
RETURNS TABLE(dest bigint,meters float8,geom geometry,roads text[],wet_count bigint)
LANGUAGE sql STABLE AS $$
 WITH steps AS (
 SELECT r.end_vid,r.path_seq,r.cost,CASE WHEN r.node=e.source THEN e.geom ELSE ST_Reverse(e.geom) END g,
 NULLIF(e.name,'') road,(w.edge_id IS NOT NULL) wet
 FROM pgr_dijkstra(format(
 'SELECT id,source,target,cost FROM flood.edge e WHERE NOT EXISTS
 (SELECT 1 FROM flood.wet_edge w WHERE w.edge_id=e.id AND w.scenario_id=%s AND w.minute=%s AND w.depth_cm >= %s)',sid,t,cutoff),
 start_id,ends,false) r JOIN edge e ON e.id=r.edge
 LEFT JOIN wet_edge w ON w.scenario_id=sid AND w.minute=t AND w.edge_id=e.id
 )
 SELECT end_vid,sum(cost),ST_MakeLine(g ORDER BY path_seq),
 array_remove(array_agg(road ORDER BY path_seq) FILTER(WHERE prev IS DISTINCT FROM road),NULL),count(*) FILTER(WHERE wet)
 FROM (SELECT *,lag(road) OVER(PARTITION BY end_vid ORDER BY path_seq) prev FROM steps) s GROUP BY end_vid
 UNION ALL SELECT id,0::float8,geom,ARRAY[]::text[],0::bigint FROM vertex WHERE id=start_id AND id=ANY(ends)
$$;

CREATE FUNCTION plan_route(sid int,t int,x float8,y float8,cutoff int,party int)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE v vertex%ROWTYPE; origin geometry=xy(x,y); ends bigint[]; result jsonb; snap float8;
BEGIN
 IF NOT (SELECT ST_Covers(geom,origin) FROM study_area) THEN RETURN jsonb_build_object('error','起点超出古城研究窗口，请重新选点'); END IF;
 IF EXISTS(SELECT 1 FROM backdrop WHERE kind='water' AND ST_Covers(geom,origin)) THEN
 RETURN jsonb_build_object('error','起点位于湖面，请在陆地道路附近选点'); END IF;
 SELECT * INTO v FROM vertex ORDER BY geom <-> origin LIMIT 1;
 snap=ST_Distance(v.geom,origin);
 IF snap>250 THEN RETURN jsonb_build_object('error','距路网超过 250 米，请靠近道路选点'); END IF;
 IF EXISTS(SELECT 1 FROM inundation WHERE scenario_id=sid AND minute=t AND depth_cm>=cutoff
 AND ST_Intersects(geom,ST_MakeLine(origin,v.geom))) THEN
 RETURN jsonb_build_object('error','起点或吸附段位于本情景的禁行区，无法计算，请另选起点'); END IF;
 SELECT array_agg(vertex_id) INTO ends FROM v_availability WHERE scenario_id=sid AND minute=t AND available AND free>=party;
 IF ends IS NULL THEN RETURN jsonb_build_object('error','没有余量满足当前人数的可用避险点'); END IF;
 WITH safe AS MATERIALIZED (SELECT * FROM path_options(v.id,ends,sid,t,cutoff)),
 base AS MATERIALIZED (SELECT * FROM path_options(v.id,ends,sid,t,10000))
 SELECT jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'free',s.free,'line',geo(a.geom),
 'meters',round(a.meters),'roads',a.roads,'wet',a.wet_count,'standard',geo(b.geom),
 'regular',round(b.meters),'regularWet',b.wet_count) ORDER BY a.meters,s.id)
 INTO result FROM safe a JOIN v_shelter s ON s.vertex_id=a.dest JOIN base b ON b.dest=a.dest;
 IF result IS NULL THEN RETURN jsonb_build_object('error','按当前封边规则，起点无法到达任何可用避险点'); END IF;
 RETURN jsonb_build_object('point',coords(v.geom),'snap',round(snap),'routes',result,
 'blocked',(SELECT count(*) FROM wet_edge WHERE scenario_id=sid AND minute=t AND depth_cm>=cutoff),
 'eligible',cardinality(ends));
END $$;

CREATE FUNCTION reachable(sid int,t int,facility int,budget int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH src AS (SELECT * FROM v_availability WHERE scenario_id=sid AND minute=t AND id=facility AND available),
 tree AS MATERIALIZED (
 SELECT q.node,q.agg_cost FROM src s CROSS JOIN LATERAL pgr_drivingDistance(format(
 'SELECT id,source,target,cost FROM flood.edge e WHERE NOT EXISTS
 (SELECT 1 FROM flood.wet_edge w WHERE w.edge_id=e.id AND w.scenario_id=%s AND w.minute=%s)',sid,t),s.vertex_id,budget,false) q
 ), lines AS (
 SELECT e.geom FROM edge e JOIN tree a ON a.node=e.source JOIN tree b ON b.node=e.target
 WHERE a.agg_cost+b.agg_cost+e.cost<=2*budget AND NOT EXISTS(
 SELECT 1 FROM wet_edge w WHERE w.scenario_id=sid AND w.minute=t AND w.edge_id=e.id)
 )
 SELECT jsonb_build_object('shape',geo(ST_LineMerge(ST_Collect(geom))),'km',round(sum(ST_Length(geom))::numeric/1000,2),
 'count',(SELECT count(*) FROM tree),'edges',count(*)) FROM lines
$$;
