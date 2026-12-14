"""汴安的教学用网格蓄水模型。每次计算独立从干燥状态开始。"""
import json
from pathlib import Path
from functools import lru_cache

DATA=Path(__file__).resolve().parent/'data'
DEFAULTS={1:[3,6,11,5,3,0],2:[6,14,26,9,5,0],3:[10,25,45,15,5,0]}
DRAIN=18
THRESHOLD_MM=50
INFILTRATION=(4,1,12)

@lru_cache(maxsize=1)
def grid():
    return json.loads((DATA/'grid.json').read_text('utf8'))

def simulate(rain,drain,source=None):
    import numpy as np
    from scipy.ndimage import label
    g=source if source is not None else grid()
    shape=(g['height'],g['width'])
    def matrix(key):
        return np.asarray(g[key],dtype=float).reshape(shape)
    z=matrix('elevation')
    area=matrix('area')
    land=area>0
    inv=np.divide(1.,area,out=np.zeros(shape),where=land)
    # Water is in millimetres; m² × mm gives litres.
    step=30
    steps=1800//step
    infiltration=np.take(INFILTRATION,matrix('cover').astype(int))*step/3600
    pipes=matrix('drain')*drain*step/3600
    outlet=np.minimum(.6,.2*matrix('shore')/g['cell'])
    h=np.zeros(shape)
    edges=[]
    for first,second in ((np.s_[:-1,:],np.s_[1:,:]),(np.s_[:,:-1],np.s_[:,1:])):
        edges.append((first,second,1000.*(z[first]-z[second]),.2*np.minimum(area[first],area[second])))
    total_area=area.sum()
    rain_sum=soil_sum=pipe_sum=lake_sum=0.
    frames=[]
    for minute,amount in enumerate([0]+list(rain)):
        if minute:
            rain_sum+=amount
            for _ in range(steps):
                h+=land*(amount/steps)
                loss=np.minimum(h,infiltration)
                h-=loss
                soil_sum+=(loss*area).sum()
                loss=np.minimum(h,pipes)
                h-=loss
                pipe_sum+=(loss*area).sum()
                # Simultaneous conservative transfer to lower water surfaces. Each
                # outgoing face takes at most 20% of the donor's available water.
                balance=np.zeros_like(h)
                for a,b,dz,contact in edges:
                    flux=np.clip((dz+h[a]-h[b])*.5,-h[b],h[a])*contact
                    balance[a]-=flux
                    balance[b]+=flux
                h+=balance*inv
                # One-way receiving water boundary, no lake backwater.
                loss=h*outlet
                h-=loss
                lake_sum+=(loss*area).sum()
        retained=(h*area).sum()
        residual=total_area*rain_sum-soil_sum-pipe_sum-retained-lake_sum
        if not np.isfinite(h).all() or h.min() < -1e-8 or abs(residual)>max(.01,total_area*rain_sum*1e-9):
            raise ArithmeticError('网格水量平衡校验失败')
        mask=h>=THRESHOLD_MM
        regions,n=label(mask)  # Four-neighbour connected inundation patches.
        mm=np.floor(h).astype(int).ravel()
        indexes=np.flatnonzero(mask)
        frames.append(dict(minute=minute*30,rain=rain_sum,drained=round(pipe_sum/total_area,4),
          infiltrated=round(soil_sum/total_area,4),stored=round(retained/total_area,4),
          lake=round(lake_sum/total_area,4),error_l=round(residual,6),patches=int(n),
          depths=mm.tolist(),wet=[[int(i),int(regions.flat[i])] for i in indexes]))
    return dict(rain=list(rain),drain=drain,threshold=THRESHOLD_MM,frames=frames)

if __name__=='__main__':
    import time
    runs={}
    for key,pattern in DEFAULTS.items():
        start=time.perf_counter()
        runs[key]=simulate(pattern,DRAIN)
        print(key,round(time.perf_counter()-start,2),[(row['patches'],len(row['wet']),max(row['depths'])) for row in runs[key]['frames']])
    (DATA/'runs.json').write_text(json.dumps({'runs':runs},separators=(',',':')),'utf8')
