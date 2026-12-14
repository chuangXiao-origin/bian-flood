"""仅用于临时演示。Waitress 只监听本机，Cloudflare Quick Tunnel 提供临时地址。"""
from collections import OrderedDict, deque
from email.message import Message
import os
import re
import shutil
import subprocess
import threading
import time

from waitress import create_server
from werkzeug.wrappers import Request, Response
from public_db import STATE, WEB_ROLE, DB_SECRET, LOGINS, dsn, prepare


def configure():
    # 在加载账号模块前设置演示实例配置，缺失时不回退到本机演示口令。
    names = dict(line.split() for line in LOGINS.read_text("utf-8").splitlines())
    if min(len(names["admin"]), len(names["user"])) < 20:
        raise SystemExit("公网演示需使用独立长密码。")
    os.environ.update(BIAN_DSN=dsn(WEB_ROLE, DB_SECRET.read_text("ascii").strip()),
                      BIAN_PORT="18765", BIAN_USER="admin", BIAN_PASSWORD=names["admin"],
                      BIAN_VIEWER="user", BIAN_VIEWER_PASSWORD=names["user"])


class RateLimit:
    def __init__(self):
        self.clients = OrderedDict()
        self.lock = threading.Lock()

    def allow(self, key, limit, period):
        with self.lock:
            now = time.monotonic()
            hits = self.clients.setdefault(key, deque())
            self.clients.move_to_end(key)
            if len(self.clients) > 4096:
                self.clients.popitem(last=False)
            while hits and hits[0] <= now - period:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True


def build_app():
    import server
    rate = RateLimit()
    paths = {"/", "/user", "/admin", "/index.html", "/login.html"}
    paths.update("/"+p.relative_to(server.WEB).as_posix() for p in server.WEB.rglob("*")
                 if p.suffix in {".css", ".js", ".svg", ".png"} and not p.is_symlink())

    class Exchange(server.Application):
        def __init__(self, req):
            self.command = req.method
            self.path = req.path + "?" + req.query_string.decode("ascii", "replace")
            self.headers = Message()
            for field in ("Cookie", "Content-Type", "Content-Length", "Origin"):
                if field in req.headers:
                    self.headers[field] = req.headers[field]
            self.rfile = req.stream

        def send_error(self, status):
            self.response = Response(status=status)

        def send_bytes(self, data, content="application/json; charset=utf-8", code=200,
                       compressed=False, cookie=None):
            self.response = Response(data, code, content_type=content)
            if compressed:
                self.response.headers["Content-Encoding"] = "gzip"
            if cookie is not None:
                self.response.set_cookie(server.COOKIE, cookie, path="/", httponly=True,
                                         secure=True, samesite="Strict", max_age=None if cookie else 0)

    def handle(req):
        if not app.host or req.headers.get("Host") != app.host:
            return Response(status=403)
        origin = "https://" + app.host
        if req.scheme != "https":
            return Response(status=308, headers={"Location": origin + "/"})
        if req.method not in ("GET", "POST", "HEAD"):
            return Response(status=405)
        if not (req.path in paths or re.fullmatch("/api/[a-zA-Z]+",req.path)):
            return Response(status=404)
        if req.method == "POST" and req.headers.get("Origin") != origin:
            return Response(status=403)
        ip = req.headers.get("CF-Connecting-IP", "local")
        if req.path.startswith("/api/"):
            allowed = rate.allow((ip, "all"), 180, 60)
            if req.path == "/api/register":
                allowed = allowed and rate.allow((ip, "register"), 5, 600) and rate.allow("signup", 100, 3600)
            if req.path == "/api/login":
                allowed = allowed and rate.allow((ip, "login"), 15, 60)
            if not allowed:
                return Response('{"error":"操作过于频繁，请稍后再试"}', 429, mimetype="application/json")
        exchange = Exchange(req)
        if req.method == "HEAD":
            exchange.command = "GET"
        exchange.dispatch(origin)
        return exchange.response

    @Request.application
    def app(req):
        res = handle(req)
        res.headers.update({
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Robots-Tag": "noindex, nofollow",
            "Content-Security-Policy": ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                        "img-src 'self' data: blob:; object-src 'none'; "
                                        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
        })
        return res
    app.host = None
    return app


def run():
    binary = shutil.which("cloudflared")
    if not binary:
        raise SystemExit("请先安装 cloudflared。")
    prepare()
    configure()
    app = build_app()
    service = create_server(app, host="127.0.0.1", port=18765, threads=6,
                            max_request_header_size=16384, max_request_body_size=4097,
                            channel_timeout=40, connection_limit=96, trusted_proxy="127.0.0.1",
                            trusted_proxy_headers={"x-forwarded-proto"})
    # 不加载已有隧道、域名或应用凭据。
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("BIAN_", "TUNNEL_", "CLOUDFLARE_"))}
    env.update(HOME=str(STATE), USERPROFILE=str(STATE))
    config = STATE / "quick.yml"
    config.write_text("no-autoupdate: true\n", "ascii")
    command = [binary, "tunnel", "--config", str(config), "--no-autoupdate",
               "--protocol", "http2", "--url", "http://127.0.0.1:18765"]
    url_file, stop = STATE/"url.txt", STATE/"stop"
    url_file.unlink(missing_ok=True)
    stop.unlink(missing_ok=True)
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    log = STATE/"tunnel.log"
    try:
        with log.open("wb") as output:
            tunnel = subprocess.Popen(command, cwd=STATE, env=env, stdout=output, stderr=output,
                                      stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                while tunnel.poll() is None and not stop.exists():
                    if not app.host:
                        match = re.search(r"https://([a-z0-9-]+\.trycloudflare\.com)\b",
                                          log.read_text("utf-8",errors="replace"))
                        if match:
                            app.host = match[1]
                            url_file.write_text(match[0]+"/\n", "ascii")
                            print(match[0]+"/", flush=True)
                    time.sleep(1)
                if not stop.exists():
                    raise SystemExit("临时隧道已关闭，请检查 .runtime/public/tunnel.log")
            finally:
                if tunnel.poll() is None:
                    tunnel.terminate()
                    tunnel.wait(timeout=10)
    finally:
        service.close()
        url_file.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
