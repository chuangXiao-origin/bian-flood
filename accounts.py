"""本机账号。内置账号由环境配置，数据库只接收普通用户。"""
import hashlib
import os
import re
import secrets
from typing import NamedTuple

from db import DB


BUILTINS = {
    "admin": (os.getenv("BIAN_USER", "").strip() or "admin", os.getenv("BIAN_PASSWORD") or "Bian@2026"),
    "user": (os.getenv("BIAN_VIEWER", "").strip() or "user", os.getenv("BIAN_VIEWER_PASSWORD") or "User@2026"),
}
RESERVED = {name.casefold() for name, _ in BUILTINS.values()}
if len(RESERVED) != len(BUILTINS):
    raise ValueError("管理端和用户端的账号不能相同，请检查 BIAN_USER 和 BIAN_VIEWER")


class Conflict(Exception):
    pass


class Identity(NamedTuple):
    role: str
    username: str
    user_id: int | None = None
    revision: int | None = None

    def active(self):
        if self.user_id is None:
            return True
        # 停用后再启用、重置密码或删除重建，都不能恢复旧会话。
        with DB() as db:
            return bool(db.scalar("SELECT 1 FROM app_user WHERE id=$1 AND revision=$2 AND enabled",
                                  self.user_id, self.revision))


def credentials(params):
    name, password = params.get("username"), params.get("password")
    if not isinstance(name, str) or not name.strip() or "\x00" in name or not isinstance(password, str):
        raise ValueError("请输入账号和密码")
    return name.strip(), password


def password_hash(password):
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise ValueError("密码需为 8–128 个字符，不能全为空格")
    salt = secrets.token_bytes(16)
    rounds = 600_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}"


def authenticate(params):
    name, password = credentials(params)
    key = name.casefold()
    for role, (username, expected) in BUILTINS.items():
        if username.casefold() == key:
            if secrets.compare_digest(password.encode(), expected.encode()):
                return Identity(role, username)
            return None
    with DB() as db:
        rows = db.run("SELECT id,username,password_hash,revision FROM app_user WHERE username_key=$1 AND enabled", key)
    if not rows:
        return None
    uid, username, stored, revision = rows[0]
    scheme, rounds, salt, expected = stored.split("$")
    if scheme != "pbkdf2_sha256":
        return None
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    if secrets.compare_digest(digest.hex(), expected):
        return Identity("user", username, int(uid), int(revision))
    return None


def create_user(params):
    if "role" in params:
        raise ValueError("只能创建普通用户")
    name, password = credentials(params)
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_.-]{3,32}", name):
        raise ValueError("账号限 3–32 位中文、字母、数字或 _ . -")
    key = name.casefold()
    if key in RESERVED:
        raise Conflict("账号已存在，请换一个账号")
    hashed = password_hash(password)
    with DB() as db:
        uid = db.scalar("""INSERT INTO app_user(username,username_key,password_hash)
                           VALUES ($1,$2,$3) ON CONFLICT (username_key) DO NOTHING RETURNING id""",
                        name, key, hashed)
    if uid is None:
        raise Conflict("账号已存在，请换一个账号")
    return Identity("user", name, int(uid), 1)


def list_users():
    users = [dict(username=name, role=role, enabled=True, builtin=True)
             for role, (name, _) in BUILTINS.items()]
    with DB() as db:
        rows = db.run("""SELECT id,username,enabled,to_char(created_at,'YYYY-MM-DD HH24:MI'),revision
                         FROM app_user ORDER BY id DESC""")
    users.extend(dict(id=int(uid), username=name, role="user", enabled=enabled=="t",
                      created=created, revision=int(revision), builtin=False)
                 for uid, name, enabled, created, revision in rows)
    return users


def manage_user(params):
    action = params.get("action")
    if action == "create":
        create_user(params)
        return
    uid, revision = params.get("id"), params.get("revision")
    if type(uid) is not int or type(revision) is not int or not 0 < uid < 2**31 or not 0 < revision < 2**31:
        raise ValueError("请选择可管理的普通用户")
    if action == "reset":
        stmt = "UPDATE app_user SET password_hash=$3,revision=revision+1"
        args = [password_hash(params.get("password"))]
    elif action in ("enable", "disable"):
        stmt = "UPDATE app_user SET enabled=$3,revision=revision+1"
        args = [action == "enable"]
    elif action == "delete":
        stmt = "DELETE FROM app_user"
        args = []
    else:
        raise ValueError("未知的用户管理操作")
    with DB() as db:
        if not db.scalar(stmt+" WHERE id=$1 AND revision=$2 RETURNING id", uid, revision, *args):
            raise Conflict("账号已变更或已删除，请刷新列表后重试")
