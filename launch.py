"""双击启动。已运行时只打开本机页面。"""
import json
import os
import runpy
import webbrowser
import urllib.request
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
url="http://127.0.0.1:"+os.getenv("BIAN_PORT","8765")+"/"
client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with client.open(url+"api/session",timeout=2) as r:
        found=json.load(r).get('app')=='bian'
except (OSError,ValueError):
    found=False
if found:
    webbrowser.open(url)
else:
    try:
        runpy.run_path("server.py",run_name="__main__")
    except (OSError,ImportError) as e:
        print("请检查 Python 和带 PostGIS、pgRouting 的数据库 bin 目录，并确认端口未占用。参见 README.md。")
        raise
