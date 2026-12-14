"""生成可移交源代码包，只收录白名单文件。"""
from pathlib import Path
import hashlib
import zipfile
import json
import sqlite3
from io import BytesIO

root=Path(__file__).resolve().parents[1]
files=[root/i for i in ('README.md','先读我.txt','启动系统.cmd','停止课设数据库.cmd','打开SQL控制台.cmd','server.py','accounts.py','launch.py','db.py','bench.py','runoff.py','requirements-model.txt','.gitignore')]
for directory in ('web','sql','data','docs','tools','tests','GIS'):
    for p in sorted((root/directory).rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts and not p.name.startswith(('~','.')) and not p.name.endswith(('~','-wal','-shm','.pyc','.log')):
            files.append(p)
archive=root/'汴安-开封古城洪涝避险系统-完整课设.zip'
manifest=[]
keypath=root/'.runtime/local.key'
key=keypath.read_bytes().strip() if keypath.exists() else None
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
    for p in files:
        data=p.read_bytes()
        name=p.relative_to(root).as_posix()
        if key and key in data:raise ValueError('不允许打包口令')
        if p.suffix in ('.pptx','.docx','.qgz'):
            with zipfile.ZipFile(BytesIO(data)) as nested:assert nested.testzip() is None
        z.writestr('汴安/'+name,data)
        manifest.append(hashlib.sha256(data).hexdigest()+'  '+name)
    z.writestr('汴安/SHA256SUMS.txt','\n'.join(manifest)+'\n')
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for line in z.read('汴安/SHA256SUMS.txt').decode().splitlines():
        sha,name=line.split('  ',1)
        assert hashlib.sha256(z.read('汴安/'+name)).hexdigest()==sha
    print(len(files),'files verified,',archive.stat().st_size,'bytes')
    print(archive)
