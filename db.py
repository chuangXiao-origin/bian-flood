"""本机演示实例与 libpq 参数绑定。仅依赖 Python 标准库及数据库自带的客户端。"""
import ctypes as ct
import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
PORT = int(os.getenv("BIAN_PGPORT", "56438"))
os.chdir(ROOT)
BIN = Path(os.getenv("BIAN_PGBIN") or (Path(shutil.which("pg_ctl") or r"D:\Beyon\bin\pg_ctl.exe").parent))
if os.name == "nt" and BIN.is_dir():
    dll_path = os.add_dll_directory(str(BIN))
    lib = ct.CDLL(str(BIN / "libpq.dll"))
else:
    import ctypes.util
    lib = ct.CDLL(ctypes.util.find_library("pq") or "libpq.so")

P, S, I = ct.c_void_p, ct.c_char_p, ct.c_int
def bind(name, result, *args):
    f = getattr(lib, "PQ"+name)
    f.restype, f.argtypes = result, args
    return f

connect = bind("connectdb", P, S)
status = bind("status", I, P)
error = bind("errorMessage", S, P)
finish = bind("finish", None, P)
execute = bind("exec", P, P, S)
params = bind("execParams", P, P, S, I, P, ct.POINTER(S), P, P, I)
result_status = bind("resultStatus", I, P)
result_error = bind("resultErrorMessage", S, P)
nrows = bind("ntuples", I, P)
ncols = bind("nfields", I, P)
value = bind("getvalue", S, P, I, I)
is_null = bind("getisnull", I, P, I, I)
clear = bind("clear", None, P)


class DBError(Exception):
    pass


class DB:
    def __init__(self):
        dsn = os.getenv("BIAN_DSN")
        if not dsn:
            key = (RUNTIME / "local.key").read_text("ascii").strip()
            dsn = f"host=127.0.0.1 port={PORT} user=river dbname=postgres password={key} connect_timeout=5"
        self.conn = connect(dsn.encode())
        if status(self.conn) != 0:
            message = error(self.conn).decode("utf-8","replace")
            finish(self.conn)
            raise DBError(message)
        self.run("SET client_encoding='UTF8'; SET search_path=flood,public; SET timezone='Asia/Shanghai'; SET client_min_messages=warning;")

    def run(self, sql, *args):
        if args:
            vals = (S*len(args))(*(None if a is None else str(a).encode("utf-8") for a in args))
            r = params(self.conn, sql.encode("utf-8"), len(vals), None, vals, None, None, 0)
        else:
            r = execute(self.conn, sql.encode("utf-8"))
        if not r:
            raise DBError(error(self.conn).decode("utf8","replace"))
        try:
            if result_status(r) not in (1, 2):
                raise DBError(result_error(r).decode("utf8","replace"))
            return [[None if is_null(r,i,j) else value(r,i,j).decode() for j in range(ncols(r))] for i in range(nrows(r))]
        finally:
            clear(r)

    def scalar(self, sql, *args):
        rows = self.run(sql,*args)
        return rows[0][0] if rows else None

    def json(self, sql, *args):
        return json.loads(self.scalar(sql,*args) or "null")

    def __enter__(self):
        return self

    def __exit__(self,*args):
        finish(self.conn)


def command(name, *args, check=True):
    return subprocess.run([str(BIN/name), *map(str,args)], cwd=ROOT, check=check,
                          env=dict(os.environ,PGPORT=str(PORT)),
                          stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def start():
    if os.getenv("BIAN_DSN"):
        return
    RUNTIME.mkdir(exist_ok=True)
    key = RUNTIME/"local.key"
    if not (RUNTIME/"cluster"/"PG_VERSION").exists():
        print("正在初始化课设专用数据库（仅首次运行）…", flush=True)
        key.write_text(secrets.token_hex(24)+"\n", "ascii")
        command("initdb","-D",".runtime/cluster","-E","UTF8","--locale=C","-U","river",
                "--auth=scram-sha-256","--pwfile=.runtime/local.key")
    if command("pg_ctl","-D",".runtime/cluster","status",check=False).returncode:
        command("pg_ctl","-D",".runtime/cluster","-l",".runtime/server.log","-o",
                f"-h 127.0.0.1 -p {PORT} -c jit=off -c max_connections=35","-w","start")


def stop():
    if not os.getenv("BIAN_DSN") and (RUNTIME/"cluster"/"postmaster.pid").exists():
        command("pg_ctl","-D",".runtime/cluster","stop","-m","fast")


def load(name):
    return (ROOT/"sql"/name).read_text(encoding="utf8")


def setup():
    start()
    with DB() as db:
        db.run("BEGIN; SELECT pg_advisory_xact_lock(3265012);")
        fresh = db.scalar("SELECT to_regclass('flood.scenario') IS NULL") == "t"
        mobility = db.scalar("SELECT to_regclass('flood.vehicle_way') IS NULL") == "t"
        if fresh:
            print("正在导入地图与路网…",flush=True)
            db.run(load("01_schema.sql"))
        if mobility:
            db.run("CREATE TEMP TABLE source_file(doc jsonb) ON COMMIT DROP")
            for name in (["kaifeng","exercise","vehicle"] if fresh else ["vehicle"]):
                db.run("INSERT INTO source_file VALUES($1::jsonb)", (ROOT/"data"/(name+".json")).read_text("utf8"))
            if fresh:
                for name in ("02_import.sql","03_analysis.sql","04_routes.sql"):
                    db.run(load(name))
            db.run(load("07_mobility.sql"))
        if db.scalar("SELECT to_regprocedure('flood.dashboard(integer,integer)') IS NULL")=="t":
            db.run(load("08_sites.sql"))
        if db.scalar("SELECT to_regclass('flood.terrain') IS NULL")=="t":
            if not mobility:
                db.run("CREATE TEMP TABLE source_file(doc jsonb) ON COMMIT DROP")
            db.run("INSERT INTO source_file VALUES($1::jsonb)", (ROOT/"data/access.json").read_text("utf8"))
            db.run(load("09_access.sql"))
        if db.scalar("SELECT to_regclass('flood.parking_lot') IS NULL")=="t":
            db.run("CREATE TEMP TABLE IF NOT EXISTS source_file(doc jsonb) ON COMMIT DROP")
            db.run("INSERT INTO source_file VALUES($1::jsonb)", (ROOT/"data/parking.json").read_text("utf8"))
            db.run(load("10_parking.sql"))
        # 旧版筛查还引用积水面。只升级函数，保留已有情景和维护数据。
        screen=db.scalar("SELECT prosrc FROM pg_proc WHERE oid=to_regprocedure('flood.screen_terrain()')")
        if screen is None or 'inundation' in screen:
            db.run(load("11_comparison.sql"))
        if db.scalar("SELECT to_regclass('flood.flow_cell') IS NULL")=="t":
            db.run("CREATE TEMP TABLE IF NOT EXISTS source_file(doc jsonb) ON COMMIT DROP")
            for name in ("grid","runs"):
                db.run("INSERT INTO source_file VALUES($1::jsonb)", (ROOT/"data"/(name+".json")).read_text("utf8"))
            db.run(load("12_runoff.sql"))
            db.run(load("13_delta.sql"))
        if db.scalar("SELECT to_regclass('flood.app_user') IS NULL")=="t":
            db.run(load("14_accounts.sql"))
        db.run("COMMIT")
        if mobility:print("人车路网已就绪。",flush=True)


if __name__=="__main__":
    action = sys.argv[1] if len(sys.argv)>1 else "init"
    if action=="stop":
        stop()
    elif action=="shell":
        setup()
        if os.getenv("BIAN_DSN"):
            raise SystemExit("使用外部连接时请从自己的 SQL 客户端连接。")
        env = dict(os.environ,PGPASSWORD=(RUNTIME/"local.key").read_text().strip(),PGCLIENTENCODING="UTF8",PGOPTIONS="-c search_path=flood,public")
        subprocess.run([str(BIN/"psql"),"-X","-h","127.0.0.1","-p",str(PORT),"-U","river","-d","postgres"],env=env)
    elif action=="start":
        start()
        with DB() as db:
            print(db.scalar("select version()"))
    else:
        setup()
