"""报告版式及正文。先运行 catalog.py、figures.py 和浏览器验收。"""
from pathlib import Path
import json
from docx import Document
from docx.shared import Pt,Inches,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT

out=Path(__file__).resolve().parents[1]/'docs'
read=lambda n:json.loads((out/n).read_text('utf8'))
d=Document()
section=d.sections[0]
section.page_height=Inches(11)
section.page_width=Inches(8.5)
section.left_margin=section.right_margin=section.top_margin=section.bottom_margin=Inches(1)
def elt(parent,tag,**kw):
    e=OxmlElement('w:'+tag)
    for k,v in kw.items():e.set(qn('w:'+k),str(v))
    parent.append(e)
    return e
def font(obj,size=12,bold=False,face='宋体',color='000000',latin='Times New Roman'):
    obj.font.name=latin
    obj.font.size=Pt(size)
    obj.font.color.rgb=RGBColor.from_string(color)
    obj.font.bold=bold
    rpr=obj._element.get_or_add_rPr()
    el=rpr.rFonts
    for k in ('asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme'):
        el.attrib.pop(qn('w:'+k),None)
    el.set(qn('w:eastAsia'),face)
for sty,n in [('Normal',12),('Title',19),('Heading 1',15),('Heading 2',13)]:
    st=d.styles[sty]
    font(st,n,sty!='Normal','宋体' if sty=='Normal' else '微软雅黑')
    st.paragraph_format.space_before=Pt(0 if sty in ('Normal','Title','Heading 1') else 9)
    st.paragraph_format.space_after=Pt(6)
    st.paragraph_format.line_spacing=1.1
    for b in st.element.xpath('./w:pPr/w:pBdr/w:bottom'):b.set(qn("w:val"),"nil")
    elt(st.element.get_or_add_pPr(),'snapToGrid',val=0)
for sec in [section]:
    h=sec.header.paragraphs[0]
    h.paragraph_format.tab_stops.clear_all()
    font(h.add_run('空间数据库课程设计                                      开封古城片区洪涝避险系统'),9,False,'微软雅黑','63768E')
    f=sec.footer.paragraphs[0];f.alignment=Align.CENTER
    elt(f._p,'fldSimple',instr='PAGE')
def p(text='',size=12,align=None,bold=False):
    a=d.add_paragraph()
    if text:font(a.add_run(text),size,bold)
    if align!=None:a.alignment=align
    return a
def link(a,name,url):
    h=OxmlElement('w:hyperlink')
    h.set(qn('r:id'),a.part.relate_to(url,RT.HYPERLINK,is_external=True))
    r=elt(h,'r');pr=elt(r,'rPr');elt(pr,'color',val='1455A2');elt(pr,'u',val='single')
    elt(pr,'rFonts',ascii='Times New Roman',hAnsi='Times New Roman',eastAsia='宋体')
    elt(r,'t').text=name
    a._p.append(h)
def page(name):
    a=d.add_heading(name,level=1)
    a.paragraph_format.page_break_before=True
def sub(name):d.add_heading(name,2)
def fig(name,caption,w=6.5):
    a=p();a.alignment=Align.CENTER;a.paragraph_format.keep_with_next=True
    a.paragraph_format.line_spacing=1;a.paragraph_format.space_after=Pt(2)
    a.add_run().add_picture(str(out/(name+'.png')),width=Inches(w))
    cap=p(caption,10,Align.CENTER)
    cap.paragraph_format.space_after=Pt(8)
    cap.runs[0].font.color.rgb=RGBColor.from_string('445C73')
def table(headers,rows,widths,right=(),size=10.5):
    tb=d.add_table(rows=0,cols=len(headers));tb.autofit=False
    tb.alignment=WD_TABLE_ALIGNMENT.CENTER
    for i,w in enumerate(widths):tb.columns[i].width=Inches(w)
    borders=elt(tb._tbl.tblPr,'tblBorders')
    for k in ['bottom','top','insideH','insideV','right','left']:elt(borders,k,val='single',sz=4,color='D9D9D9')
    for i,values in enumerate([headers]+rows):
        r=tb.add_row();prop=r._tr.get_or_add_trPr();elt(prop,'cantSplit')
        if not i:elt(prop,'tblHeader')
        for j,v in enumerate(values):
            c=r.cells[j];c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            elt(c._tc.get_or_add_tcPr(),'shd',fill='224B71' if not i else ('F1F6FA' if i%2==0 else 'FFFFFF'))
            a=c.paragraphs[0];a.paragraph_format.space_before=Pt(1 if size==9 else 3);a.paragraph_format.space_after=Pt(1 if size==9 else 3);a.paragraph_format.line_spacing=1.05
            a.paragraph_format.keep_with_next=not i
            if j in right:a.alignment=Align.RIGHT
            font(a.add_run(str(v)),size,not i,'微软雅黑' if not i else '宋体','FFFFFF' if not i else '142940')
def code(s):
    a=d.add_paragraph();a.paragraph_format.line_spacing=1.06
    font(a.add_run(s.strip()),10,False,'等线','173F69','Consolas')
def txt(a,s):font(a.add_run(s))
def label(text):
    a=p(text,10);a.runs[0].font.color.rgb=RGBColor.from_string('405C72')
    return a
# 1
d.add_paragraph('面向开封古城片区的洪涝避险系统',style='Title')
p('空间数据库课程设计报告',13,bold=True)
p('班级 ______________　姓名 ______________　学号 ______________',11)
sub('摘要')
p('积水会切断哪些道路，原来最近的集合点是否仍然可达？系统选取开封古城约 20.16 平方千米的窗口，用 PostGIS 计算点、线、面的空间关系，再把受影响的路段交给 pgRouting 处理。数据库承担范围检索、暴露统计、容量筛选与路网寻路，浏览器负责交互、符号化和结果对照。')
p('强降雨第 90 分钟，从古城体育公园出发，步行最近的明伦东集合点距起点 344 米。该点未接入机动车路网。改为驾车出行，最近的可停车集合点变为曹门南，路程 1,298 米。两种方式均避开全部模拟积水。')
fig('screens/01-overview','图 1　系统首页。深度、暴露人口、避险点和接收容量均为教学模拟。',6.25)
p('关键词　空间数据库　PostGIS　路网拓扑　洪涝情景　空间索引',11,bold=True)
label('本项目只用于课堂分析。模拟结果没有经过水文校准、实地踏勘或应急部门核验，不得用于现实避险。')
# 2
page('1　需求分析与数据来源')
sub('1.1　使用对象与验收目标')
p('推演用户按步行或驾车查询最近可达的场所，并查看覆盖的道路。维护人员管理接收人数、车位与推演积水点。教师可用独立 SQL 脚本复核地图结果。三者是业务角色，本机版没有独立登录账户。')
table(['任务','输入','可检查的输出'],[
 ['时序推演','情景、分钟数','积水面、影响人口、受淹路长及排行'],
 ['场所覆盖','目的地、方式、最大里程','可到达的路段及分道路覆盖长度'],
 ['避险计算','起点、出行方式、人车数','最近可达场所、路程或不可达原因'],
 ['业务维护','场所与积水点','变更记录、重新计算积水影响']
],[1.35,2.1,3.05])
sub('1.2　研究窗口与数据分层')
p('自定义窗口为东经 114.322° 至 114.371°、北纬 34.7805° 至 34.821°，包含龙亭公园、鼓楼和包公湖周边。窗口只用于裁剪与统计，不表示行政边界。显示用底图外扩，路径计算限制在窗口内。')
a=p('道路、地名及水面取自 ')
link(a,'OSM France 河南省提取包','https://download.openstreetmap.fr/extracts/asia/china/')
txt(a,'，PBF 数据时间为 2026 年 12 月 9 日 00:45 UTC。© OpenStreetMap 贡献者，按 ')
link(a,'ODbL 许可','https://www.openstreetmap.org/copyright')
txt(a,' 使用。文件校验值见 data/SOURCES.md。')
table(['图层与来源','格式与参照','质量及用途'],[
 ['OSM 基础要素','PBF 转 JSON，WGS 84','开放协作数据，缺少统一测绘精度保证'],
 ['情景与模拟点','JSON，经纬度、米和厘米','初始 12 个推演位置与 3 档强度'],
 ['接收资源','JSON，吸附到路网节点','14 个初始样点，名称与容量均为模拟'],
 ['人口与淹没面','库内生成，EPSG:32650','50 米格心样本，72 边形模拟积水']
],[1.6,2.0,2.9])
sub('1.3　精度边界')
p('坐标输出最多保留 7 位小数。源数据位置误差、地物代表点与入口之间的距离、路径许可缺失均可能超过舍入误差。学校或医院的代表点落入模拟面，只表示几何命中。')
# 3
page('2　数据流分解与系统边界')
sub('2.1　顶层数据流图')
fig('figures/01-context','图 2　系统与数据提供方、推演用户和维护人员交换的数据。')
p('推演请求包含情景、位置、方式、人数和车辆数。维护请求携带记录编号及版本，返回写入回执或冲突提示。数据库连接信息留在本机服务端。')
sub('2.2　第一层数据流图')
fig('figures/02-level1','图 3　基础数据入库、推演分析和资源维护分别访问三组逻辑存储。')
p('P1 处理离线图层、路网和模拟数据。P2 在建库时预计算固定情景的面和边，在线查询时再结合当前容量。P3 负责场所与积水点维护，前者更新余量，后者重算积水影响。')
table(['逻辑存储','对应的主要数据库对象'],[
 ['D1 基础空间库','study_area、backdrop、poi、vertex、edge、vehicle_way、demand'],
 ['D2 情景与影响','scenario、hydrograph、site、inundation 和 3 个物化视图'],
 ['D3 场所与日志','shelter、change_log 以及可用性视图']
],[1.55,4.95])
# 4
page('3　空间分析分解与数据处理')
sub('3.1　第二层数据流图')
fig('figures/03-level2','图 4　展开 P2。空间条件进入叠加过程，起点与人车数进入路径过程。')
p('点选位置通过范围验证后转换到平面坐标。范围查询直接返回叠加结果。规划查询还需把位置吸附到路网，并在可用候选集合内计算路程。两条分支最终按 GeoJSON 坐标顺序返回经度和纬度。')
sub('3.2　可复现的处理流程')
table(['处理环节','规则及检查结果'],[
 ['提取','osmium 保留命名点、道路线及面关系。背景要素保留外扩窗口，按来源类型和编号标识。'],
 ['筛选与去重','剔除明确禁止步行和私有道路，忽略重复端点及零长度边。按无向端点对去重，按共享节点连边。'],
 ['连通分量','初筛 8,457 个节点、9,751 条边，共 6 个分量。主分量保留 8,394 个节点、9,688 条边，排除 63 个节点和 63 条边。'],
 ['转换与校验','用 ST_MakeValid 处理背景几何。逐层检查非空、有效性与 SRID，并比较边端点和引用节点的坐标。'],
 ['模拟点复核','为比较主街、城门与湖周的绕行差异，初选 12 个陆地点位并校准同名道路。未依据历史积水频次选点。']
],[1.35,5.15])
a=p('库内采用 WGS 84 / UTM 50N，以米和平方米量算。')
link(a,'ST_Transform','https://postgis.net/docs/ST_Transform.html')
txt(a,' 负责实际坐标变换。仅写入 SRID 不会改变坐标数值。')
# 5
page('4　从局部实体到关系模式')
sub('4.1　路网、接收资源和分时积水')
fig('figures/04-local','图 5　两个局部模型。PK 为主键，FK 为外键，N 表示多条记录。')
p('节点用 OSM 节点号标识。每条路网边引用一对不同节点，步行双向通行，驾车按源线编号关联 vehicle_way 并读取方向。边经过多个弯折点时，按原始节点对拆分。交叉口是否相通取决于共享节点，桥上和桥下投影交叉不会自动连边。')
p('一个模拟场所只引用一个路网节点，唯一约束避免不同记录映射到同一接入点。场所位置从节点表取得，剩余人数和车位通过视图计算，避免更新时遗漏一份副本。')
sub('4.2　键与函数依赖')
table(['关系','决定因素','由键确定的主要属性'],[
 ['vertex','id','节点几何'],
 ['edge','id，另有唯一端点对','源线编号、端点、名称、类别、线几何'],
 ['shelter','id，名称与节点各自唯一','接入点、人数、车位、开关、版本'],
 ['inundation','scenario_id、minute、site_id','该情景、时刻和点对应的深度与面']
],[1.15,2.48,2.87],size=10)
p('情景名称只依赖情景号，半轴和旋转角只依赖积水点号，时间系数只依赖分钟数。将三组属性分别保存在维表，避免联合主键的局部依赖。')
# 6
page('5　整体 E-R 图与规范化取舍')
fig('figures/05-er','图 6　13 张实体表。实线表示主外键联系，虚线表示空间运算或事件派生。')
sub('5.1　空间联系与关系约束的分工')
p('同一条边可能被多个积水面影响，一个面也能覆盖多条边。系统按情景号、分钟数和边号汇总相交结果，保存最大水深。人口点与积水面通过位置动态关联，避免把某个时刻的风险写回人口记录。')
sub('5.2　规范化与必要冗余')
p('业务表按第三范式（3NF）目标拆分。一个字段只保存一个值（1NF）。积水面属性依赖完整联合键（2NF）。场所表不保存节点坐标，消除“场所号 → 节点号 → 坐标”的传递依赖（3NF）。')
p('物理层有三处有意保留的冗余。边几何供空间索引直接使用，长度由生成列维护。物化视图保存固定情景的派生结果。操作日志保留变更前后 JSONB 快照，使删除记录仍有证据可查。修改路网时须同步重建边及相关视图。')
label('逐字段精度、默认值、主外键、CHECK 约束和索引定义另见随附的《数据字典》。')
# 7
page('6　物理设计、导入和数据库视图')
sub('6.1　隔离与访问')
p('本机使用 BeyonDB 13.2、PostGIS 3.1.4 和 pgRouting 3.3.0。课设集群单独存放在项目的 .runtime 目录，使用随机口令，仅监听本机 56438 端口。Web 进程通过 libpq 绑定参数，GET 查询使用只读事务，索引实验通过独立脚本复核。')
table(['访问模式','物理组织与用途'],[
 ['标识与引用','主键、唯一约束和常用关联列设置 B-tree，积水面以三列联合主键定位。'],
 ['空间检索','对 backdrop、poi、vertex、edge、site、inundation、demand、drive_vertex 的几何列建立 8 个 GiST 索引。'],
 ['固定推演','footprint 缓存合并面，wet_edge 保存 10,701 行受影响边，impact 保存 21 行情景统计。'],
 ['在线更新','v_shelter 计算余量，v_availability 叠加积水和开放状态，v_exposure 关联水深与风险标签。']
],[1.35,5.15])
sub('6.2　从空库到可查询状态')
p('首次启动依次执行 01_schema、02_import、03_analysis、04_routes、07_mobility 与 08_sites。事务级咨询锁防止并发初始化。JSON 输入先进入临时表，再转换为带类型约束的空间列。建表、导入、索引和视图在同一事务中完成，任一步失败则回滚。')
code("""
SELECT scenario_id, minute, area, people, km, affected
FROM flood.impact WHERE minute = 90 ORDER BY scenario_id;
""")
sub('6.3　维护一致性')
p('应用修改或删除场所时同时匹配 id 与 revision。编辑成功使版本加一，过期写入返回冲突。数据库检查容量上下限，并用 AFTER 触发器追加日志。用同一旧版本连续更新两次，第二次应失败。')
p('修改场所后，v_mobility 直接反映人车余量。改动积水点时，rebuild_site 在同一事务中重建对应的分时积水面，再依次刷新 footprint、wet_edge 和 impact。失败时，原记录与统计同时回滚。')
# 8
page('7　洪涝情景生成与暴露统计')
sub('7.1　教学情景的计算假设')
p('三个情景的强度系数分别为 0.56、1.00、1.48。每 30 分钟取样，时间系数依次为 0、0.42、0.76、1、0.87、0.64、0.38。令二者乘积为 q，模拟面水深取基准峰深乘 q 的四舍五入值，两个半轴按 q 的平方根缩放。')
p('以 72 个角度采样椭圆，叠加固定的三角函数扰动并旋转，裁剪到窗口内陆地。每个面使用一个水深值。第 0 分钟无积水面，其余 6 个时刻共形成 216 个面。模型没有输入地形、降雨实测或排水管网，峰值时刻由参数预设。')
fig('figures/06-area','图 7　3 个情景、7 个时刻的合并积水面积，来源为 impact 物化视图。')
table(['情景（90 分）','面积 km²','影响人数','路长 km','相交边','学校及医疗点'],[
 ['一般降雨','0.745','8,397','16.00','509','2'],['强降雨','1.333','14,974','26.75','779','6'],['极端降雨','1.975','21,328','39.02','1,138','8']
],[1.2,1,1,1.0,.87,1.43],[1,2,3,4,5],10)
sub('7.2　为什么先合面')
p('ST_Union 在每个时间片内先合并面，ST_Covers 统计落入合并面的格心，ST_Intersection 截取道路后再累计长度。同一条路网边可能仅一小段受淹，因此受淹长度与被排除的整边长度是两种指标。')
p('7,494 个陆地格心共赋值 207,930 人。以格网列号 i、行号 j 计算人数 8 + |(17i + 31j + ij) mod 41|，每格 8 至 48 人。该样本只用于演示点面统计。')
# 9
page('8　空间查询与地图验证')
sub('8.1　鼓楼周边有哪些受影响要素')
a=p('以鼓楼附近 114.35005° E、34.79471° N 为圆心。')
link(a,'ST_DWithin','https://postgis.net/docs/ST_DWithin.html')
txt(a,' 以投影距离筛选 800 米内的点，ST_Buffer 生成范围面，再与窗口和积水合并面求交。矩形框选改用 ST_Covers，包含边界点。')
code("""
SELECT name, free, round(ST_Distance(geom,xy(114.35005,34.79471)))
FROM v_availability WHERE scenario_id=2 AND minute=90 AND available
  AND ST_DWithin(geom,xy(114.35005,34.79471),800);
""")
p('初始数据在强降雨第 90 分钟返回 23 个要素，书店街北集合点距圆心约 757 米。范围内受淹道路共 4.896 千米。此查询留在 06_demo.sql 中供统计复核，直线距离不用于推荐避险目的地。')
sub('8.2　从古城体育公园步行出发')
fig('screens/02-route','图 8　步行到明伦东集合点为 344 米，按未积水路段的长度之和排序。',6.1)
p('在地图中搜索古城体育公园。场所必须开放、具备接收余量且未被积水覆盖。步行采用双向图，按共享节点计算，跨越立交或湖岸时不允许按直线穿越。')
# 10
page('9　驾车避险与步行绕行对照')
sub('9.1　同一起点，两类交通方式')
p('从 OSM 快照筛出 921 条机动车源线，形成 6,301 条边，其中 1,814 条为单行边。v_drive_edge 通过负成本排除禁行方向。出行请求带入人数和车辆数，只有同时满足两类余量且接入车道的场所才能入选。')
fig('screens/03-drive','图 9　古城体育公园出发，4 人 2 车至曹门南集合点为 1,298 米，空余 29 个车位。',6.1)
sub('9.2　单独控制积水变量')
a=p('另取 114.3419784° E、34.7964275° N，同行 1 人。固定目的地为迎宾路集合点，用 ')
link(a,'pgr_dijkstra','https://docs.pgrouting.org/3.3/en/pgr_dijkstra.html')
txt(a,' 对比强降雨第 90 分钟的两张步行图。')
table(['方案','路网距离','涉水边','计算条件'],[
 ['常规对照','505 米','12 条','忽略积水，相同起点与目的地'],
 ['避开积水','1,175 米','0 条','排除 779 条相交边，路程增加 670 米']
],[1.25,1.0,.95,3.3],[1,2],10)
p('步行与驾车起点分别接入 250 米、150 米内的最近对应节点。里程只统计路段。临时管制、转向关系与出入口未核实。')
# 11
page('10　沿路网计算场所覆盖')
sub('10.1　哪些道路可在 800 米内到达迎宾路集合点')
p('固定强降雨第 90 分钟。步行使用双向图。驾车交换正反向代价，调用 pgr_drivingDistance 从集合点反向扩展，得到从道路前往该点的最短距离，避免把只能驶出的单行路当成来路。')
fig('screens/04-network','图 10　步行可抵达的道路用蓝色表示。列表按道路名称汇总可用长度。',6.15)
sub('10.2　路段覆盖长度')
p('设里程上限为 B，边长为 L，端点 u 到场所的最短距离为 d(u)。若允许向 u 行进，则这端覆盖长度为 min(L, max(0, B − d(u)))，否则为零。另一端同理。两端合计以 L 为上限，未覆盖全长时用 ST_LineSubstring 截取两段，避免重叠和漏算。')
p('步行覆盖道路合计 10.41 千米，驾车覆盖 8.09 千米。800 米约束每个起点到场所的行程，累计长度包含各条支路。它衡量场所可服务的道路范围，不能推算成附近建筑的服务人口。')
# 12
page('11　GiST 空间索引对照实验')
b=read('benchmark.json')
a=p('将全部 8,394 个路网节点按编号复制到临时表，保持数据和查询不变，先无索引执行，再创建 GiST 几何索引。两组均先 ANALYZE、预热一次，随后各运行 11 次 ')
link(a,'EXPLAIN ANALYZE','https://www.postgresql.org/docs/13/using-explain.html')
txt(a,'，比较服务器执行时间中位数。')
code(b['sql'])
table(['执行条件','实际扫描方式','命中行','中位数 ms','最小至最大 ms'],[
 [title,x['method'],x['matches'],format(x['ms'],'.3f'),f"{min(x['times']):.3f} – {max(x['times']):.3f}"] for title,x in [('无索引',b['before']),('GiST',b['after'])]
],[1.0,1.75,.76,1.27,1.72],[2,3,4],10)
sub('11.1　计划和结果如何核对')
p(f"本次中位耗时比为 {b['speed']} 倍。建索引后，位图索引扫描先产生 111 个候选，精确距离判断保留 96 个。两组对命中编号排序并计算 SHA-256，摘要相同。该方法比单独比较总行数更严格。")
code("SHA-256\n"+b['before']['hash'])
p('实测排除了网络、浏览器绘制、规划和建索引时间。样本有限且有预热，优化倍数会随缓存、数据规模和选择率变化。可用 python bench.py 重新运行，原始记录及中位数计划保存在 docs/benchmark.json。')
sub('11.2　为何不对每个字段都建空间索引')
p('底图和道路等大表需要按空间条件过滤。研究区表只有一个对象，对它做顺序扫描代价很小。对分时积水面，联合主键先缩小时间片，空间索引再提供空间候选。规划器也可能只使用其中一个索引。')
sub('11.3　可以反驳的性能假设')
p('保持节点表不变，把半径提高到覆盖大部分研究区。此时命中比例增加，索引随机回表的优势可能缩小。可将 05_benchmark.sql 中两组共用的半径一起改动后再跑，不能只测改动后较快的一组。')
# 13
page('12　验收、运行与结论')
sub('12.1　测试证据')
p('本机运行 27 项数据库与接口自动化测试，全部通过。另在新目录和课设专用实例的空白数据库中完成 8 组浏览器验收。详细输出见 docs 下两份验收记录，脚本在 tests 目录。')
table(['验收内容','验证办法与结果'],[
 ['数据与拓扑','8 类几何无空值、无无效形状或 SRID 错误。边端点匹配，路网为一个连通分量。'],
 ['统计与时间','第 0 分钟三种情景均为零积水。逐点 EXISTS 独立统计人数，与合并面聚合结果一致。'],
 ['异常与约束','拒绝超容量、重复主键、错误 SRID 和外键。过期版本不能覆盖新记录，撤销测试事务后无业务残留。'],
 ['路径与服务','候选路径长度等于边长和，避开积水时与禁行面无交点。覆盖预算从 300 提至 800 米时可达节点未减少。'],
 ['浏览器流程','验证搜索、下载、情景播放、路网分析、增删改与审计，另以 390 × 844 视口验证移动布局和规划。']
],[1.3,5.2])
sub('12.2　复现顺序')
p('运行“启动系统.cmd”，选择强降雨和 01:30。进入避险规划，搜索古城体育公园，再切换驾车。进入场所覆盖，选择迎宾路集合点和 800 米。可通过 06_demo.sql 复核空间查询，通过 bench.py 比较索引。')
sub('12.3　结论与局限')
p('示例中，常规最短路线因 12 条边与积水相交而失效。把时序积水面、容量和连通性放入同一次查询，才能解释为什么要绕行，以及哪些集合点仍然可达。')
p('研究窗口切断的外部绕行道路、OSM 数据遗漏与步行双向假设都可能改变结果。未模拟拥堵、积水在行进过程中的变化及多人同时占位。后续应取得授权核验的场所清单、路网通行规则和积水观测，并用独立事件检验模型。')
# 14-16
catalog=read('字段目录.json')
keys={'vehicle_way':['way_id'],'study_area':['id'],'backdrop':['osm_key'],'poi':['osm_key'],'vertex':['id'],'edge':['id'],'shelter':['id'],'change_log':['id'],'scenario':['id'],'hydrograph':['minute'],'site':['id'],'inundation':['scenario_id','minute','site_id'],'demand':['id']}
for title,tabs,note in [
 ('附录 A　基础空间数据字典',['study_area','backdrop','poi','vertex','demand','vehicle_way'],'osm_key 的前缀 n、w、a 分别表示 OSM 节点、线和 osmium 面对象。面对象号是提取程序编码后的编号。所有空间列使用 EPSG:32650。车行规则用 way_id 与路段关联。'),
 ('附录 B　道路与资源数据字典',['edge','shelter','change_log'],'场所名称与接入节点各自唯一。已接收人数和已停车辆分别不得超过额定容量与车位总数。'),
 ('附录 C　情景数据字典',['scenario','hydrograph','site','inundation'],'情景系数大于零，时间系数在 0 至 1 之间。积水面三列联合主键分别引用情景、时间步与积水点。深度与半轴为正，面须非空、有效。')]:
    page(title)
    p('PK 表示主键，FK 表示外键。除标有“可空”的字段外，其他字段均为 NOT NULL。',11)
    rows=[]
    for n in tabs:
        tab=catalog[n]
        for name,kind,nullable,default,meaning in tab['cols']:
            key='PK' if name in keys[n] else ''
            if (n=='edge' and name in ('source','target')) or (n=='shelter' and name=='vertex_id') or (n=='inundation' and key):key+=' FK'
            if nullable=='是':key='可空'
            rows.append([n if name==tab['cols'][0][0] else '',name,kind,key.strip() or '—',meaning])
    table(['关系表','字段','类型与精度','键','含义'],rows,[.94,1.0,2.15,.65,1.76],size=9.0 if 'edge' in tabs else 9.5)
    sub('表的用途')
    p('。'.join(n+' 保存'+catalog[n]['title'] for n in tabs)+'。',11)
    sub('约束说明')
    p(note,11)
d.core_properties.title='面向开封古城片区的洪涝避险系统'
d.core_properties.author='空间数据库课程设计'
d.core_properties.subject='空间数据建模、路网分析与索引实验'
d.save(out/'课程设计报告.docx')
