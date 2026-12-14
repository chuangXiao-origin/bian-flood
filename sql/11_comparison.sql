SET search_path=flood,public;

-- 仅用陆地路网节点的相对高差筛查。按 100 m 邻接距离分组，保留孤立节点。
CREATE OR REPLACE FUNCTION screen_terrain() RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH low AS MATERIALIZED (
  SELECT v.id,v.geom,t.elevation_m,t.nearby_m,t.relief_m FROM terrain t JOIN vertex v ON v.id=t.vertex_id
  JOIN study_area a ON ST_Covers(a.geom,v.geom)
  WHERE t.relief_m<=-2 AND NOT EXISTS(
   SELECT 1 FROM backdrop b WHERE b.kind='water' AND ST_Covers(b.geom,v.geom))
 ), candidates AS (
  SELECT l.*,ST_ClusterDBSCAN(l.geom,100,1) OVER(ORDER BY l.id) grp FROM low l
 ), clusters AS (
  SELECT grp,count(*) nodes,geo(ST_Collect(geom ORDER BY id)) shape FROM candidates GROUP BY grp
 ), samples AS (
  SELECT DISTINCT ON (grp) * FROM candidates ORDER BY grp,relief_m,elevation_m,id
 ), labels AS (
  SELECT s.id,s.elevation_m,s.nearby_m,s.relief_m,g.nodes,g.shape,coords(s.geom) point,
   n.name,round(ST_Distance(n.geom,s.geom)) offset_m
  FROM samples s JOIN clusters g USING(grp)
  LEFT JOIN LATERAL (
    SELECT name,geom FROM edge WHERE name<>'' ORDER BY geom <-> s.geom,id LIMIT 1
  ) n ON true
 )
 SELECT jsonb_build_object('scanned',(SELECT count(*) FROM terrain),'low',(SELECT count(*) FROM low),
  'groups',coalesce(
    jsonb_agg(to_jsonb(a) ORDER BY relief_m,nodes DESC,id),'[]'::jsonb)) FROM labels a
$$;
