"""在同一会话、同一快照中比较建立真实 GiST 索引前后结果与执行时间。"""
import hashlib
import json
import statistics
from db import DB,ROOT,load,setup


def benchmark(c):
    init, rest=load("05_benchmark.sql").split("-- @query")
    query, index=rest.split("-- @index")
    c.run(init)
    def run():
        ids=sorted(int(a[0]) for a in c.run(query))
        digest=hashlib.sha256(json.dumps(ids).encode()).hexdigest()
        explain="EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+query
        c.run(explain)
        plans=[c.json(explain)[0] for i in range(11)]
        times=[p["Execution Time"] for p in plans]
        mid=statistics.median(times)
        plan=plans[times.index(mid)]["Plan"]
        return dict(matches=len(ids),hash=digest,ms=mid,times=times,method=plan['Node Type'],plan=plan)
    a=run()
    c.run(index)
    b=run()
    return dict(sql=query.strip(),rows=int(c.scalar("SELECT count(*) FROM bench_vertex")),
                before=a,after=b,same=a['hash']==b['hash'],speed=round(a["ms"]/max(b["ms"],.0001),1))

if __name__=="__main__":
    setup()
    with DB() as c:
        c.run("BEGIN")
        data=benchmark(c)
        c.run("ROLLBACK")
        (ROOT/"docs/benchmark.json").write_text(json.dumps(data,indent=2,ensure_ascii=False),"utf8")
        print(data['before']['method'],data['before']['ms'],data['after']['method'],data['after']['ms'],data['same'])
