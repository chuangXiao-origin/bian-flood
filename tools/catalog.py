"""从系统目录导出字段、约束、索引、视图和示例。"""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db import DB,ROOT,setup
from server import EXAMPLES

labels={
 'app_user':('本机普通用户','账号编号/账号/不区分大小写的唯一键/加盐密码摘要/是否启用/创建时间/会话与编辑版本'),
 'study_area':('教学研究窗口','编号/片区名称/窗口面'),
 'backdrop':('底图及常年水面','来源键/原地名/符号类别/背景线或面'),
 'poi':('地名和设施代表点','来源键/名称/分类/代表位置'),
 'vertex':('步行路网节点','OSM 节点号/节点位置'),
 'edge':('步行路网原子边','边号/原始道路线号/起点号/终点号/路名/道路类别/边几何/投影长度（米）'),
 'vehicle_way':('机动车通行规则','OSM 道路号/方向（0 双向，1 正向，-1 反向）/估算通行宽度（分米）'),
 'terrain':('节点地表高程','OSM 节点号/邻近 3×3 栅格中位数（米）/周边约 300 米中位数（米）/相对周边高度（米）'),
 'car_profile':('车型推演参数','含驾驶员座位数/最小通行宽度（分米）'),
 'parking_lot':('车辆停车场','编号/OSM 源线号/停车接入节点/推演标签/总车位/已停车辆/开放状态/版本号/停车范围'),
 'shelter':('模拟避险点','点号/唯一名称/吸附节点号/总容量（人）/已用（人）/是否开放/乐观锁版本/总车位（个）/已停车（辆）'),
 'change_log':('维护审计快照','日志号/操作时间/操作类型/操作前记录/操作后记录/业务对象'),
 'scenario':('降雨情景','情景号/情景名称/旧版强度系数（归档）'),
 'hydrograph':('时间曲线','降雨后分钟数/旧版时间系数（归档）'),
 'site':('历史积水点（仅旧库保留）','点号/模拟位置名/基准峰深（厘米）/长半轴（米）/短半轴（米）/旋转角（度）/中心位置/乐观锁版本'),
 'flow_cell':('陆地网格','网格编号/地表高程（米）/地类代码/排水倍率/岸线长度（米）/陆地范围'),
 'storm':('模拟参数','情景号/六段雨量（毫米）/基准排水能力（毫米每小时）/版本号/统计下限（毫米）'),
 'footprint':('分时积水范围','情景号/时间（分）/积水并集/水量平衡及区数/全栅格水深（毫米）/分级积水面'),
 'inundation':('积水网格','情景号/时间（分）/网格编号/连通区号/整厘米水深/毫米水深/裁剪后网格面'),
 'pond':('积水连通区','情景号/时间（分）/最深格编号/附近道路名/整厘米最大深度/积水范围/最深格代表点/最大深度（毫米）'),
 'wet_edge':('受淹道路','情景号/时间（分）/路网边号/最大整厘米水深/受淹部分'),
 'impact':('影响统计','情景号/时间（分）/积水面积（平方公里）/影响人口/受淹道路（公里）/受影响边数/学校和医疗点数/受影响车辆/受淹机动车道（公里）'),
 'demand':('50 米格心暴露样本','样本号/模拟人数/格心位置/模拟停放车辆数')
}
def build():
    setup()
    md=['# 汴安空间数据库数据字典','','模式为 flood。所有空间列采用 EPSG:32650，以米为单位。接口经纬度最多保留 7 位小数，仅表示输出精度。','','smallint、integer 和 bigint 分别占 2、4 和 8 字节，numeric(4,2) 共 4 位，含 2 位小数。text 为变长文本。timestamptz 按 Asia/Shanghai 显示。']
    catalog={}
    with DB() as c:
        for name,(title,fields) in labels.items():
            cols=c.run("""SELECT attname,format_type(atttypid,atttypmod),CASE WHEN attnotnull THEN '否' ELSE '是' END,
            coalesce(pg_get_expr(adbin,adrelid),'—') FROM pg_attribute a LEFT JOIN pg_attrdef d
            ON a.attrelid=d.adrelid AND a.attnum=d.adnum WHERE attrelid=$1::regclass AND attnum>0 AND NOT attisdropped ORDER BY attnum""",name)
            cons=c.run("SELECT conname,pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid=$1::regclass ORDER BY contype,conname",name)
            md+=['',f'## {name}　{title}','','字段 | 类型与精度 | 允许空值 | 默认值或生成式 | 含义','---|---|---|---|---']
            assert len(cols)==len(fields.split('/'))
            columns=[[*col,m] for col,m in zip(cols,fields.split('/'))]
            md+=[' | '.join(row) for row in columns]
            catalog[name]=dict(title=title,cols=columns,constraints=cons)
            md+=['','~~~sql',*[a+'  '+b for a,b in cons],'~~~']
        for name,sql in [('索引',"SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='flood' order by tablename,indexname"),
                         ('统计视图与物化视图',"SELECT relname,pg_get_viewdef(oid,true) FROM pg_class WHERE relnamespace='flood'::regnamespace AND relkind IN ('v','m') ORDER BY relname")]:
            md+=['','## '+name,'','~~~sql']
            for a,b in c.run(sql):md+=['-- '+a,b]
            md+=['~~~']
        data=c.json("select jsonb_agg(to_jsonb(i) order by scenario_id,minute) from (select * from impact) i")
    for name,value in [('数据字典.md','\n'.join(md)+'\n'),('字段目录.json',json.dumps(catalog,ensure_ascii=False,indent=2)),('情景汇总.json',json.dumps(data,ensure_ascii=False,indent=2))]:
        (ROOT/'docs'/name).write_text(value,'utf8')
    queries=['-- 课堂演示，基准情景 2，第 90 分钟。','SET search_path=flood,public;']
    for name,sql in EXAMPLES:queries+=['','-- '+name,sql.replace('$1','2').replace('$2','90')+';']
    queries+=['',"""-- 先看控制变量，再看同一目标的绕行。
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
"""]
    (ROOT/'sql/06_demo.sql').write_text('\n'.join(queries),'utf8')
if __name__=='__main__':build()
