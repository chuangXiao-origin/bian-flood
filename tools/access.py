"""从本地 GLO-30 瓦片和同版 OSM 快照构建离线节点高程与路宽情景。"""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[1]
TILE = "Copernicus_DSM_COG_10_N34_00_E114_00_DEM"
URL = f"https://copernicus-dem-30m.s3.amazonaws.com/{TILE}/{TILE}.tif"
CREDIT = ("produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and "
          "Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.")


def passage(tags):
    # 课设路宽假设（分米），快照中没有 width 或 maxwidth 标签。
    if tags.get("service") == "alley":
        return 25
    return {"service": 30, "living_street": 35, "residential": 40,
            "unclassified": 45}.get(tags["highway"], 60)


def build(path):
    def load(name):
        return json.loads((ROOT / name).read_text("utf8"))
    nodes = load("data/kaifeng.json")["nodes"]
    ways = {row[0] for row in load("data/vehicle.json")["vehicle"]}
    widths = sorted([n, passage(t)] for k, n, t, _ in load(".work/osm.json") if k == "w" and n in ways)
    assert len(widths) == len(ways)
    # 研究区中心纬度处，1 角秒约为南北 30.82 米、东西 25.42 米。
    dy, dx = np.mgrid[-10:11, -12:13]
    neighborhood = (dy * 30.82)**2 + (dx * 25.42)**2 <= 300**2
    terrain = []
    with rasterio.open(path) as f:
        if (f.width, f.height) != (3600, 3600) or not f.bounds.left < 114.33 < f.bounds.right:
            raise ValueError("请使用开封所在的 N34 E114 GLO-30 瓦片")
        a = f.read(1, masked=True)
        rows, cols = rasterio.transform.rowcol(f.transform, *zip(*[p[1:] for p in nodes]))
        for (vid, _, _), y, x in zip(nodes, rows, cols):
            window = a[y-10:y+11, x-12:x+13]
            if window.shape != neighborhood.shape or np.ma.count_masked(window) or not np.isfinite(window).all():
                raise ValueError(f"节点 {vid} 高程不完整")
            near = np.median(window.data[9:12, 11:14])
            around = np.median(window.data[neighborhood])
            terrain.append([vid, round(float(near), 1), round(float(around), 1)])
    seed = dict(source=URL, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                credit=CREDIT, terrain=terrain, widths=widths)
    (ROOT/"data/access.json").write_text(json.dumps(seed, ensure_ascii=False, separators=(',', ':')), "utf8")
    print(len(terrain), "个节点，", len(widths), "条机动车源线")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
