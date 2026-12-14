"""提取研究窗口周边的 OSM 要素。运行方式见 README。"""
from pathlib import Path
import json
import sys
import osmium

west, south, east, north = 114.275, 34.750, 114.415, 34.870
def inside(l):
    return l.valid() and west < l.lon < east and south < l.lat < north
factory = osmium.geom.GeoJSONFactory()
features = []
class Extract(osmium.SimpleHandler):
    def node(self, n):
        if inside(n.location) and 'name' in n.tags:
            features.append(['n',n.id,dict(n.tags),[n.location.lon,n.location.lat]])

    def way(self, w):
        tags = dict(w.tags)
        if not set(tags).intersection(('highway','railway','waterway','barrier','historic','natural','man_made')):
            return
        if not any(inside(n.location) for n in w.nodes):
            return
        if all(n.location.valid() for n in w.nodes):
            features.append(['w',w.id,tags,[[n.ref,n.lon,n.lat] for n in w.nodes]])

    def area(self, a):
        if not set(a.tags.keys() if hasattr(a.tags,'keys') else dict(a.tags)).intersection(('building','natural','landuse','leisure','amenity','tourism','water','waterway','historic','boundary','place')):
            return
        if not any(inside(n.location) for ring in a.outer_rings() for n in ring):
            return
        try:
            features.append(['a',a.id,dict(a.tags),json.loads(factory.create_multipolygon(a))['coordinates']])
        except (RuntimeError, osmium.InvalidLocationError):
            pass

if __name__=='__main__':
    Extract().apply_file(sys.argv[1],locations=True,idx="flex_mem")
    Path('.work/osm.json').write_text(json.dumps(features,ensure_ascii=False),encoding='utf8')
    print(len(features),'features')
