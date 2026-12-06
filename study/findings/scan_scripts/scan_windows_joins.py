import random, sqlite3, duckdb, pandas as pd, polars as pl, math
from collections import Counter
random.seed(3); out=[]
def rec(*a): out.append(a)
# A. window functions duckdb vs sqlite (sqlite 3.25+)
fns=['row_number()','rank()','dense_rank()','ntile(3)','lag(v)','lead(v,2)','lag(v,1,-1)','first_value(v)','last_value(v)','sum(v)','count(v)','avg(v)','min(v)','max(v)','percent_rank()','cume_dist()','nth_value(v,2)','count(*)']
frames=['','rows between unbounded preceding and current row','rows between 1 preceding and 1 following','range between 1 preceding and 1 following','rows between current row and unbounded following','groups between 1 preceding and current row']
for it in range(6000):
    n=random.randint(1,12)
    rows=[(i,random.choice([1,2,None]),random.choice([None,0,1,2,3,-1,2.5]),) for i in range(n)]
    c=duckdb.connect();c.execute("create table t(id int,g int,v double)");c.executemany("insert into t values(?,?,?)",rows)
    s=sqlite3.connect(':memory:');s.execute("create table t(id int,g int,v real)");s.executemany("insert into t values(?,?,?)",rows)
    fn=random.choice(fns);fr=random.choice(frames)
    part=random.choice(['','partition by g']);
    order=random.choice(['order by v nulls last,id','order by v desc nulls first,id','order by id','order by v nulls first,id','order by v desc nulls last,id'])
    if 'rows' in fr or 'range' in fr or 'groups' in fr:
        if not order: continue
    q=f"select id,{fn} over({part} {order} {fr}) from t order by id"
    try: a=c.execute(q).fetchall()
    except Exception as e: continue
    try: b=s.execute(q).fetchall()
    except Exception as e: continue
    def norm(r): return [(x[0],None if x[1] is None else round(float(x[1]),9)) for x in r]
    if norm(a)!=norm(b): rec('win',q,rows,a,b)
# B. pandas vs polars merges with nulls/dups/dtypes
for it in range(2000):
    def mk(n):
        return {'k':[random.choice([1,2,3,None,float('nan')]) for _ in range(n)],'x':list(range(n))}
    l=mk(random.randint(0,6));r=mk(random.randint(0,6))
    how=random.choice(['inner','left','right','outer'])
    pl_l=pl.DataFrame(l,schema={'k':pl.Float64,'x':pl.Int64});pl_r=pl.DataFrame(r,schema={'k':pl.Float64,'x':pl.Int64})
    try:
        pj=pl_l.join(pl_r,on='k',how='full' if how=='outer' else how,coalesce=True,nulls_equal=False,suffix='_r')
    except Exception as e: rec('pl-err',repr(e)[:50]);continue
    # pandas: NaN matches NaN in merge; polars NaN==NaN true too, null never
    dl=pl_l.to_pandas();dr=pl_r.to_pandas()
    # count per null/nan: polars nulls->None; pandas None->NaN, so compare nan-vs-null semantic: row counts
    # duckdb as oracle (null never equal, NaN equal NaN)
    c=duckdb.connect();c.register('L',pl_l);c.register('R',pl_r)
    jt={'inner':'inner','left':'left','right':'right','outer':'full'}[how]
    n_d=c.execute(f"select count(*) from L {jt} join R on L.k=R.k").fetchone()[0]
    if n_d!=pj.height: rec('pl-vs-duck-join',how,l,r,pj.height,n_d)
print(Counter(o[0] for o in out))
c=Counter()
for o in out:
    c[o[0]]+=1
    if c[o[0]]<=2: print(o)
