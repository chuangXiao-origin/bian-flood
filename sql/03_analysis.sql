-- 汇总前先合并面，避免重叠区被重复计数。零时刻保留空面。
CREATE MATERIALIZED VIEW footprint AS
 SELECT s.id scenario_id,h.minute,COALESCE(ST_Union(i.geom),ST_GeomFromText('MULTIPOLYGON EMPTY',32650)) geom
 FROM scenario s CROSS JOIN hydrograph h LEFT JOIN inundation i ON (i.scenario_id,i.minute)=(s.id,h.minute)
 GROUP BY s.id,h.minute;
CREATE UNIQUE INDEX footprint_pk ON footprint(scenario_id,minute);
-- 受水影响的原子边。最大深度用于封边，统计长度另按裁剪几何计算。
CREATE MATERIALIZED VIEW wet_edge AS
 SELECT i.scenario_id,i.minute,e.id edge_id,max(depth_cm) depth_cm
 FROM inundation i JOIN edge e ON ST_Intersects(i.geom,e.geom)
 GROUP BY i.scenario_id,i.minute,e.id;
CREATE UNIQUE INDEX wet_edge_pk ON wet_edge(scenario_id,minute,edge_id);
CREATE INDEX wet_edge_depth ON wet_edge(scenario_id,minute,depth_cm);
CREATE MATERIALIZED VIEW impact AS
 SELECT f.scenario_id,f.minute,round(ST_Area(f.geom)::numeric/1e6,3) area,
 COALESCE((SELECT sum(people) FROM demand WHERE ST_Covers(f.geom,geom)),0) people,
 round(COALESCE((SELECT sum(ST_Length(ST_Intersection(f.geom,e.geom))) FROM edge e WHERE ST_Intersects(f.geom,e.geom)),0)::numeric/1000,2) km,
 (SELECT count(*) FROM wet_edge w WHERE (w.scenario_id,w.minute)=(f.scenario_id,f.minute)) affected,
 (SELECT count(*) FROM poi p WHERE ST_Covers(f.geom,p.geom) AND kind IN ('医疗','学校')) facilities
 FROM footprint f;
CREATE UNIQUE INDEX impact_pk ON impact(scenario_id,minute);

CREATE VIEW v_shelter AS
 SELECT s.*,v.geom,s.capacity-s.occupied free FROM shelter s JOIN vertex v ON v.id=s.vertex_id;
CREATE VIEW v_availability AS
 SELECT f.scenario_id,f.minute,s.*,(s.enabled AND s.free>0 AND NOT ST_Covers(f.geom,s.geom)) available,
 CASE WHEN NOT s.enabled THEN '暂停开放' WHEN s.free=0 THEN '已满员'
 WHEN ST_Covers(f.geom,s.geom) THEN '积水影响' ELSE '可用' END state
 FROM footprint f CROSS JOIN v_shelter s;
CREATE VIEW v_exposure AS
 SELECT i.scenario_id,i.minute,i.site_id,p.name,i.depth_cm,i.geom,p.geom center_pt,
 CASE WHEN depth_cm>=30 THEN '高' WHEN depth_cm>=15 THEN '中' ELSE '低' END risk
 FROM inundation i JOIN site p ON p.id=i.site_id;

CREATE FUNCTION overview(sid int,t int) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object(
 'metrics',(SELECT to_jsonb(m) FROM impact m WHERE (scenario_id,minute)=(sid,t)),
 'trend',(SELECT jsonb_agg(to_jsonb(m) ORDER BY minute) FROM impact m WHERE scenario_id=sid),
 'sites',(SELECT jsonb_agg(jsonb_build_object('id',p.id,'name',p.name,'point',coords(p.geom),
 'depth',COALESCE(i.depth_cm,0),'shape',geo(i.geom),'area',round(ST_Area(i.geom)),
 'risk',COALESCE(i.risk,'无'),'series',(SELECT jsonb_agg(COALESCE(k.depth_cm,0) ORDER BY h.minute)
 FROM hydrograph h LEFT JOIN inundation k ON (k.scenario_id,k.minute,k.site_id)=(sid,h.minute,p.id)))
 ORDER BY i.depth_cm DESC,p.id) FROM site p LEFT JOIN v_exposure i ON (i.scenario_id,i.minute,i.site_id)=(sid,t,p.id)),
 'shelters',COALESCE((SELECT jsonb_agg((to_jsonb(a)-'geom')||jsonb_build_object('point',coords(geom)) ORDER BY id)
 FROM v_availability a WHERE (scenario_id,minute)=(sid,t)),'[]'::jsonb))
$$;

-- 圆形缓冲或矩形框选。缓冲检索的距离精判用 ST_DWithin，范围量算用缓冲多边形。
CREATE FUNCTION inspect_region(sid int,t int,x float8,y float8,r float8,x2 float8,y2 float8)
RETURNS jsonb LANGUAGE sql STABLE AS $$
 WITH region AS (
 SELECT ST_Intersection(a.geom,CASE WHEN r>0 THEN ST_Buffer(xy(x,y),r,48)
 ELSE ST_Transform(ST_MakeEnvelope(least(x,x2),least(y,y2),greatest(x,x2),greatest(y,y2),4326),32650) END) geom
 FROM study_area a
 ), pts AS (
 SELECT '避险点' kind,name,geom,state info,id FROM v_availability WHERE (scenario_id,minute)=(sid,t)
 UNION ALL SELECT '积水点',name,center_pt,depth_cm||' cm',site_id FROM v_exposure WHERE (scenario_id,minute)=(sid,t)
 UNION ALL SELECT kind,name,geom,''::text,NULL::int FROM poi WHERE kind IN ('学校','医疗','地标')
 ), found AS (
 SELECT p.*,round(ST_Distance(p.geom,xy(x,y))) dist FROM pts p CROSS JOIN region a
 WHERE CASE WHEN r>0 THEN ST_DWithin(p.geom,xy(x,y),r) ELSE ST_Covers(a.geom,p.geom) END
 ), flooded AS (SELECT ST_Intersection(a.geom,f.geom) geom FROM region a CROSS JOIN footprint f WHERE (scenario_id,minute)=(sid,t))
 SELECT jsonb_build_object('shape',geo(a.geom),'area',round(ST_Area(a.geom)),'wet',round(ST_Area(w.geom)),
 'people',COALESCE((SELECT sum(people) FROM demand d WHERE ST_Covers(w.geom,d.geom)),0),
 'km',round(COALESCE((SELECT sum(ST_Length(ST_Intersection(e.geom,w.geom))) FROM edge e WHERE ST_Intersects(e.geom,w.geom)),0)::numeric/1000,3),
 'items',COALESCE((SELECT jsonb_agg((to_jsonb(p)-'geom')||jsonb_build_object('point',coords(p.geom)) ORDER BY dist,name) FROM found p),'[]'::jsonb))
 FROM region a CROSS JOIN flooded w
$$;
