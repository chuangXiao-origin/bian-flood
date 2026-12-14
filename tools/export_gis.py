"""从本机专用实例导出课堂 GeoPackage，无需在外部 GIS 中保存连接口令。"""
from pathlib import Path
import sys,os,subprocess,sqlite3
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db import PORT,ROOT,RUNTIME,setup
if os.getenv('BIAN_DSN'):raise SystemExit("此快照脚本只读取项目专用实例。")
setup()
qgis=Path(os.getenv('QGIS_HOME','D:/QGIS'))
folder=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'GIS'
folder.mkdir(exist_ok=True)
target=folder/'Kaifeng.gpkg'
if target.exists():raise SystemExit(f'{target} 已存在，请指定新的导出目录。')
env=dict(os.environ,PGPASSWORD=(RUNTIME/'local.key').read_text().strip(),PROJ_DATA=str(qgis/'share/proj'),GDAL_DATA=str(qgis/'share/gdal'),PGOPTIONS='-c search_path=flood,public',PGCLIENTENCODING='UTF8')
src=f"PG:host=127.0.0.1 port={PORT} user=river dbname=postgres"
layers=[
 ('study_area','POLYGON','SELECT * FROM flood.study_area'),
 ('water','MULTIPOLYGON',"""SELECT osm_key,name,ST_Multi(ST_CollectionExtract(ST_Intersection(b.geom,a.geom),3))::geometry(MultiPolygon,32650) geom
  FROM flood.backdrop b CROSS JOIN (SELECT geom FROM flood.study_area) a
  WHERE b.kind='water' AND ST_Intersects(b.geom,a.geom) AND ST_Area(ST_Intersection(b.geom,a.geom))>0"""),
 ('road_node','POINT','SELECT * FROM flood.vertex'),
 ('road','LINESTRING','SELECT * FROM flood.edge'),
 ('poi','POINT','SELECT * FROM flood.poi'),
 ('population_sim','POINT','SELECT * FROM flood.demand'),
 ('grid_s2_t90','MULTIPOLYGON',"""SELECT c.id,c.z elevation_m,c.cover,
  c.drain_ratio*s.drain AS drain_mm_h,c.shore_m,f.depths[c.id+1]/10. AS depth_cm,c.geom
  FROM flood.flow_cell c CROSS JOIN flood.footprint f JOIN flood.storm s USING(scenario_id)
  WHERE f.scenario_id=2 AND f.minute=90"""),
 ('flood_all_sim','MULTIPOLYGON','SELECT * FROM flood.inundation'),
 ('flood_s2_t90','MULTIPOLYGON',"SELECT site_id,name,depth_mm/10. AS depth_cm,CASE WHEN depth_mm>=300 THEN '高' WHEN depth_mm>=150 THEN '中' ELSE '低' END risk,geom FROM flood.pond WHERE scenario_id=2 AND minute=90"),
 ('site_sim','POINT','SELECT site_id,name,depth_mm/10. AS depth_cm,center_pt AS geom FROM flood.pond WHERE scenario_id=2 AND minute=90'),
 ('closed_s2_t90','LINESTRING','SELECT e.id,e.name,w.depth_cm,e.geom FROM flood.edge e JOIN flood.wet_edge w ON w.edge_id=e.id WHERE w.scenario_id=2 AND w.minute=90'),
 ('shelter_s2_t90','POINT','SELECT id,name,capacity,occupied,free,state,geom FROM flood.v_availability WHERE scenario_id=2 AND minute=90'),
 ('route_demo','LINESTRING',"""WITH r AS (SELECT a FROM jsonb_array_elements(flood.plan_route(2,90,114.3419784,34.7964275,1,1)->'routes') a WHERE a->>'name'='迎宾路集合点')
 SELECT '常规' AS name,(a->>'regular')::int meters,ST_Transform(ST_GeomFromGeoJSON(a->'standard'),32650)::geometry(LineString,32650) geom FROM r
 UNION ALL SELECT '绕行',(a->>'meters')::int,ST_Transform(ST_GeomFromGeoJSON(a->'line'),32650)::geometry(LineString,32650) FROM r""")
]
for i,(n,g,sql) in enumerate(layers):
    cmd=[str(qgis/'bin/ogr2ogr.exe'),'-f','GPKG']
    if i:cmd+=['-update']
    cmd+=[str(target),src,'-nln',n,'-nlt',g,'-a_srs','EPSG:32650','-lco','SPATIAL_INDEX=YES','-sql',sql]
    subprocess.run(cmd,env=env,check=True)
with sqlite3.connect(target) as c:
    assert c.execute('pragma integrity_check').fetchone()==('ok',)
    assert c.execute('select count(*) from gpkg_geometry_columns where srs_id=32650').fetchone()==(len(layers),)
    for n,g,sql in layers:
        count=c.execute('select count(*) from '+n).fetchone()[0]
        print(n,g,count)
        assert c.execute("select count(*) from sqlite_master where name like ?",('rtree_'+n+'_geom',)).fetchone()[0]
    assert c.execute("select count(*) from route_demo").fetchone()[0] in (0,2)
    assert c.execute("select count(*) from site_sim").fetchone()==c.execute("select count(*) from flood_s2_t90").fetchone()
    c.execute("CREATE UNIQUE INDEX flood_scenario_minute_site ON flood_all_sim(scenario_id,minute,site_id)")
    c.execute("CREATE UNIQUE INDEX flood_pond_id ON flood_s2_t90(site_id)")
    c.execute("CREATE UNIQUE INDEX flood_peak_id ON site_sim(site_id)")
    c.execute("UPDATE gpkg_contents SET description='© OpenStreetMap contributors, ODbL 1.0. Training scenario only. No operational use.'")
