"""从构建步行路网的同一份快照读取机动车权限。保留 OSM 原始节点顺序。"""
from pathlib import Path
import json
from collections import Counter

root=Path(__file__).resolve().parents[1]
classes=set("primary secondary tertiary unclassified residential living_street service primary_link secondary_link tertiary_link".split())

def direction(tags):
    if tags.get("highway") not in classes or tags.get("service") in ("driveway","drive-through"):
        return None
    if any(tags.get(key,"yes") not in ("yes","permissive","designated")
           for key in ("access","vehicle","motor_vehicle","motorcar")):
        return None
    if any(k.endswith(":conditional") for k in tags):
        return None
    default="yes" if tags.get("junction")=="roundabout" else "no"
    sign=next((tags[k] for k in ("oneway:motorcar","oneway:motor_vehicle","oneway:vehicle","oneway") if k in tags),default)
    return {"yes":1,"true":1,"1":1,"-1":-1,"no":0,"false":0,"0":0}.get(sign)

def build():
    base=json.loads((root/'data/kaifeng.json').read_text('utf8'))
    ways={i for i,*_ in base['edge']}
    src={n:(tags,[p[0] for p in g]) for k,n,tags,g in json.loads((root/'.work/osm.json').read_text('utf8')) if k=='w' and n in ways}
    pairs={n:set(zip(nodes,nodes[1:])) for n,(_,nodes) in src.items()}
    assert all((a,b) in pairs[n] for n,a,b,*_ in base['edge']),"OSM 节点顺序与底图不一致"
    roads=[[n,d] for n,(tags,_) in sorted(src.items()) if (d:=direction(tags)) is not None]
    print('全部道路',len(src),'机动车方向',Counter(r[1] for r in roads))
    (root/'data/vehicle.json').write_text(json.dumps({'vehicle':roads},separators=(',',':')),'utf8')

if __name__=='__main__':build()
