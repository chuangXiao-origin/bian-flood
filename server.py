"""汴安。仅监听本机，白名单 API 使用 libpq 绑定参数。"""
import functools
import gzip
import json
import math
import os
import secrets
import threading
import time
import traceback
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qsl
from db import ROOT, DB, DBError, setup
from accounts import BUILTINS, Conflict, authenticate, create_user, list_users, manage_user
from bench import benchmark
from runoff import DEFAULTS,DRAIN,simulate

WEB=ROOT/"web"
PORT=int(os.getenv("BIAN_PORT","8765"))
LIMIT=threading.BoundedSemaphore(10)

USER_QUERIES={"base","overview","cell","terrain","roads","route","coverage","reachable","compare","region"}
COOKIE=f"bian_session_{PORT}"
SESSION_SECONDS=8*60*60
sessions={}
auth_lock=threading.Lock()
login_failures=[]


def session_token(header):
    try:
        item=SimpleCookie(header).get(COOKIE)
        return item.value if item else ""
    except CookieError:
        return ""


def current_user(token):
    with auth_lock:
        expiry,user=sessions.get(token,(0,None))
    if user and expiry>time.monotonic() and user.active():
        return user
    if user:
        with auth_lock:
            sessions.pop(token,None)


def login(params,previous,register=False):
    with auth_lock:
        now=time.monotonic()
        login_failures[:]=[t for t in login_failures if t>now-30]
        if len(login_failures)>=8:
            return None
    user=create_user(params) if register else authenticate(params)
    with auth_lock:
        if not user or params.get("role",user.role)!=user.role:
            login_failures.append(now)
            return ""
        login_failures.clear()
        sessions.pop(previous,None)
        for key in [k for k,(expiry,_) in sessions.items() if expiry<=now]:
            del sessions[key]
        if len(sessions)>=64:
            del sessions[next(iter(sessions))]
        token=secrets.token_urlsafe(32)
        sessions[token]=(now+SESSION_SECONDS,user)
        return token,user

BASE_SQL="""
 SELECT jsonb_build_object(
 'boundary',(SELECT geo(geom) FROM study_area),
 'area',(SELECT round(ST_Area(geom)::numeric/1e6,2) FROM study_area),
 'features',(SELECT jsonb_agg(jsonb_build_array(kind,name,geo(geom)) ORDER BY osm_key) FROM backdrop),
 'places',(SELECT jsonb_agg(jsonb_build_object('name',name,'kind',kind,'point',coords(geom)) ORDER BY name) FROM poi),
 'streets',(SELECT jsonb_agg(jsonb_build_object('name',name,'kind','道路','point',coords(g))) FROM
 (SELECT DISTINCT ON(name) name,ST_LineInterpolatePoint(geom,0.5) g FROM edge WHERE name<>'' ORDER BY name,cost DESC) a),
 'scenarios',(SELECT jsonb_agg(to_jsonb(s) ORDER BY id) FROM scenario s),
 'times',(SELECT jsonb_agg(minute ORDER BY minute) FROM hydrograph),
 'version',postgis_lib_version(),'routing',pgr_version())
"""
INFO_SQL="""
 SELECT jsonb_build_object('engine',split_part(version(),',',1),'postgis',postgis_lib_version(),'pgr',pgr_version(),
 'indexes',(SELECT count(*) FROM pg_indexes WHERE schemaname='flood' AND indexdef LIKE '%USING gist%'),
 'tables',(SELECT jsonb_agg(jsonb_build_object('name',a.relname,'type',a.relkind,
 'size',pg_size_pretty(pg_total_relation_size(a.oid)),'fields',
 (SELECT jsonb_agg(jsonb_build_array(b.attname,format_type(b.atttypid,b.atttypmod),b.attnotnull) ORDER BY attnum)
 FROM pg_attribute b WHERE b.attrelid=a.oid AND b.attnum>0 AND NOT b.attisdropped)) ORDER BY a.relkind,a.relname)
 FROM pg_class a WHERE a.relnamespace='flood'::regnamespace AND relkind IN ('r','v','m')),
 'log',COALESCE((SELECT jsonb_agg(to_jsonb(t)) FROM (SELECT id,action,to_char(changed_at,'YYYY-MM-DD HH24:MI:SS') stamp,
 COALESCE(after_row->>'name',before_row->>'name') AS name FROM change_log ORDER BY id DESC LIMIT 50)t),'[]'::jsonb))
"""
EXAMPLES=[
 ("积水区与道路相交","""SELECT i.name AS 积水区,i.depth_cm AS 最大水深厘米,
 count(*) AS 相交边数,round(sum(ST_Length(ST_Intersection(e.geom,i.geom)))::numeric,1) AS 受淹米数
FROM v_exposure i JOIN edge e ON ST_Intersects(i.geom,e.geom)
WHERE i.scenario_id=$1 AND i.minute=$2
GROUP BY i.site_id,i.name,i.depth_cm ORDER BY 2 DESC"""),
 ("鼓楼 800 米内可用避险点","""SELECT name AS 名称,free AS 余量,round(ST_Distance(geom,xy(114.35005,34.79471))) AS 距离米
FROM v_availability WHERE scenario_id=$1 AND minute=$2 AND available
AND ST_DWithin(geom,xy(114.35005,34.79471),800) ORDER BY 3"""),
 ("模拟人口暴露统计","""SELECT count(*) AS 暴露样点数,coalesce(sum(people),0) AS 模拟人数
FROM demand d JOIN footprint f ON ST_Covers(f.geom,d.geom)
WHERE scenario_id=$1 AND minute=$2"""),
 ("受影响的学校与医疗点","""SELECT p.name AS 名称,p.kind AS 分类,i.name AS 积水区,i.depth_cm AS 区内最大水深厘米
FROM poi p JOIN v_exposure i ON ST_Covers(i.geom,p.geom)
WHERE i.scenario_id=$1 AND i.minute=$2 AND p.kind IN ('学校','医疗') ORDER BY 4 DESC"""),
 ("距离鼓楼最近的道路节点","""SELECT id AS 节点编号,round((geom <-> xy(114.35005,34.79471))::numeric,1) AS 距离米,
ST_AsText(ST_Transform(geom,4326),6) AS 经纬度
FROM vertex ORDER BY geom <-> xy(114.35005,34.79471) LIMIT 8""")
]

def request(c,action,p,method='GET'):
    def number(k,lo,hi,default=None,cast=int):
        raw=p.get(k,default)
        if raw is None or type(raw)==bool or (cast==int and isinstance(raw,float)):
            raise ValueError('请填写有效参数 '+k)
        v=cast(raw)
        if not lo<=v<=hi:raise ValueError('参数超出范围 '+k)
        return v
    def pos():
        x=number('x',114.322,114.371,cast=float)
        y=number('y',34.7805,34.821,cast=float)
        return x,y
    s=number("s",1,3,2)
    t=number("t",0,180,90)
    if t%30:raise ValueError("时间步长应为 30 分钟")
    mode=p.get("mode","walk")
    if mode not in ("walk","drive"):raise ValueError("出行方式无效")
    if action=="overview":
        d=c.json("SELECT dashboard($1,$2) || ranking_basis($1,$2)",s,t)
        d["model"].update(default_pattern=DEFAULTS[s],default_drain=DRAIN)
        return d
    if action=="cell":
        if 'cell' in p:
            key=number('cell',0,2**31-1)
        else:
            key=c.scalar("SELECT id FROM flow_cell WHERE ST_Covers(geom,xy($1,$2)) ORDER BY id LIMIT 1",*pos())
        if key is None:raise ValueError("请选择片区内的陆地网格")
        d=c.json("SELECT flow_details($1,$2,$3)",s,t,key)
        if not d:raise ValueError("该网格没有陆地数据")
        return d
    if method=="POST" and action=="simulate":
        rain=p.get("rain")
        if not isinstance(rain,list) or len(rain)!=6 or any(
                type(v) not in (int,float) or not 0<=v<=100 for v in rain) or sum(rain)>240:
            raise ValueError("请填 6 段雨量，每段 0 至 100 毫米，合计不超过 240 毫米")
        drain=number("drain",0,100,cast=float)
        rev=number("revision",1,2147483647)
        c.run("SET LOCAL statement_timeout='60s'")
        if not c.scalar("SELECT 1 FROM storm WHERE scenario_id=$1 AND revision=$2 FOR UPDATE",s,rev):
            raise ValueError("该情景已更新，请刷新后重试")
        try:
            run=simulate(rain,drain)
        except ImportError:
            raise ValueError("重新推演需要 NumPy 和 SciPy，当前结果仍可使用")
        c.run("""INSERT INTO change_log(action,entity,before_row,after_row)
          SELECT 'UPDATE','storm',to_jsonb(m),jsonb_build_object('name',n.name,'rain',$2::jsonb,'drain',$3::numeric)
          FROM storm m JOIN scenario n ON n.id=m.scenario_id WHERE m.scenario_id=$1""",s,json.dumps(rain),drain)
        c.run("SELECT apply_run($1,$2::jsonb)",s,json.dumps(run,separators=(',',':')))
        return dict(revision=rev+1)
    if action=="terrain":
        if 'x' not in p and 'y' not in p:return c.json("SELECT screen_terrain()")
        return c.json("""SELECT jsonb_build_object('point',coords(v.geom),'name',n.name,
          'elevation_m',h.elevation_m,'nearby_m',h.nearby_m,'relief_m',h.relief_m,
          'distance',round(ST_Distance(v.geom,xy($1,$2))))
          FROM vertex v JOIN terrain h ON h.vertex_id=v.id JOIN study_area a ON ST_Covers(a.geom,v.geom)
          LEFT JOIN LATERAL (SELECT name FROM edge WHERE name<>'' ORDER BY geom <-> v.geom,id LIMIT 1) n ON true
          WHERE ST_DWithin(v.geom,xy($1,$2),150)
          AND NOT EXISTS(SELECT 1 FROM backdrop b WHERE b.kind='water' AND ST_Covers(b.geom,v.geom))
          ORDER BY v.geom <-> xy($1,$2),v.id LIMIT 1""",*pos())
    def placement(x,y):
        node=c.json("""SELECT jsonb_build_object('id',v.id,'point',coords(v.geom),
           'elevation_m',h.elevation_m,'nearby_m',h.nearby_m,'relief_m',h.relief_m,
           'low_ground',h.relief_m<=-2,'snap',round(ST_Distance(v.geom,xy($1,$2))),
           'wet',ST_Covers(f.geom,v.geom),'connected',dv.id IS NOT NULL)
           FROM vertex v JOIN terrain h ON h.vertex_id=v.id LEFT JOIN drive_vertex dv ON dv.id=v.id
           CROSS JOIN footprint f WHERE (f.scenario_id,f.minute)=($3,$4)
           AND ST_DWithin(v.geom,xy($1,$2),150)
           AND NOT EXISTS(SELECT 1 FROM parking_lot p WHERE p.vertex_id=v.id)
           AND NOT EXISTS(SELECT 1 FROM backdrop b WHERE b.kind='water'
               AND (ST_Covers(b.geom,xy($1,$2)) OR ST_Covers(b.geom,v.geom)))
           ORDER BY v.geom <-> xy($1,$2),v.id LIMIT 1""",x,y,s,t)
        if not node:raise ValueError("选址在水面或距道路超过 150 米，请重选位置")
        return node
    if action=="placement":return placement(*pos())
    if action=="log":
        return c.json("""SELECT coalesce(jsonb_agg(to_jsonb(t)),'[]'::jsonb) FROM
          (SELECT id,entity,action,to_char(changed_at,'YYYY-MM-DD HH24:MI:SS') stamp,
          coalesce(after_row->>'name',before_row->>'name') AS name FROM change_log ORDER BY id DESC LIMIT 50)t""")
    if action in ("coverage","route","roads"):
        seats=number("seats",5,9,5)
        if seats not in (5,7,9):raise ValueError("车型无效")
        cars=number("cars",1,1,1) if mode=="drive" else 0
        people=number("people",1,100000,1)
        if cars and people>seats:
            raise ValueError(f"{seats} 座车最多乘坐 {seats} 人，含驾驶员")
        avoid=bool(number("avoid",0,1,1))
        facility=number("id",0,2**31-1,0)
    if action=="coverage":
        return c.json("SELECT service_area($1,$2,$3,$4,$5,$6,$7,$8,$9)",s,t,facility,
                      number("budget",100,5000),people,cars,seats,avoid,bool(number("gap",0,1,0)))
    if action=="roads":
        return c.json("""SELECT geo(ST_Collect(e.geom)) FROM edge e JOIN wet_edge w ON e.id=w.edge_id
         WHERE w.scenario_id=$1 AND w.minute=$2 AND w.depth_cm>=$3
         AND (NOT $4::bool OR EXISTS(SELECT 1 FROM vehicle_way vw WHERE vw.way_id=e.way_id
           AND vw.width_dm >= (SELECT min_dm FROM car_profile WHERE seats=$5)))""",
         s,t,1 if mode=="drive" else number("cut",1,100,1),mode=="drive",seats)
    if action=="route":
        return c.json("SELECT plan_trip($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",s,t,*pos(),people,cars,seats,avoid,
                      facility,1 if cars else number("cut",1,100,1),number("budget",100,5000) if "budget" in p else None)
    if action in ("region","compare"):
        if action=="compare":
            ref_s=number("ref_s",1,3)
            ref_t=number("ref_t",0,180)
            if ref_t%30:raise ValueError("基准时间步长应为 30 分钟")
            if not any(k in p for k in ("x","y","x2","y2","r")):
                return c.json("SELECT compare_impact($1,$2,$3,$4)",s,t,ref_s,ref_t)
        x,y=pos()
        r=number("r",0,3000)
        x2=number("x2",114.322,114.371,x,float)
        y2=number("y2",34.7805,34.821,y,float)
        if not r and (abs(x2-x)<.00001 or abs(y2-y)<.00001):raise ValueError("框选范围过小，请重新选择两个对角点")
        if action=="compare":
            return c.json("SELECT compare_impact($1,$2,$3,$4,$5,$6,$7,$8,$9)",s,t,ref_s,ref_t,r,x,y,x2,y2)
        return c.json("SELECT inspect_region($1,$2,$3,$4,$5,$6,$7)",s,t,x,y,r,x2,y2)
    if action=="reachable":
        return c.json("SELECT reachable($1,$2,$3,$4)",s,t,number('id',1,2**31-1),number('budget',100,3000))
    if action=="info":
        obj=c.json(INFO_SQL)
        for row in obj['tables']:
            # 标识符来源于当前 schema 的系统目录，仍按标识符规则转义。
            row['rows']=int(c.scalar('SELECT count(*) FROM flood."'+row['name'].replace('"','""')+'"'))
        obj['examples']=[a for a,b in EXAMPLES]
        return obj
    if action=="example":
        name,sql=EXAMPLES[number('n',0,len(EXAMPLES)-1)]
        args=[s,t] if '$1' in sql else []
        rows=c.json("SELECT coalesce(json_agg(t),'[]') FROM ("+sql+") t",*args)
        plan=c.run("EXPLAIN (ANALYZE,BUFFERS) "+sql,*args)
        return dict(name=name,sql=sql,rows=rows,plan='\n'.join(a[0] for a in plan))
    if action=="export":
        return c.json("""SELECT jsonb_build_object('type','FeatureCollection','features',COALESCE(jsonb_agg(
        jsonb_build_object('type','Feature','geometry',geo(geom),'properties',to_jsonb(u)-'geom')),'[]'::jsonb)) FROM (
        SELECT scenario_id,minute,'积水面' kind,name,depth_cm,NULL::int free, risk state,NULL::int parking,NULL::bool drivable,geom FROM v_exposure WHERE scenario_id=$1 AND minute=$2
        UNION ALL SELECT scenario_id,minute,'集合点',name,NULL,free,state,NULL,NULL,geom FROM v_availability WHERE scenario_id=$1 AND minute=$2
        UNION ALL SELECT scenario_id,minute,'停车场',name,NULL,NULL,state,parking,state='可用' AND inbound_dm>=30,geom FROM v_parking WHERE scenario_id=$1 AND minute=$2
        )u""",s,t)
    if method=='POST' and action=="benchmark":return benchmark(c)
    if method=='POST' and action=="saveParking":
        spaces=number("spaces",0,100000)
        if type(p.get("enabled"))!=bool:raise ValueError("请选择开放状态")
        result=c.scalar("""UPDATE parking_lot SET spaces=$1,parked=$2,enabled=$3,revision=revision+1
           WHERE id=$4 AND revision=$5 RETURNING id""",spaces,number("parked",0,spaces),p["enabled"],
           number("id",1,2**31-1),number("revision",1,2**31-1))
        if not result:raise ValueError("记录已变化，请刷新后再操作")
        return dict(id=int(result))
    if method=='POST' and action in ("save","delete"):
        id_=number('id',0,2147483647,0)
        revision=number('revision',0,2147483647,0)
        if action=="delete":
            result=c.scalar("DELETE FROM shelter WHERE id=$1 AND revision=$2 RETURNING id",id_,revision)
        else:
            name=p.get("name","")
            if not isinstance(name,str) or not 1<=len(name.strip())<=32:raise ValueError("名称需要 1 至 32 个字符")
            if type(p.get('enabled'))!=bool:raise ValueError("请选择开放状态")
            cap=number('capacity',1,100000)
            occupied=number('occupied',0,cap)
            place=placement(*pos())
            node=place['id']
            if "spaces" in p or "parked" in p:
                raise ValueError("车位请在停车场维护中修改")
            args=[name.strip(),node,cap,occupied,p['enabled']]
            if id_:
                result=c.scalar("""UPDATE shelter SET name=$1,vertex_id=$2,capacity=$3,occupied=$4,enabled=$5,
                revision=revision+1 WHERE id=$6 AND revision=$7 RETURNING id""",*args,id_,revision)
            else:
                result=c.scalar("INSERT INTO shelter(name,vertex_id,capacity,occupied,enabled) VALUES($1,$2,$3,$4,$5) RETURNING id",*args)
        if not result:raise ValueError("记录已变化，请刷新后再操作")
        return dict(id=int(result))
    raise ValueError("无效接口")


@functools.lru_cache(1)
def base():
    with DB() as c:
        return gzip.compress(c.scalar(BASE_SQL).encode(),compresslevel=4)


class Application:
    """本机 HTTP 服务和独立的临时演示入口共用业务逻辑。"""
    def reply(self,obj,code=200,cookie=None):
        self.send_bytes(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode(),code=code,cookie=cookie)

    def handle_request(self,origin):
        u=urlsplit(self.path)
        token=session_token(self.headers.get("Cookie",""))
        if not u.path.startswith('/api/'):
            portal=u.path[1:]
            f=(WEB/("index.html" if portal in BUILTINS else portal or "index.html")).resolve()
            if WEB not in f.parents or not f.is_file():return self.send_error(404)
            if f.suffix.lower()=='.html':
                with LIMIT:
                    f=WEB/("index.html" if current_user(token) else "login.html")
            mime={'.js':'application/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml'}.get(f.suffix,'text/plain')
            return self.send_bytes(f.read_bytes(),mime+"; charset=utf-8")
        action=u.path[5:]
        with LIMIT:
            user=current_user(token)
        role=user.role if user else None
        if action=="session" and self.command=="GET":
            return self.reply(dict(app="bian",authenticated=bool(user),role=role,username=user.username if user else None))
        if action in ("login","register","logout"):
            if self.command!="POST":return self.reply(dict(error="请使用 POST"),405)
        elif not role:
            return self.reply(dict(error="请先登录"),401)
        elif role!="admin" and (self.command!="GET" or action not in USER_QUERIES):
            return self.reply(dict(error="此操作仅限管理端"),403)
        params=dict(parse_qsl(u.query,max_num_fields=20))
        if self.command=='POST':
            if self.headers.get('Origin',origin)!=origin or self.headers.get_content_type()!='application/json':
                return self.reply(dict(error="请求来源或类型不符"),403)
            length=int(self.headers.get("Content-Length",0))
            if length<2 or length>4096:raise ValueError("数据长度异常")
            params=json.loads(self.rfile.read(length))
            if not isinstance(params,dict):raise ValueError("需要 JSON 对象")
            if action in ("login","register"):
                with LIMIT:
                    result=login(params,token,register=action=="register")
                if result is None:return self.reply(dict(error="尝试次数过多，请 30 秒后再试"),429)
                if not result:return self.reply(dict(error="账号或密码错误"),401)
                new_token,user=result
                return self.reply(dict(authenticated=True,role=user.role,username=user.username),cookie=new_token)
            if action=="logout":
                with auth_lock:
                    sessions.pop(token,None)
                return self.reply(dict(authenticated=False),cookie="")
        with LIMIT:
            if action=="users":
                if self.command=="GET":return self.reply(list_users())
                manage_user(params)
                return self.reply(dict(ok=True))
            if action=="base":return self.send_bytes(base(),compressed=True)
            with DB() as c:
                c.run("BEGIN; SET LOCAL statement_timeout='15s'; SET LOCAL lock_timeout='6s'")
                if self.command=='GET':c.run("SET TRANSACTION READ ONLY")
                obj=request(c,action,params,self.command)
                c.run("COMMIT")
        self.reply(obj)

    def dispatch(self,origin):
        try:self.handle_request(origin)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):pass
        except Conflict as e:self.reply(dict(error=str(e)),409)
        except (ValueError,TypeError,OverflowError) as e:self.reply(dict(error=str(e)),400)
        except DBError as e:
            if "duplicate key" in str(e):return self.reply(dict(error="名称或选址已存在"),409)
            traceback.print_exc()
            self.reply(dict(error="数据库请求失败，请检查服务日志"),500)
        except Exception:
            traceback.print_exc()
            self.reply(dict(error="服务异常，请检查服务日志"),500)


class Handler(Application,BaseHTTPRequestHandler):
    def send_bytes(self,data,content="application/json; charset=utf-8",code=200,compressed=False,cookie=None):
        self.send_response(code)
        self.send_header("Content-Type",content)
        self.send_header("Cache-Control","no-store")
        if cookie is not None:
            expiry="" if cookie else "; Max-Age=0"
            self.send_header("Set-Cookie",f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict{expiry}")
        self.send_header("X-Content-Type-Options","nosniff")
        if compressed:self.send_header("Content-Encoding","gzip")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        host=self.headers.get("Host","")
        if host not in (f"127.0.0.1:{PORT}",f"localhost:{PORT}"):
            return self.reply(dict(error="只允许本机访问"),403)
        self.dispatch(f'http://{host}')
    do_POST=do_GET


if __name__=="__main__":
    setup()
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    url=f'http://127.0.0.1:{PORT}/'
    print("汴安已启动  "+url+"  按 Ctrl+C 结束网页服务。",flush=True)
    if not os.getenv("BIAN_NO_BROWSER"):threading.Timer(0.6,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

