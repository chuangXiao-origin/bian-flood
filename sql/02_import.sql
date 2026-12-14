-- source_file 为会话临时表，按 UTF-8 JSON 流式传参，无需服务器访问本机文件。
CREATE FUNCTION pg_temp.items(keyname text) RETURNS SETOF jsonb LANGUAGE sql AS $$
 SELECT jsonb_array_elements(doc->keyname) FROM source_file WHERE doc ? keyname
$$;
INSERT INTO study_area SELECT 1,'开封古城片区',
 ST_Transform(ST_MakeEnvelope((b->>0)::float8,(b->>1)::float8,(b->>2)::float8,(b->>3)::float8,4326),32650)
 FROM (SELECT doc->'bounds' b FROM source_file WHERE doc ? 'bounds') s;
INSERT INTO backdrop SELECT a->>0,a->>1,a->>2,ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(a->3),4326),32650))
 FROM pg_temp.items('backdrop') a;
INSERT INTO poi SELECT a->>0,a->>1,a->>2,xy((a->>3)::float8,(a->>4)::float8) FROM pg_temp.items('poi') a;
INSERT INTO vertex SELECT (a->>0)::bigint,xy((a->>1)::float8,(a->>2)::float8) FROM pg_temp.items('nodes') a;
INSERT INTO edge(way_id,source,target,name,kind,geom)
 SELECT (a->>0)::bigint,v.id,w.id,a->>3,a->>4,ST_MakeLine(v.geom,w.geom)
 FROM pg_temp.items('edge') a JOIN vertex v ON v.id=(a->>1)::bigint JOIN vertex w ON w.id=(a->>2)::bigint;
ANALYZE vertex;
ANALYZE edge;
ANALYZE backdrop;
INSERT INTO shelter(name,vertex_id,capacity,occupied,enabled)
 SELECT a->>0,(SELECT id FROM vertex ORDER BY geom <-> xy((a->>1)::float8,(a->>2)::float8) LIMIT 1),
 (a->>3)::integer,(a->>4)::integer,(a->>5)::bool FROM pg_temp.items('shelters') a;
CREATE TRIGGER shelter_audit AFTER INSERT OR UPDATE OR DELETE ON shelter FOR EACH ROW EXECUTE FUNCTION audit_shelter();
INSERT INTO scenario SELECT (a->>0)::int,a->>1,(a->>2)::numeric FROM pg_temp.items('scenarios') a;
INSERT INTO hydrograph SELECT (a->>0)::int,(a->>1)::numeric FROM pg_temp.items('curve') a;
-- 50 m 格心样本，不包含常年水面。人数为确定性模拟，非人口统计值。
CREATE TEMP TABLE dryland ON COMMIT DROP AS
 SELECT ST_Difference(a.geom,(SELECT ST_Union(geom) FROM backdrop WHERE kind='water' AND ST_Intersects(geom,a.geom))) geom FROM study_area a;
INSERT INTO demand(people,geom)
 SELECT 8+abs((17*i+31*j+i*j)%41), ST_Centroid(c.geom)
 FROM dryland d CROSS JOIN LATERAL ST_SquareGrid(50,d.geom) c WHERE ST_Covers(d.geom,ST_Centroid(c.geom));
-- 积水由 12_runoff.sql 导入全片区网格，不再生成旧版点位和椭圆。
ANALYZE demand;
ANALYZE poi;
ANALYZE site;
