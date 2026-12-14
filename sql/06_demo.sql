-- 课堂演示，基准情景 2，第 90 分钟。
SET search_path=flood,public;

-- 积水区与道路相交
SELECT i.name AS 积水区,i.depth_cm AS 最大水深厘米,
 count(*) AS 相交边数,round(sum(ST_Length(ST_Intersection(e.geom,i.geom)))::numeric,1) AS 受淹米数
FROM v_exposure i JOIN edge e ON ST_Intersects(i.geom,e.geom)
WHERE i.scenario_id=2 AND i.minute=90
GROUP BY i.site_id,i.name,i.depth_cm ORDER BY 2 DESC;

-- 鼓楼 800 米内可用避险点
SELECT name AS 名称,free AS 余量,round(ST_Distance(geom,xy(114.35005,34.79471))) AS 距离米
FROM v_availability WHERE scenario_id=2 AND minute=90 AND available
AND ST_DWithin(geom,xy(114.35005,34.79471),800) ORDER BY 3;

-- 模拟人口暴露统计
SELECT count(*) AS 暴露样点数,coalesce(sum(people),0) AS 模拟人数
FROM demand d JOIN footprint f ON ST_Covers(f.geom,d.geom)
WHERE scenario_id=2 AND minute=90;

-- 受影响的学校与医疗点
SELECT p.name AS 名称,p.kind AS 分类,i.name AS 积水区,i.depth_cm AS 区内最大水深厘米
FROM poi p JOIN v_exposure i ON ST_Covers(i.geom,p.geom)
WHERE i.scenario_id=2 AND i.minute=90 AND p.kind IN ('学校','医疗') ORDER BY 4 DESC;

-- 距离鼓楼最近的道路节点
SELECT id AS 节点编号,round((geom <-> xy(114.35005,34.79471))::numeric,1) AS 距离米,
ST_AsText(ST_Transform(geom,4326),6) AS 经纬度
FROM vertex ORDER BY geom <-> xy(114.35005,34.79471) LIMIT 8;

-- 先看控制变量，再看同一目标的绕行。
SELECT s.scenario_id,s.rain,s.drain,f.balance FROM storm s JOIN footprint f USING(scenario_id) WHERE minute=90;
SELECT site_id,name,depth_mm/10. AS 最大水深厘米,round(ST_Area(geom)) AS 平方米 FROM pond
 WHERE scenario_id=2 AND minute=90 ORDER BY depth_mm DESC,site_id LIMIT 5;
SELECT * FROM impact WHERE minute=90 ORDER BY scenario_id;
SELECT a->>'name' AS 目的地,a->>'regular' AS 常规米,a->>'meters' AS 绕行米,
       a->>'regularWet' AS 常规涉水边,a->>'wet' AS 避险涉水边
FROM jsonb_array_elements(plan_route(2,90,114.3419784,34.7964275,1,1)->'routes') a;
SELECT a->>'name' AS 停车场,a->>'meters' AS 驾车米,a->>'parking' AS 剩余车位,
 a->>'walk_name' AS 集合点,a->>'walk_m' AS 步行米,a->>'total_m' AS 总米数
FROM jsonb_array_elements(plan_drive(2,90,114.3408301,34.803244,4,1)->'routes') a;
SELECT name,elevation_m,nearby_m,relief_m,low_ground,inbound_dm FROM v_access
 WHERE scenario_id=2 AND minute=90 ORDER BY relief_m,id;
SELECT * FROM v_vehicle_impact WHERE minute=90 ORDER BY scenario_id;
SELECT service_area(2,90,0,800,4,1,5,true,false)-'streets' AS 联合驾车覆盖;
SELECT coverage(2,90,114,800,true)-'streets' AS 入向驾车覆盖;
SELECT service_area(2,90,1,500,2,0,5,true,false)-'streets' AS 龙亭北步行覆盖;
SELECT reachable(2,90,8,800)-'shape' AS 完整可达边;
SELECT inspect_region(2,90,114.35005,34.79471,800,NULL,NULL)-'shape'-'items' AS 鼓楼周边;
SELECT compare_impact(2,90,1,90)->'metrics' AS 全片区强降雨与一般降雨对比;
SELECT compare_impact(2,90,2,60,800,114.35005,34.79471)->'metrics' AS 鼓楼周边半小时变化;
SELECT p->>'name' AS 新增受影响设施,p->>'kind' AS 类别 FROM
 jsonb_array_elements(compare_impact(2,90,1,90)->'places') p
 WHERE (p->>'active')::bool AND NOT (p->>'was_wet')::bool;
SELECT screen_terrain()-'groups' AS 路网低处筛查;
SELECT count(DISTINCT component) AS 连通分量 FROM pgr_connectedComponents('SELECT id,source,target,cost FROM flood.edge');
EXPLAIN (ANALYZE,BUFFERS) SELECT id FROM vertex WHERE ST_DWithin(geom,xy(114.35005,34.79471),300);
