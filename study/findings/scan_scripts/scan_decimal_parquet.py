import random, datetime as dt, decimal, io, sys
import pandas as pd, polars as pl, duckdb, pyarrow as pa, pyarrow.parquet as pq
random.seed(1)
out=[]
def rec(k,*a): out.append((k,)+a)
# 1. parquet roundtrip of edge values across engines
vals_ts=[dt.datetime(1,1,1),dt.datetime(1677,9,21),dt.datetime(1969,12,31,23,59,59,999999),dt.datetime(2262,4,12),dt.datetime(9999,12,31,23,59,59,999999)]
for v in vals_ts:
    for unit in ['ms','us']:
        try:
            t=pa.table({'a':pa.array([v],pa.timestamp(unit))})
            b=io.BytesIO();pq.write_table(t,b);b.seek(0)
            pl_v=pl.read_parquet(b).item(); b.seek(0)
            dk=duckdb.sql("select a from read_parquet(?)",params=[b]) if False else None
            b.seek(0); pd_v=pd.read_parquet(b)['a'].iloc[0]
            if pl_v!=v: rec('pl-parquet-ts',v,unit,pl_v)
            if pd_v!=pd.Timestamp(v) if True else 0: rec('pd-parquet-ts',v,unit,pd_v)
        except Exception as e: rec('err-ts',v,unit,repr(e)[:80])
# 2. decimals: duckdb vs polars vs python for arithmetic/rounding
D=decimal.Decimal
ctx=decimal.Context(prec=60)
for i in range(3000):
    p=random.randint(1,18);s=random.randint(0,p)
    def r():
        n=random.randint(-10**p+1,10**p-1);return D(n).scaleb(-s)
    a,b=r(),r()
    # sum, round
    for fn in ['a+b','a*b','round(a,1)','round(a,0)','a-b']:
        try:
            res=duckdb.sql(f"select {fn} from (select cast('{a}' as decimal({p},{s})) a, cast('{b}' as decimal({p},{s})) b)").limit(1).fetchall()[0][0]
        except Exception as e: continue
        exp={'a+b':a+b,'a*b':a*b,'a-b':a-b}.get(fn)
        if fn=='round(a,1)': exp=a.quantize(D('0.1'),rounding=decimal.ROUND_HALF_UP) if s>=1 else a
        if fn=='round(a,0)': exp=a.quantize(D('1'),rounding=decimal.ROUND_HALF_UP)
        if exp is not None and res!=exp and not (fn in('a*b',) and False): rec('duckdb-dec',fn,p,s,a,b,res,exp)
    # polars
    try:
        s1=pl.Series([a],dtype=pl.Decimal(p,s));s2=pl.Series([b],dtype=pl.Decimal(p,s))
        for nm,res,exp in [('add',(s1+s2)[0],a+b),('sub',(s1-s2)[0],a-b),('mul',(s1*s2)[0],a*b)]:
            if res!=exp: rec('polars-dec',nm,p,s,a,b,res,exp)
    except Exception as e: rec('polars-dec-err',p,s,a,b,repr(e)[:60])
from collections import Counter
print(Counter(o[0] for o in out))
seen=set()
for o in out:
    if o[0] not in seen or Counter(x[0] for x in out)[o[0]]<4: print(o)
    seen.add(o[0])
