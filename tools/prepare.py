"""OSM 共享节点构无向图。背景保留缓冲区，分析限定在研究窗口。"""
from pathlib import Path
from collections import defaultdict,Counter
from shapely.geometry import box, Point, LineString, MultiPolygon, mapping
import json

B=(114.322,34.7805,114.371,34.821)
extent=box(*B)
display=box(114.289,34.759,114.405,34.844)
osm=json.loads(Path('.work/osm.json').read_text('utf8'))
out={'bounds':B,'backdrop':[],'poi':[],'edge':[],'nodes':[]}
links=defaultdict(set)
coords={}
edges={}
seen=set()
def draw(i,name,cls,g):
    if g.is_empty or not g.intersects(display):return
    if not display.covers(g):g=g.intersection(display)
    if g.is_empty or g.geom_type not in ('MultiPolygon','Polygon','LineString','MultiLineString'):return
    out['backdrop'].append([i,name,cls,mapping(g.simplify(0.000004,preserve_topology=True))])
def poi(i,t,p):
    name=t.get('name:zh',t.get('name',''))
    if not name or not extent.covers(p) or name in seen or len(name)>20:return
    if t.get('amenity') in ('school','college','university','kindergarten'):kind='学校'
    elif t.get('amenity') in ('hospital','clinic'):kind='医疗'
    elif t.get('leisure') in ('park','sports_centre') or t.get('tourism') in ('attraction','theme_park','museum') or t.get('amenity')=='place_of_worship':kind='地标'
    elif t.get('natural')=='water':kind='湖泊'
    elif t.get('place') in ('suburb','neighbourhood','quarter'):kind='街区'
    else:return
    seen.add(name)
    out['poi'].append([i,name,kind,round(p.x,7),round(p.y,7)])
walk=set('primary secondary tertiary unclassified residential living_street road service footway path pedestrian steps track cycleway primary_link secondary_link tertiary_link'.split())
for k,n,t,g in sorted(osm,key=lambda x:x[0]):
    name=t.get('name:zh',t.get('name',''))
    i=k+str(n)
    if k=='n':poi(i,t,Point(g))
    if k=='a':
        geom=MultiPolygon([(c[0],c[1:]) for c in g])
        if not geom.is_valid:geom=geom.buffer(0)
        if geom.is_empty or not geom.intersects(display):continue
        poi(i,t,geom.representative_point())
        if t.get('natural')=='water' or t.get('waterway')=='riverbank':cls='water'
        elif 'building' in t:cls='building'
        elif t.get('leisure') in ('park','garden','pitch','golf_course','nature_reserve','sports_centre') or t.get('natural') in ('wood','grassland','scrub') or t.get('landuse') in ('grass','forest','recreation_ground','meadow','village_green') or t.get('tourism')=='theme_park':cls='green'
        elif t.get('amenity') in ('school','university','college','hospital'):cls='campus'
        elif t.get('landuse') in ('residential','retail','commercial','industrial'):cls='block'
        else:continue
        draw(i,name,cls,geom)
    if k!='w' or len(g)<2:continue
    geom=LineString([a[1:] for a in g])
    if not geom.intersects(display):continue
    h=t.get('highway')
    if h in walk or h in ('trunk','motorway','motorway_link'):
        cls='main' if h in ('primary','trunk','motorway') else 'major' if h in ('secondary','tertiary') else 'minor' if h in ('residential','unclassified','pedestrian','living_street') else 'path'
        draw(i,name,cls,geom)
        if h not in walk or t.get('access') in ('no','private') or t.get('foot') in ('no','private') or t.get('area')=='yes':continue
        for a,b in zip(g,g[1:]):
            s,u=a[0],b[0]
            if s==u or a[1:]==b[1:] or not extent.covers(Point(a[1:])) or not extent.covers(Point(b[1:])):continue
            links[s].add(u)
            links[u].add(s)
            coords[s]=a[1:]
            coords[u]=b[1:]
            edges[tuple(sorted((s,u)))]=[n,s,u,name,h]
    elif t.get('historic')=='citywalls' or t.get('barrier')=='city_wall':draw(i,name,'wall',geom)
    elif t.get('waterway') in ('river','canal','stream'):draw(i,name,'river',geom)
    elif t.get('railway')=='rail':draw(i,name,'rail',geom)
unvisited=set(coords)
cc=[]
while unvisited:
    first=unvisited.pop()
    part={first}
    stack=[first]
    while stack:
        for n in links[stack.pop()]:
            if n in unvisited:
                unvisited.remove(n)
                part.add(n)
                stack.append(n)
    cc.append(part)
core=max(cc,key=len)
out['nodes']=[[s,*coords[s]] for s in sorted(core)]
out['edge']=[e for e in edges.values() if e[1] in core]
out['qc']={'componentCount':len(cc),'vertices':len(coords),'segments':len(edges),'retained':len(core)}
print(out['qc'],len(out['edge']),len(out['poi']),Counter(a[2] for a in out['backdrop']))
Path('data/kaifeng.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
