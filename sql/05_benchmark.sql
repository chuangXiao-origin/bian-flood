-- 仅复制实际研究区顶点，不改变正式表。两组 SQL 及参数完全相同。
CREATE TEMP TABLE bench_vertex ON COMMIT DROP AS SELECT id,geom FROM vertex ORDER BY id;
ANALYZE bench_vertex;
-- @query
SELECT id FROM bench_vertex
WHERE ST_DWithin(geom,xy(114.35005,34.79471),300);
-- @index
CREATE INDEX bench_vertex_gix ON bench_vertex USING gist(geom);
ANALYZE bench_vertex;
