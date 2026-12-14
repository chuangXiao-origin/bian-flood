"""为临时演示从静态种子建独立数据库。不会复制本机用户或维护记录。"""
import os
import re
import secrets
from db import DB, PORT, RUNTIME, setup, start

STATE = RUNTIME / "public"
LOGINS = STATE / "公网账号.txt"
DB_SECRET = STATE / "web.key"
DATABASE = "bian_public"
WEB_ROLE = "bian_web"


def dsn(user, password):
    return (f"host=127.0.0.1 port={PORT} dbname={DATABASE} "
            f"user={user} password={password} connect_timeout=5")


def prepare():
    if os.getenv("BIAN_DSN"):
        raise SystemExit("临时入口只支持项目本机实例。")
    start()
    STATE.mkdir(exist_ok=True)
    with DB() as admin:
        db_exists = admin.scalar("SELECT 1 FROM pg_database WHERE datname=$1", DATABASE)
        role_exists = admin.scalar("SELECT 1 FROM pg_roles WHERE rolname=$1", WEB_ROLE)
        if (db_exists or role_exists) and not DB_SECRET.exists():
            raise SystemExit("已有同名数据库或角色，停止以免覆盖。")
        if not DB_SECRET.exists():
            with DB_SECRET.open("x", encoding="ascii") as f:
                f.write(secrets.token_hex(32))
        password = DB_SECRET.read_text("ascii").strip()
        if not re.fullmatch("[0-9a-f]{64}", password):
            raise SystemExit("临时数据库凭据格式异常。")
        if not db_exists:
            admin.run(f"CREATE DATABASE {DATABASE} TEMPLATE template0")
        if not role_exists:
            admin.run(f"CREATE ROLE {WEB_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                      f"NOINHERIT CONNECTION LIMIT 10 PASSWORD '{password}'")
    os.environ["BIAN_DSN"] = dsn("river", (RUNTIME / "local.key").read_text("ascii").strip())
    try:
        setup()
        with DB() as db:
            db.run("""
                BEGIN;
                REVOKE CREATE ON SCHEMA public FROM PUBLIC;
                GRANT USAGE ON SCHEMA flood TO bian_web;
                GRANT SELECT ON ALL TABLES IN SCHEMA flood TO bian_web;
                GRANT USAGE ON ALL SEQUENCES IN SCHEMA flood TO bian_web;
                GRANT INSERT, UPDATE, DELETE ON app_user,shelter TO bian_web;
                GRANT UPDATE ON parking_lot TO bian_web;
                GRANT INSERT ON change_log,inundation,wet_edge,impact,pond TO bian_web;
                GRANT INSERT, UPDATE ON storm TO bian_web;
                GRANT INSERT, UPDATE, DELETE ON footprint TO bian_web;
                COMMIT;
            """)
        os.environ["BIAN_DSN"] = dsn(WEB_ROLE, password)
        with DB() as db:
            assert db.scalar("SELECT current_user") == WEB_ROLE
            assert db.scalar("SELECT count(*) FROM scenario") == "3"
    finally:
        del os.environ["BIAN_DSN"]
    if not LOGINS.exists():
        with LOGINS.open("x", encoding="utf-8") as f:
            for username in ("admin", "user"):
                f.write(f"{username} {secrets.token_urlsafe(20)}\n")
    print("演示数据库已就绪，登录凭据仅保存在本机 .runtime/public/公网账号.txt。")


if __name__ == "__main__":
    prepare()
