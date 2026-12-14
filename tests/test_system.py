"""直接校验关系约束、空间结果、寻路和 API。写入仅在测试事务内完成。"""
import sys
import unittest
import hashlib
import json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db import DB,DBError,setup,ROOT
from server import request
from bench import benchmark


class System(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup()

    def setUp(self):
        self.c=DB()
        self.c.run("BEGIN")
    def tearDown(self):
        self.c.run("ROLLBACK")
        self.c.__exit__()

    def q(self,sql):
        return self.c.scalar(sql)
    def api(self,action,**kw):
        return request(self.c,action,kw)
    def test_01_seed(self):
        d=json.loads((ROOT/"data/kaifeng.json").read_text('utf8'))
        for table,key in [('vertex','nodes'),('edge','edge'),('poi','poi'),('backdrop','backdrop')]:
            self.assertEqual(int(self.q('select count(*) from '+table)),len(d[key]))
    def test_02_srid_validity(self):
        for t in ['study_area','backdrop','vertex','edge','inundation','flow_cell','pond','demand','poi']:
            self.assertEqual(self.q(f"select count(*) from {t} where not ST_IsValid(geom) or ST_IsEmpty(geom) or ST_SRID(geom)<>32650"),'0',t)
    def test_03_topology(self):
        self.assertEqual(self.q("""SELECT count(*) FROM edge e JOIN vertex a ON e.source=a.id JOIN vertex b ON e.target=b.id
          WHERE NOT ST_Equals(ST_StartPoint(e.geom),a.geom) OR NOT ST_Equals(ST_EndPoint(e.geom),b.geom) OR cost<=0"""),'0')
        self.assertEqual(self.q("SELECT count(distinct component) from pgr_connectedComponents('select id,source,target,cost from flood.edge')"),'1')
    def test_04_water_clip(self):
        self.assertEqual(self.q("""SELECT count(*) FROM inundation i JOIN backdrop b ON b.kind='water' AND ST_Intersects(i.geom,b.geom)
        WHERE ST_Area(ST_Intersection(i.geom,b.geom))>0.01"""),'0')
        self.assertEqual(self.q("SELECT count(*) FROM pond s JOIN backdrop b ON b.kind='water' AND ST_Covers(b.geom,s.center_pt)"),'0')
    def test_05_time(self):
        self.assertEqual(self.q("select count(*) from impact"),'21')
        self.assertEqual(self.q("select count(*) from flow_cell"),'21873')
        self.assertEqual(self.q("select count(*) from inundation where depth_mm<50"),'0')
        self.assertEqual(self.q("select count(*) from inundation where scenario_id=2 and minute=90"),'1554')
        self.assertEqual(self.q("select count(*) from impact where minute=0 and area=0 and people=0 and km=0"),'3')
        for s in [1,2,3]:
            self.assertEqual(self.q(f"select minute from impact where scenario_id={s} order by area desc limit 1"),'120' if s==1 else '90')
    def test_06_aggregation(self):
        a=self.api('overview')['metrics']
        count=self.q("""SELECT sum(d.people) FROM demand d WHERE EXISTS(
        SELECT 1 FROM inundation i WHERE scenario_id=2 AND minute=90 AND ST_Covers(i.geom,d.geom))""")
        self.assertEqual(a['people'],int(count))
        self.assertEqual(a['affected'],int(self.q("select count(distinct e.id) from edge e join inundation i on ST_Intersects(e.geom,i.geom) where scenario_id=2 and minute=90")))
    def test_07_distance(self):
        a=self.api('region',x=114.35005,y=34.79471,r=800)
        self.assertTrue(all(p['dist']<=800 for p in a['items']))
        self.assertTrue(any(p['name']=='鼓楼' for p in a['items']))
        self.assertGreater(a['area'],a['wet'])
    def test_08_rectangle(self):
        a=self.api('region',x=114.335,y=34.79,r=0,x2=114.36,y2=34.81)
        b=self.api('region',x=114.36,y=34.81,r=0,x2=114.335,y2=34.79)
        self.assertEqual(a['people'],b['people'])
        self.assertGreater(a['km'],0)
        self.assertRaises(ValueError,self.api,'region',x=114.35,y=34.8,r=0)
    def test_09_route(self):
        a=self.api('route',x=114.3419784,y=34.7964275)
        self.assertTrue(a['routes'])
        self.assertTrue(all(r['wet']==0 and r['meters']>=r['regular'] for r in a['routes']))
        self.assertTrue(any(r['regularWet']>0 for r in a['routes']))
        self.assertEqual(a['blocked'],1740)
    def test_10_route_edge_integrity(self):
        n=self.q("""WITH path AS (SELECT * FROM path_options((select id from vertex order by geom <-> xy(114.3419784,34.7964275) limit 1),
        ARRAY(SELECT vertex_id FROM v_availability WHERE available AND scenario_id=2 AND minute=90),2,90,1))
        SELECT count(*) FROM path a JOIN vertex v ON v.id=a.dest WHERE NOT ST_Equals(ST_EndPoint(a.geom),v.geom)
         OR abs(ST_Length(a.geom)-a.meters)>0.01 OR EXISTS(SELECT 1 FROM inundation WHERE scenario_id=2 AND minute=90 AND ST_Intersects(a.geom,geom))""")
        self.assertEqual(n,'0')
    def test_11_reject_invalid_origin(self):
        self.assertIn("error",self.api('route',x=114.349461,y=34.7858338))
        self.assertIn("湖面",self.api('route',x=114.34465,y=34.80636)['error'])
        self.assertRaises(ValueError,self.api,'route',x="nan",y=34.8)
        self.assertRaises(ValueError,self.api,'route',x=114.2,y=34.8)
    def test_12_capacity(self):
        a=self.api('route',x=114.3419784,y=34.7964275,people=600)
        self.assertTrue(all(r['free']>=600 for r in a['routes']))
        self.c.run("update shelter set enabled=false")
        self.assertIn("error",self.api('route',x=114.3419784,y=34.7964275))
    def test_13_reachable(self):
        s=next(a for a in self.api('overview')['shelters'] if a['available'])
        a=self.api("reachable",id=s['id'],budget=300)
        b=self.api("reachable",id=s['id'],budget=800)
        self.assertGreaterEqual(b['count'],a['count'])
        self.assertGreaterEqual(b['edges'],a['edges'])
    def test_14_optimistic_lock_audit(self):
        p=self.api('overview')['shelters'][0]
        args=dict(id=p['id'],revision=p['revision'],name="回滚测试'样例",capacity=800,occupied=300,enabled=True,x=p['point'][0],y=p['point'][1])
        request(self.c,'save',args,'POST')
        self.assertRaises(ValueError,request,self.c,'save',args,'POST')
        self.assertEqual(self.q("SELECT action FROM change_log ORDER BY id DESC LIMIT 1"),"UPDATE")
        self.assertRaises(ValueError,request,self.c,'delete',args,'POST')
        args['revision']+=1
        request(self.c,'delete',args,'POST')
        self.assertEqual(self.q("SELECT action FROM change_log ORDER BY id DESC LIMIT 1"),"DELETE")
    def test_15_constraints(self):
        for sql in ["UPDATE shelter SET occupied=capacity+1","UPDATE shelter SET vertex_id=-1 WHERE id=(SELECT min(id) FROM shelter)","INSERT INTO inundation SELECT * FROM inundation LIMIT 1",
                    "UPDATE vertex SET geom=ST_SetSRID(ST_Point(0,0),4326)"]:
            self.c.run("SAVEPOINT negative")
            self.assertRaises(DBError,self.c.run,sql)
            self.c.run("ROLLBACK TO negative")
    def test_16_injection_and_input(self):
        for p in [dict(t='1;DELETE'),dict(t=11),dict(s=4),dict(s=-1)]:
            self.assertRaises(ValueError,request,self.c,'overview',p)
        self.assertRaises(ValueError,request,self.c,'save',{},'GET')
        self.assertRaises(ValueError,request,self.c,'example',{'n':6})
    def test_17_index(self):
        a=benchmark(self.c)
        self.assertTrue(a['same'])
        self.assertIn('Seq Scan',a['before']['method'])
        self.assertIn('Index',json.dumps(a['after']['plan']))
    def test_18_export(self):
        out=self.api('export')
        self.assertEqual(len(out['features']),len(self.api('overview')['sites'])+len(self.api('overview')['shelters'])+len(self.api('overview')['lots']))
        self.assertEqual({p['geometry']['type'] for p in out['features']},{'Point','MultiPolygon'})
    def test_19_sql_examples(self):
        for i in range(5):
            r=self.api('example',n=i)
            self.assertIn('Execution Time',r['plan'])
    def test_20_same_start_end(self):
        p=next(s for s in self.api('overview')['shelters'] if s['available'])
        route=self.api('route',x=p['point'][0],y=p['point'][1])['routes'][0]
        self.assertEqual(route['meters'],0)

    def drive(self,**kw):
        param=dict(mode="drive",t=0,x=114.3664803,y=34.8056493,cars=1,people=3)
        param.update(kw)
        return self.api("route",**param)
    def test_21_motor_network(self):
        self.assertEqual(self.q("select count(*) from v_drive_edge"),"6301")
        self.assertEqual(self.q("select count(*) from v_drive_edge where reverse_cost=-1"),"1814")
        self.assertEqual(self.q("select count(*) from edge join vehicle_way using(way_id) where kind in ('footway','cycleway','steps','pedestrian','path')"),"0")
        self.assertEqual(self.q("select count(*) from drive_vertex"),"5741")
    def test_22_modes_nearest(self):
        car=self.drive(t=90,x=114.3408301,y=34.803244)["routes"]
        walk=self.api("route",x=114.3664803,y=34.8056493,people=3)["routes"]
        self.assertEqual((walk[0]["name"],walk[0]["meters"]),("明伦东集合点",344))
        self.assertEqual((car[0]["name"],car[0]["meters"]),("龙亭南路停车场",530))
        self.assertIn("估宽不足",self.drive(x=114.3419784,y=34.7964275)['error'])
        self.assertEqual([r["total_m"] for r in car],sorted(r["total_m"] for r in car))
        self.assertTrue(all(r["parking"]>0 and r["free"]>=3 for r in car))
    def test_23_parking_exclusions(self):
        self.c.run("update parking_lot set parked=spaces where id=114")
        self.assertNotIn(114,[r['id'] for r in self.drive()['routes']])
        self.assertEqual(self.drive()['routes'][0]['name'],'南书店街停车场')
        self.assertRaises(ValueError,self.drive,people=70,cars=70)
        self.assertRaises(ValueError,self.drive,people=2,cars=2)
        self.assertRaises(ValueError,self.drive,mode="bike")
        self.assertRaises(ValueError,self.drive,cars=-1)
        self.assertIn('error',self.drive(t=90,x=114.349461,y=34.7858338))
    def test_24_direction_and_closure(self):
        self.assertEqual(self.q("""WITH travel AS (
          SELECT q.node,q.edge FROM pgr_dijkstra(network_sql(2,90,true),
          (SELECT id FROM drive_vertex ORDER BY geom <-> xy(114.3408301,34.803244) LIMIT 1),
          (SELECT array_agg(park_node) FROM parking_choices(2,90,1,5,true,0)),true) q)
          SELECT count(*) FROM travel t JOIN v_drive_edge e ON e.id=t.edge
          LEFT JOIN wet_edge w ON w.edge_id=e.id AND w.scenario_id=2 AND w.minute=90
          WHERE (t.node=e.source AND e.cost<0) OR (t.node=e.target AND e.reverse_cost<0) OR w.edge_id IS NOT NULL OR e.width_dm<30"""),"0")
        self.assertEqual(self.q("""WITH o AS (SELECT source,target,cost FROM v_drive_edge WHERE reverse_cost<0 LIMIT 1)
          SELECT count(*) FROM o CROSS JOIN LATERAL pgr_dijkstra(network_sql(2,0,true),o.target,o.source,true) q
          WHERE q.edge<>-1 AND q.cost=o.cost"""),"0")
    def test_25_inbound(self):
        for mode in ('walk','drive'):
            a,b=[self.api('coverage',mode=mode,id=8 if mode=='walk' else 114,budget=n) for n in [300,800]]
            self.assertLess(a['km'],b['km'])
            self.assertEqual(b['km'],4.6 if mode=='walk' else 1.30)
            self.assertTrue(all(r["shape"] for r in b["streets"]))
        self.assertFalse(self.api('coverage',mode='drive',id=2,budget=1000)['streets'])
        self.assertEqual(self.q("""WITH dest AS (SELECT vertex_id AS vid FROM parking_lot WHERE id=114)
          SELECT count(*) FROM dest CROSS JOIN LATERAL pgr_drivingDistance(network_sql(2,90,true,true),dest.vid,800,true) d
          LEFT JOIN LATERAL pgr_dijkstraCost(network_sql(2,90,true),d.node,dest.vid,true) c ON true
          WHERE d.node<>dest.vid AND (c.agg_cost IS NULL OR abs(d.agg_cost-c.agg_cost)>0.0001)"""),"0")
    def test_26_vehicle_maintenance(self):
        p=next(p for p in self.api('overview')['lots'] if p['id']==114)
        p.update(spaces=53,parked=18)
        request(self.c,'saveParking',p,'POST')
        self.assertRaises(ValueError,request,self.c,'saveParking',p,'POST')
        self.assertEqual(self.api('log')[0]['entity'],'parking')
        p['parked']=54
        p['revision']+=1
        self.assertRaises(ValueError,request,self.c,'saveParking',p,'POST')
        self.assertEqual(self.drive(id=114)['routes'][0]['parking'],35)
        self.assertEqual(self.drive(id=114,x=p['point'][0],y=p['point'][1])['routes'][0]['meters'],0)
    def test_27_simulate(self):
        a=self.api('overview')
        r=a['model']['revision']
        p=dict(s=2,rain=[0]*6,drain=25,revision=r)
        for kw in [dict(rain=[5]*5),dict(rain=[100]*6),dict(drain=-1),dict(rain=[False]*6)]:
            self.assertRaises(ValueError,request,self.c,'simulate',{**p,**kw},'POST')
        self.assertEqual(request(self.c,'simulate',p,'POST')['revision'],r+1)
        b=self.api('overview')
        self.assertEqual(b['sites'],[])
        self.assertEqual(b['bands'],[])
        self.assertTrue(all(row['area']==row['km']==row['vehicles']==0 for row in b['trend']))
        self.assertEqual(self.q('select count(*) from wet_edge where scenario_id=2'),'0')
        self.assertEqual(self.api('overview',s=3)['metrics']['people'],29551)
        self.assertRaises(ValueError,request,self.c,'simulate',p,'POST')
        self.assertEqual(self.api('log')[0]['entity'],'storm')
        self.assertRaises(ValueError,request,self.c,'saveSite',{},'POST')
        p.update(rain=a['model']['pattern'],revision=r+1)
        request(self.c,'simulate',p,'POST')
        d=self.api('overview')
        self.assertGreater(d['metrics']['area'],0)
        self.assertLess(d['metrics']['area'],a['metrics']['area'])
        self.assertLess(d['metrics']['affected'],a['metrics']['affected'])
        self.assertGreater(d['model']['drained'],a['model']['drained'])

    def test_28_vehicles(self):
        self.assertEqual(self.api('overview',t=0)['metrics']['vehicles'],0)
        m=self.api('overview')['metrics']
        self.assertEqual(m['vehicles'],2837)
        self.assertEqual(m['motor_km'],25.09)
        self.assertLessEqual(m['motor_km'],m['km'])
        self.assertEqual(self.q("""SELECT count(*) FROM demand d WHERE d.vehicles>0 AND NOT EXISTS
            (SELECT 1 FROM v_drive_edge e WHERE ST_DWithin(d.geom,e.geom,50))"""),'0')

    def test_29_terrain(self):
        self.assertEqual(self.q('SELECT count(*) FROM terrain'),self.q('SELECT count(*) FROM vertex'))
        p=self.api('placement',x=114.3616435,y=34.796158)
        self.assertTrue(p['low_ground'])
        self.assertEqual(p['relief_m'],-2.1)
        self.assertFalse(self.api('coverage',mode='drive',id=104,t=0,budget=800)['streets'])
        self.assertTrue(self.api('coverage',mode='drive',id=104,t=0,budget=800,avoid=0)['streets'])
        self.assertFalse(self.api('coverage',id=4,t=0,budget=800)['streets'])
        self.assertTrue(self.api('coverage',id=4,t=0,budget=800,avoid=0)['streets'])

    def test_30_profiles(self):
        self.assertRaises(ValueError,self.drive,people=6)
        self.assertRaises(ValueError,self.drive,seats=6)
        a=self.drive(people=6,seats=7)['routes']
        b=self.drive(people=6,seats=9)['routes']
        self.assertTrue(all(r['width_dm']>=40 for r in b))
        self.assertLess(next(r['meters'] for r in a if r['id']==121),next(r['meters'] for r in b if r['id']==121))
        self.assertEqual(a[0]['free_after'],a[0]['free']-6)
        self.assertEqual(a[0]['parking_after'],a[0]['parking']-1)
        self.assertIn('error',self.drive(id=114,budget=2200))
        self.assertEqual(len(self.drive(id=114,budget=2400)['routes']),1)
        self.assertRaises(ValueError,self.api,'coverage',mode='drive',cars=2,people=2,budget=800)

    def test_31_multi_source(self):
        for mode in ('walk','drive'):
            args=dict(mode=mode,budget=800)
            all_sites=self.api('coverage',id=0,**args)
            gaps=self.api('coverage',id=0,gap=1,**args)
            self.assertAlmostEqual(all_sites['km']+gaps['gap_km'],all_sites['total_km'],delta=.011)
            lengths=[self.api('coverage',id=i,**args)['km'] for i in (range(1,15) if mode=='walk' else range(101,122))]
            self.assertLessEqual(all_sites['km'],sum(lengths)+.07)
            self.assertGreater(all_sites['km'],max(lengths))
            self.assertAlmostEqual(sum(a['meters'] for a in gaps['streets'])/1000,gaps['gap_km'],delta=.1)
            self.assertEqual(all_sites['count'],len([n for n in lengths if n>0]))
        self.assertLess(self.api('coverage',id=0,budget=800,people=550)['count'],12)

    def test_32_transfer_integrity(self):
        info=self.api('overview')
        lots={p['id']:p for p in info['lots']}
        people={p['id']:p for p in info['shelters']}
        self.assertEqual(len(lots),21)
        self.assertTrue({s['vertex_id'] for s in people.values()}.isdisjoint({p['vertex_id'] for p in lots.values()}))
        for r in self.drive(t=90,x=114.3408301,y=34.803244)['routes']:
            end=r['line']['coordinates'][-1]
            self.assertEqual(end,lots[r['id']]['point'])
            self.assertEqual(end,r['walk_line']['coordinates'][0])
            self.assertEqual(r['walk_line']['coordinates'][-1],people[r['walk_id']]['point'])
            self.assertNotEqual(end,people[r['walk_id']]['point'])
            self.assertTrue(lots[r['id']]['available'])
            self.assertFalse(lots[r['id']]['low_ground'])
            self.assertTrue(people[r['walk_id']]['available'])
            self.assertFalse(people[r['walk_id']]['low_ground'])
            self.assertAlmostEqual(r['meters']+r['walk_m'],r['total_m'],delta=1)
        self.assertIn('error',self.drive(t=90,id=107))
        self.assertIn('error',self.drive(id=8))
        self.assertIn('error',self.drive(t=90,id=104,avoid=0))  # 远端起点与停车场不连通
        local=dict(id=104,x=114.3456123,y=34.8134698)
        self.assertIn('error',self.drive(**local))
        self.assertEqual(self.drive(**local,avoid=0)['routes'][0]['meters'],132)

    def test_33_no_transfer(self):
        self.c.run("UPDATE shelter SET occupied=capacity-2")
        self.assertIn("error",self.drive(people=3))
        self.assertTrue(self.drive(people=2)['routes'])
        self.assertFalse(self.api("coverage",mode="drive",people=3,budget=800)['streets'])
        self.c.run("UPDATE shelter SET enabled=false")
        self.assertIn("error",self.drive(people=1))
        self.assertFalse(any(p['links'] for p in self.api('overview')['lots']))

    def test_34_comment_origin(self):
        a=self.drive(x=114.33656,y=34.80149,seats=7,people=2)['routes'][0]
        self.assertEqual((a['name'],a['meters'],a['walk_name'],a['walk_m']),('西司北停车场',55,'西司北集合点',206))
        self.assertEqual(self.api('coverage',id=1,budget=500,people=2)['km'],3.23)

    def test_35_comparison(self):
        a=self.api('compare',ref_s=1,ref_t=90)
        now,ref=a['metrics']['current'],a['metrics']['reference']
        self.assertEqual((now['people'],ref['people'],now['vehicles']),(14378,649,2837))
        self.assertEqual((now['facilities'],ref['facilities']),(8,1))
        self.assertEqual(sum(p['active'] for p in a['places']),8)
        self.assertTrue(all(p['series'][3]==p['active'] for p in a['places']))
        self.assertAlmostEqual(sum(p['current_m'] for p in a['streets']),now['road_m'],delta=len(a['streets'])/2+1)
        self.assertEqual(round(now['motor_m']/1000,2),25.09)
        b=self.api('compare',s=1,t=90,ref_s=2,ref_t=90)
        self.assertEqual(b['metrics']['current'],ref)
        self.assertEqual(b['zones']['removed']['area_m2'],a['zones']['added']['area_m2'])
        for side,k in [('current','added'),('reference','removed')]:
            self.assertAlmostEqual(a['metrics'][side]['area_m2'],a['zones'][k]['area_m2']+a['zones']['shared']['area_m2'],delta=1)

    def test_36_scope(self):
        for window in (dict(r=800,x=114.35005,y=34.79471),
                       dict(r=0,x=114.355,y=34.80,x2=114.34,y2=34.79)):
            a=self.api('compare',ref_s=2,ref_t=60,**window)
            d=self.api('region',**window)
            self.assertEqual(a['area_m2'],d['area'])
            m=a['metrics']['current']
            self.assertEqual((m['area_m2'],m['people']),(d['wet'],d['people']))
            self.assertEqual(m['road_m'],round(d['km']*1000))
        for bad in [dict(ref_t=59),dict(ref_s=4),dict(r=3001),dict(r=0,x=114.35,y=34.795),dict(x=114.35,y=34.795)]:
            self.assertRaises(ValueError,self.api,'compare',**dict(dict(ref_s=2,ref_t=60),**bad))

    def test_37_empty_and_identical(self):
        for t in (0,90):
            a=self.api('compare',s=3,t=t,ref_s=3,ref_t=t)
            self.assertEqual(a['metrics']['current'],a['metrics']['reference'])
            for k in ('added','removed'):
                self.assertIsNone(a['zones'][k]['shape'])
            if t==0:
                self.assertEqual(a['streets'],[])
                self.assertFalse(any(p['active'] for p in a['places']))
                self.assertIsNone(a['zones']['shared']['shape'])

    def test_38_ranking_basis(self):
        for s,t in [(2,0),(1,30),(3,90),(2,150)]:
            d=self.api('overview',s=s,t=t)
            basis=d['basis']
            self.assertEqual(basis['resolution_m'],30)
            self.assertEqual(len(d['sites']),d['model']['patches'])
            depths=[p['depth'] for p in d['sites']]
            self.assertEqual(depths,sorted(depths,reverse=True))
            self.assertTrue(all(v>=basis['threshold_mm']/10 for v in depths))
            if depths:
                p=d['sites'][0]
                q=self.api('cell',x=p['point'][0],y=p['point'][1],s=s,t=t)
                self.assertEqual(q['cell'],p['id'])
                self.assertEqual(q['series'][t//30],p['depth'])
                self.assertEqual(len(q['series']),7)

    def test_40_balance(self):
        from runoff import simulate,DEFAULTS,DRAIN
        for sid,rain in DEFAULTS.items():
            f=simulate(rain,DRAIN)['frames']
            for i,row in enumerate(f):
                self.assertAlmostEqual(sum(row[k] for k in ('stored','drained','infiltrated','lake')),sum(rain[:i]),delta=.00025)
                self.assertLess(abs(row['error_l']),.01)
                self.assertGreaterEqual(min(row['depths']),0)
                self.assertEqual(row['depths'],json.loads(self.q(f"select to_json(depths) from footprint where scenario_id={sid} and minute={30*i}")))

    def test_41_hillslope(self):
        from runoff import simulate
        g=dict(width=3,height=1,cell=30,area=[900]*3,shore=[0]*3,cover=[0]*3,drain=[1]*3,elevation=[71,70,71])
        f=simulate([30,0,0,0,0,0],0,g)['frames'][1]
        self.assertEqual(f['wet'],[[1,1]])
        self.assertGreater(f['depths'][1],f['depths'][0])
        g['elevation']=[70,71,71]
        self.assertEqual(simulate([30,0,0,0,0,0],0,g)['frames'][1]['wet'],[[0,1]])

    def test_39_terrain(self):
        a=self.api('terrain')
        self.assertEqual(a['scanned'],int(self.q('SELECT count(*) FROM vertex')))
        self.assertEqual(a['low'],sum(p['nodes'] for p in a['groups']))
        self.assertEqual((a['low'],len(a['groups'])),(928,126))
        self.assertTrue(all(p['relief_m']<=-2 for p in a['groups']))
        self.assertEqual(len(set(p['id'] for p in a['groups'])),len(a['groups']))
        self.assertEqual(self.q("""WITH samples AS (
            SELECT (g->>'id')::bigint id FROM jsonb_array_elements(screen_terrain()->'groups') g)
            SELECT count(*) FROM samples s JOIN vertex v USING(id)
            JOIN backdrop b ON b.kind='water' AND ST_Covers(b.geom,v.geom)"""),'0')
        self.assertEqual(a,self.api("terrain",s=3,t=0))
        pt=a['groups'][0]
        q=self.api('terrain',x=pt['point'][0],y=pt['point'][1])
        for key in ['elevation_m','nearby_m','relief_m']:
            self.assertEqual(q[key],pt[key])
        self.assertNotIn('depth',q)
        self.assertNotIn('inundation',self.q("SELECT prosrc FROM pg_proc WHERE oid='flood.screen_terrain()'::regprocedure"))

if __name__=="__main__":unittest.main(verbosity=2)
