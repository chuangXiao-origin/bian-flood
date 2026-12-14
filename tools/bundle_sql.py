"""打包单文件 SQL。输入仅为本项目静态种子，外部上传数据不走此路径。"""
from pathlib import Path
import json
base=Path(__file__).resolve().parents[1]
sql=base/'sql'
chunks=['''-- 汴安教学数据库。仅在空白课程数据库上运行，需本机 PostGIS 3.1+ 与 pgRouting 3.x。
-- © OpenStreetMap contributors, ODbL 1.0. https://www.openstreetmap.org/copyright
-- 模拟积水与场所只用于教学。首次导入后执行 sql/06_demo.sql。
BEGIN;
SET client_encoding='UTF8';''',(sql/'01_schema.sql').read_text('utf8'),
        'CREATE TEMP TABLE source_file(doc jsonb) ON COMMIT DROP;']
for name in ['kaifeng','exercise','vehicle','access','parking','grid','runs']:
    item=(base/'data'/(name+'.json')).read_text('utf8')
    json.loads(item)
    assert '$seed$' not in item
    chunks.append('INSERT INTO source_file VALUES($seed$'+item+'$seed$::jsonb);')
for name in ['02_import','03_analysis','04_routes','07_mobility','08_sites','09_access','10_parking','11_comparison','12_runoff','13_delta','14_accounts']:
    chunks.append((sql/(name+'.sql')).read_text('utf8'))
chunks+=['COMMIT;','SELECT * FROM flood.impact WHERE minute=90 ORDER BY scenario_id;']
(sql/'完整建库_含数据.sql').write_text('\n'.join(chunks)+'\n',encoding='utf8')
