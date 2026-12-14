"""生成研究区 30 米正方形计算网格。只在更换地表和底图时运行。"""
from pathlib import Path
import json
import hashlib
import numpy as np
from pyproj import Transformer
import rasterio
from scipy.ndimage import median_filter,gaussian_filter,map_coordinates
import shapely as sh
from shapely.geometry import shape,LineString,box,Polygon

ROOT=Path(__file__).resolve().parents[1]

def build(dem):
    d=json.loads((ROOT/'data/kaifeng.json').read_text('utf8'))
    forward=Transformer.from_crs(4326,32650,always_xy=True)
    def utm(g):
        return sh.transform(g,forward.transform,interleaved=False)
    x,y,x2,y2=d['bounds']
    boundary=utm(Polygon([(x,y),(x,y2),(x2,y2),(x2,y)]))
    features={}
    for _,name,kind,g in d['backdrop']:
        if kind in ('water','green','river','major','main','minor'):
            features.setdefault(kind,[]).append(utm(shape(g)))
    drains=[]
    for k,n,t,g in json.loads((ROOT/'.work/osm.json').read_text('utf8')):
        if k=='w' and t.get('waterway')=='drain' and len(g)>1:
            line=utm(LineString([p[1:] for p in g]))
            if line.intersects(boundary):
                drains.append(line)
    lakes=sh.union_all(sh.make_valid(features['water']))
    land=boundary.difference(lakes)
    left,bottom,right,top=boundary.bounds
    step=30
    left=int(np.floor(left/step))*step
    top=int(np.ceil(top/step))*step
    w=int(np.ceil((right-left)/step))
    h=int(np.ceil((top-bottom)/step))
    # Use a 3-cell halo so the crop itself introduces no elevation discontinuity.
    yy,xx=np.indices((h+6,w+6))
    lon,lat=Transformer.from_crs(32650,4326,always_xy=True).transform(left+(xx-2.5)*step,top-(yy-2.5)*step)
    with rasterio.open(dem) as src:
        col,row=(~src.transform)*(lon,lat)
        height=map_coordinates(src.read(1,masked=True).filled(np.nan),[row-.5,col-.5],order=1,cval=np.nan)
    if not np.isfinite(height).all():
        raise ValueError('地表高程未覆盖研究区')
    height=gaussian_filter(median_filter(height,3),.7)[3:-3,3:-3]
    rows,cols=np.indices((h,w))
    a,b=left+cols*step,top-rows*step
    cells=sh.box(a,b-step,a+step,b)
    sh.prepare(land)
    interior=sh.contains(land,cells)
    border=sh.intersects(land,cells)&~interior
    geoms=cells.copy()
    geoms[border]=sh.intersection(cells[border],land)
    area=sh.area(geoms)
    area[~(interior|border)]=0
    wet=area<.01
    area[wet]=0
    shore=np.zeros_like(area)
    shore[border]=sh.length(sh.intersection(cells[border],lakes.boundary))
    pts=sh.points(a+15,b-15)
    def close(items,dist):
        mask=np.zeros(h*w,dtype=bool)
        if items:
            ind,_=sh.STRtree(items).query(pts.ravel(),predicate='dwithin',distance=dist)
            mask[ind]=True
        return mask.reshape(h,w)
    road=close(features['major']+features['main']+features['minor'],18)
    green=close(features['green'],0)&~road
    canal=close(features['river']+drains,38)|close([lakes],26)
    # 空间差异仅为教学假设，系数表示相对于排水参数的倍率。
    factor=np.where(canal,1.6,np.where(road,1.15,np.where(green,.45,.8)))
    cover=np.where(road,1,np.where(green,2,0))
    def flat(v):return np.asarray(v).ravel().tolist()
    clipped=[sh.to_wkb(poly,hex=True) if 0<ar<899.99999 else None for poly,ar in zip(geoms.flat,area.flat)]
    grid=dict(width=w,height=h,cell=step,left=left,top=top,clipped=clipped,
              elevation=flat(np.round(height.astype(float),2)),area=flat(np.round(area,4)),shore=flat(np.round(shore,2)),
              cover=flat(cover),drain=flat(factor),drain_ways=len(drains),
              dem_hash=hashlib.sha256(Path(dem).read_bytes()).hexdigest())
    assert grid['dem_hash']==json.loads((ROOT/'data/access.json').read_text('utf8'))['sha256']
    (ROOT/'data/grid.json').write_text(json.dumps(grid,separators=(',',':')),'utf8')
    print(w,h,len(area[~wet]),area.sum(),height.min(),height.max(),len(drains))

if __name__=='__main__':
    import sys
    build(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'.work/dem34.tif')
