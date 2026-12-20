# 汴安　面向开封古城片区的洪涝避险系统

本地空间数据库课程设计，研究窗口约 20.16 km²。**仅供课堂推演**。道路、水系和地名来自 OpenStreetMap，洪涝、人口和场所容量均为模拟。请勿用于真实预警、避险导航或应急调度。

本版支持本机账号登录、全片区网格汇流、分时雨量和排水参数调整、任意陆地网格水深查询、积水深度排行、地形筛查、灾情对比、车辆暴露、车型限宽、停车后步行和联合覆盖。演示步骤见 [答辩演示与常见问题](docs/答辩演示与常见问题.md)，估算方法见 [数据说明](data/SOURCES.md)。另附 [全片区推演 GeoPackage](GIS/全片区积水推演.gpkg)，可在 QGIS 中复核默认情景的高程、排水能力与水深。原报告、PDF、答辩 PPT 和旧版 QGIS 工程保留原版快照，其中的数字与新版网页可能不同。用 QGIS 打开 [离线工程](GIS/汴安_开封古城.qgz) 可独立核对 12 个图层，请保留旁边的 Kaifeng.gpkg。

## 临时公网演示

GitHub 私有仓库保存代码、建库脚本和教学数据。GIS 成品、报告附件、历史截图及本机运行目录另存于原电脑。完整应用由本机 Python 和 PostgreSQL 提供，临时地址使用 [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)。

1. 先按下方说明配置本机数据库环境，再安装 cloudflared，并执行 `python -m pip install -r requirements-public.txt`。
2. 双击 **启动公网演示.cmd** 或执行 `python public_demo.py`。等待隧道连接后，使用窗口中的 HTTPS 地址，也可以从 `.runtime/public/url.txt` 读取。每次重新启动都会申请新地址。已在运行时无需重复启动。
3. 访客在登录页注册普通用户即可体验。公网演示使用 `bian_public` 数据库，初次从静态种子建库，公网用户和管理变更保存在此库，与本机版分开。公网登录凭据在 `.runtime/public/公网账号.txt`，仅供项目所有者查看。请勿分享该文件、数据库密钥或整个运行目录。演示时请使用专用密码。
4. 电脑需保持联网、唤醒，网页进程、隧道及课设数据库需持续运行。双击 **停止公网演示.cmd** 可单独关闭临时链接，保留本机系统及演示数据。启动前无需修改 DNS。此入口仅供临时展示。

## 本机快速开始

打开[统一登录页](http://127.0.0.1:8765/)，输入账号和密码。系统根据账号自动进入对应端。原来的 `/user` 和 `/admin` 地址仍可访问，登录后的权限由服务端确定。

| 身份 | 演示账号 | 演示密码 | 主要功能 |
|---|---|---|---|
| [用户端](http://127.0.0.1:8765/user) | `user` | `User@2026` | 默认打开综合态势，可查地形与积水、规划路线、分析覆盖和对比灾情 |
| [管理端](http://127.0.0.1:8765/admin) | `admin` | `Bian@2026` | 默认打开数据管理，包含全部查询功能，另可管理用户、维护集合点和停车场、调整降雨和排水、重新推演和查看变更记录 |

点击“注册账号”，填写账号并确认密码后直接进入用户端。账号限 3–32 位中文、英文字母、数字、下划线、点或短横线，英文字母不区分大小写。密码为 8–128 个字符。注册账号保存在本机数据库的 `flood.app_user` 表，密码采用独立随机盐和 PBKDF2-HMAC-SHA256 摘要。建库脚本只包含空账号表。

管理员在“数据管理 → 用户管理”中可以搜索、筛选、新增、启用、停用和删除普通用户，也可以重置密码。停用、删除和重置密码会使该用户的旧会话失效。内置账号只读，管理员身份由启动配置指定。

“记住账号”只保存用户名。右上角“退出”结束当前登录。同一浏览器使用一个会话，登录另一端会替换原会话。登录最长有效 8 小时，重启网页服务后需重新登录。

自定义账号可在启动前设置管理端环境变量 `BIAN_USER`、`BIAN_PASSWORD` 和用户端环境变量 `BIAN_VIEWER`、`BIAN_VIEWER_PASSWORD`，两端用户名应不同。再从同一环境执行 `python launch.py`。已运行的服务需先停止再启动。网页账号与数据库凭据相互独立。

1. 在可写的本地目录中双击 **启动系统.cmd**。首次运行会建立项目专用实例、初始化库表并打开浏览器。当前电脑已完成初始化。端口默认是 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。已经在运行时再次双击会打开现有页面。
2. 保留服务窗口。选择强降雨、01:30。在“避险规划”中搜索古城体育公园，1 人步行至明伦东集合点为 344 米。改为 550 人后，明伦东余量不足，最近可到铁塔西集合点（2,003 米）。切换驾车，此时从公园出发找不到可达的停车换乘方案。搜索“河南大学第一附属医院”作为新起点，选 5 座车、4 人并规划。首选驾车 530 米至龙亭南路停车场，再步行 713 米至书店街北集合点。方案按两段总里程排序，可切换并导出线路。
3. 在“覆盖分析”中选择步行、2 人、500 米，保持“避开相对低处”勾选。单选龙亭北集合点，强降雨 90 分钟时可达路段合计 3.23 千米。改选全部集合点，去重后的路段合计 30.74 千米。覆盖分析从目的地反推路段，无需起点。可切换未覆盖道路、点击路名定位，或点击“选起点规划”再从指定位置算路。驾车模式限制到停车场的驾车里程，另行核验停车后可步行到集合点。进入“数据管理”可分别维护集合点、停车场和各情景的降雨、排水参数。路线查询不会预订名额或车位。
4. 双击 **打开SQL控制台.cmd** 进入专用 psql。输入下方命令执行演示，输入反斜杠 q 退出。关闭系统先在 Web 服务窗口按 Ctrl+C，随后双击 **停止课设数据库.cmd**。这不会停止原有 BeyonDB 系统服务。

~~~sql
\i sql/06_demo.sql
~~~

## 运行全片区积水推演

1. 管理端在“综合态势 → 积水深度”选择降雨情景，点“推演参数”。依次填入六段半小时雨量（每段 0 至 100 mm，合计最多 240 mm）及基准排水能力（0 至 100 mm/h）。选择“重新推演”后会保存当前情景，覆盖该情景的七帧结果。点击“恢复默认”后仍需点“重新推演”才能生效。
2. 点选时间轴上的时刻或播放推演。在“数据管理 → 降雨与排水”查看累计雨量、下渗、排水、入湖及地表留存。原强降雨参数下第 90 分钟累计 46 mm。只把排水能力从 18 提至 25 mm/h 后，模拟积水面积从 1.317 降至 0.996 km²。
3. “积水深度”中点任意陆地网格可查当时水深和 7 个时刻的水深变化。积水深度排行合并达到 5 cm 的连通格，取各区最大值，同深并列。切换到“地形低处”后，地图保留原位置和缩放，隐藏积水和降雨信息。地形仅筛选比周边 300 米内地表高程中位数低至少 2 米的陆地路网节点。紫色标注显示每组最低相对高差。点地图可查 150 米内最近陆地路网节点的高程和高差。切回“积水深度”恢复原情景、时刻和积水图层设置。
4. “灾情对比”可单独选择基准和当前降雨、时刻。两种情景均恢复默认后，将一般降雨和强降雨都设为 01:30，全片区模拟影响人口增加 13,729 人。可在地图圆选、框选，点设施看受影响时段，点道路定位受淹部分。

本地使用简化的地表蓄水和汇流计算，结果只适用于情景对比。雨量、下渗和排水均为教学参数。缺少实测高精度裸地高程、管网、泵站和积水监测资料，5 cm 是模型统计下限，不能作为通行标准。旧库中的点位和结果仅保留在历史表，新建库无需任何预设积水点。模型规则和复算方式见 [数据说明](data/SOURCES.md)。

## 环境与复现

- 本机验收为 Windows、Python 3.14.7（64 位）、BeyonDB 13.2、PostGIS 3.1.4、pgRouting 3.3.0、Chrome。浏览已生成的情景只需 Python 标准库与数据库自带 libpq。调整参数并重新推演需 NumPy 和 SciPy，可用 `python -m pip install -r requirements-model.txt` 安装。底图、切换情景和查询均可离线运行。
- 在其他电脑上先解压完整包。需要 64 位 Python 3.10+，以及带 PostGIS 3.1+、pgRouting 3.x 的 PostgreSQL 13+ 兼容安装。不同版本尚未逐一验证。需能运行 pg_ctl、initdb、psql，Windows 的 bin 目录内需有 libpq.dll。运行前可将 BIAN_PGBIN 指向对应 bin 文件夹。本机默认可从 PATH 或 D:\Beyon\bin 找到。请以普通用户在可写目录中运行。
- 项目使用专属 .runtime/cluster，缺省连接 127.0.0.1:56438，库名 postgres，用户 river，业务模式 flood，私有随机口令在 .runtime/local.key。控制台自动读取。除本人外不要分发 .runtime，也不要在启动中的数据库上复制数据目录。再次启动不会覆盖场所修改。多个项目副本应依次运行，尤其是首次初始化。若等待很久，先核对 .runtime/server.log，关闭其他课设副本的数据库，再从干净解压目录启动。请勿停止已有系统数据库服务。
- 可在当前 PowerShell 会话选择其他端口。修改数据库端口前先停止该副本，后续启动、控制台和测试使用同一组变量。

~~~powershell
$env:BIAN_PGBIN='D:\Beyon\bin'
$env:BIAN_PGPORT='56438'
$env:BIAN_PORT='8765'
python launch.py
~~~

### 在已有 PostgreSQL 实例恢复

选择一个**全新的空白库**，确保已安装上述扩展包且连接用户可创建扩展和模式。用 UTF-8 SQL 客户端一次完整执行 [完整建库_含数据.sql](sql/完整建库_含数据.sql)。该脚本已包含 data 目录中的七份 JSON，采用单事务，不会删除已有模式。默认建库后即可运行当前系统。

如需还原 2026 年 12 月 20 日的本机教学数据，请在默认建库后、开始维护数据前执行一次 [本机教学数据补充.sql](sql/本机教学数据补充.sql)。它补入旧模型的 12 个积水点、216 条历史积水面及一次降雨参数修订记录，并刷新历史视图。现行推演不依赖旧模型。补充脚本不含注册账号、数据库凭据或公网演示库数据。

以下命令还原教学数据后执行 [06_demo.sql](sql/06_demo.sql) 中的演示查询。仅需默认数据时可跳过第二条命令。

~~~powershell
psql -X -v ON_ERROR_STOP=1 -d bian_course -f sql/完整建库_含数据.sql
psql -X -v ON_ERROR_STOP=1 -d bian_course -f sql/本机教学数据补充.sql
psql -X -v ON_ERROR_STOP=1 -d bian_course -f sql/06_demo.sql
~~~

若希望应用连接此空白专用库，可设置 BIAN_DSN（libpq 连接串，例如 host=127.0.0.1 port=5432 dbname=bian_course user=course），通过本机凭据配置完成认证后执行 python server.py。若该库尚未初始化，应用会按 01 至 04、07 至 14 自动导入，已有项目启动时会增量应用缺少的迁移。BIAN_DSN 模式不会管理服务器进程，也不支持快捷 SQL 控制台。仅在自己的专用课程库中使用，勿连接业务数据库。进入新 SQL 会话后先运行 SET search_path=flood,public。

## 验收和重跑

~~~powershell
python tests/test_system.py
python tests/browser_test.py
python bench.py
~~~

- 第一项为 41 项模型、数据库与接口测试，业务更新在事务末回滚。以初始数据为基准，测试应在默认参数的专用库上运行。序列可能产生正常编号间隙。
- 第二项为 13 组全流程验收，包含注册、统一登录、用户管理、会话失效、接口权限和地图切换检查，需本机 Chrome 与额外的 Python playwright 包。该脚本在课设实例建立随机命名的测试库，复制代码并启动端口 18766，结束后仅移除它自己创建的临时库和目录。截图默认保存到 docs/screens，可设置 BIAN_SHOTS 指定其他目录。会拒绝 BIAN_DSN 外部实例。
- 第三项在临时表实测 GiST，写入 docs/benchmark.json。查询实验与性能测量放在课程脚本中。不同机器和缓存的时间会不同。
- 导出的 SQL 是静态种子快照。工具脚本 tools/bundle_sql.py 合并当前 SQL 和种子。tools/catalog.py 导出字段、视图定义和示例 SQL。前者不会读入口令。若修改业务数据，另用 pg_dump 备份。
- 重新处理省级 PBF 时，需 Python osmium 4.3.2、shapely 2.2.0，在项目根目录创建 .work，运行 python tools/extract.py 文件路径，再依次运行 python tools/prepare.py 和 python tools/vehicles.py、python tools/parking.py。随后安装 numpy 和 rasterio，按 [数据说明](data/SOURCES.md) 运行 python tools/access.py 瓦片路径。这些步骤只重新生成基础种子，不自动更新模拟参数和已运行的数据库。换版路网后须人工检查点位及样例预期。详见 data/SOURCES.md。
- 文档构建的可选依赖是 Pillow、python-docx 和本机中文字体。tools/figures.py 与 tools/report.py 使用随附截图、验收数据与正文，报告中结果对应答辩时原始快照。若改动参数，应先复核和更新说明与数字。

## 项目结构

| 路径 | 内容 |
|---|---|
| db.py、server.py、accounts.py、launch.py | 本地实例、参数化 API、账号管理、静态文件和启动器 |
| web/ | 离线矢量地图、交互界面和第三方许可 |
| data/ | 可直接入库的基础 JSON、模拟参数、来源与授权 |
| sql/ | 分步建库、完整 SQL、空间查询和索引实验 |
| tests/、tools/ | 验收、数据提取、字典与报告生成脚本 |
| docs/ | 报告、答辩、图件、字典、运行截图和实测证据 |

### 14 项课程设计对应关系

| 课程步骤 | 交付位置 |
|---|---|
| 01 需求分析 | 报告第 2 页，任务和验收目标 |
| 02 数据调查 | 报告第 2 页和 data/SOURCES.md |
| 03 三级数据流图 | 报告第 3、4 页及 docs/figures/01 至 03 |
| 04 清洗、转换、质检 | 报告第 4 页，tools/extract.py、prepare.py 和 sql/02_import.sql |
| 05 局部与整体 E-R | 报告第 5、6 页及 docs/figures/04、05 |
| 06 转换关系模式 | 报告第 5、14 至 16 页和 sql/01、07、08、09、10、12 |
| 07 规范化 | 报告第 5、6 页的键依赖、3NF 与派生冗余 |
| 08 数据字典 | 报告附录 A 到 C 和 docs/数据字典.md |
| 09 物理设计 | 报告第 7 页和空间索引 DDL |
| 10 建库入库 | sql/完整建库_含数据.sql 或 python db.py |
| 11 视图 | sql/03_analysis.sql、07_mobility.sql、09_access.sql、10_parking.sql 的普通视图和物化视图 |
| 12 空间查询 | 报告第 8 至 11 页，sql/03、04、06、07、09、10、11、12、13 及覆盖分析、灾情对比页面 |
| 13 查询优化 | 报告第 12 页、bench.py、sql/05 和 docs/benchmark.json |
| 14 测试与报告 | 报告第 13 页、tests/、验收记录与界面截图 |

## API 速查

所有 API 均限本机演示。业务接口需要有效的会话 Cookie，未登录返回 HTTP 401，权限不足返回 HTTP 403。用户端仅能访问 base、overview、cell、terrain、compare、route、region、coverage、reachable 和 roads 的 GET 查询和登录会话接口。其余接口仅限管理端。POST 请求使用 application/json。s 为 1、2、3，t 取 0 至 180 的 30 分钟整数倍。x 为经度，y 为纬度。

| 方法与路径 | 用途或参数 |
|---|---|
| GET /api/session | 查询服务标识、登录状态、账号 username 及角色 role |
| POST /api/login | 提交 username、password，成功后设置会话 Cookie，返回账号及对应角色 |
| POST /api/register | 提交 username、password，创建普通用户并登录，重名返回 HTTP 409 |
| GET /api/users | 仅管理员。获取账号、角色、创建时间、状态、是否内置及版本信息 |
| POST /api/users | 仅管理员。action 为 create 时传 username、password。enable、disable、delete、reset 传 id、revision，reset 另传新 password |
| POST /api/logout | 提交空 JSON 对象，注销当前会话 |
| GET /api/base | 背景、地名、道路名与研究范围 |
| GET /api/overview?s=2&t=90 | 时序统计、积水分级面、积水区排名、水量平衡、场所状态 |
| GET /api/cell | 传 x、y 或 cell 网格编号，返回网格水深、地表高程、排水倍率和七帧水深（cm） |
| GET /api/terrain | 按相对高差筛查陆地路网节点，返回代表点及分组。传入 x、y 时，返回 150 米内的最近陆地路网节点高程 |
| GET /api/compare | 当前 s、t 对比基准 ref_s、ref_t。默认分析全片区，可按 /api/region 参数限定圆形或矩形。返回变化面、指标、设施时序和受淹路段 |
| GET /api/route | x、y、people、mode（walk 或 drive）。驾车固定 cars=1，seats 为 5、7、9，人数含驾驶员且不得超过座位数。avoid=1 排除相对低处。id 对应步行集合点或驾车停车场，budget 限制步行或驾车段的米数。驾车结果含停车后的步行线路 |
| GET /api/region | x、y、r 为半径米数。r=0 时加 x2、y2 |
| GET /api/coverage | 同规划的出行条件，budget 必填，id=0 联合覆盖，gap=1 返回未覆盖道路 |
| GET /api/placement | 按 x、y 预览接入点、高程、相对高度和积水情况 |
| GET /api/reachable | 步行完整边对照，id 和 budget（米） |
| GET /api/roads、/api/export | 禁行线与当前场景 GeoJSON |
| GET /api/info、/api/example | 系统目录和预设查询 n=0 至 4 |
| POST /api/save、/api/delete | 维护人员集合点，编辑与删除使用 id 和 revision |
| POST /api/saveParking | 独立维护停车场总车位 spaces、已停车辆 parked 及开放状态 enabled，需 id 和 revision |
| POST /api/simulate | s、rain（六个半小时雨量组成的数组）、drain、revision（取自 overview 的 model），事务内重算所选情景 |
| GET /api/log | 最近 50 条变更记录 |
| POST /api/benchmark | 会话临时表上的索引对比 |
