import polars as pl, duckdb, random
from decimal import Decimal, getcontext, ROUND_HALF_UP, ROUND_HALF_EVEN
random.seed(2); getcontext().prec=80
vals=[Decimal(random.randint(-10**5,10**5))/Decimal(10**random.randint(0,6)) for _ in range(300)]
vals=[v.quantize(Decimal('0.001')) for v in vals]
con=duckdb.connect(); con.execute("create table t(a decimal(12,3), b decimal(12,3))")
pairs=[(a,b) for a,b in zip(vals,vals[::-1]) if b!=0]
con.executemany("insert into t values(?,?)",pairs)
df=pl.DataFrame({'a':[a for a,_ in pairs],'b':[b for _,b in pairs]},schema={'a':pl.Decimal(12,3),'b':pl.Decimal(12,3)})
def cmp(n,ref,got,tol=Decimal(0)):
    bad=[(p,r,g) for p,r,g in zip(pairs,ref,got) if g is None or abs(Decimal(g)-r)>tol]
    if bad: print("DIFF",n,len(bad),bad[:2])
cmp('duck add',[a+b for a,b in pairs],[r[0] for r in con.execute("select a+b from t").fetchall()])
cmp('duck mul',[a*b for a,b in pairs],[r[0] for r in con.execute("select a*b from t").fetchall()])
cmp('duck sum',[sum(a for a,_ in pairs)],[con.execute("select sum(a) from t").fetchone()[0]])
cmp('duck avg_tol',[sum(a for a,_ in pairs)/len(pairs)],[con.execute("select avg(a) from t").fetchone()[0]],Decimal('0.0001'))
cmp('duck round2',[a.quantize(Decimal('0.01'),ROUND_HALF_UP) for a,_ in pairs],[r[0] for r in con.execute("select round(a,2) from t").fetchall()])
cmp('duck div_tol',[a/b for a,b in pairs],[r[0] for r in con.execute("select a/b from t").fetchall()],Decimal('0.0001'))
cmp('pl add',[a+b for a,b in pairs],df.select(pl.col('a')+pl.col('b'))['a'].to_list())
cmp('pl mul',[a*b for a,b in pairs],df.select(pl.col('a')*pl.col('b'))['a'].to_list(),Decimal('0.0005'))
cmp('pl sum',[sum(a for a,_ in pairs)],[df['a'].sum()])
cmp('pl round2',[a.quantize(Decimal('0.01'),ROUND_HALF_UP) for a,_ in pairs],df.select(pl.col('a').round(2))['a'].to_list())
cmp('pl div_tol',[a/b for a,b in pairs],df.select(pl.col('a')/pl.col('b'))['a'].to_list(),Decimal('0.001'))
cmp('pl cast_int',[int(a) for a,_ in pairs],df.select(pl.col('a').cast(pl.Int64))['a'].to_list())
cmp('duck cast_int',[a.quantize(Decimal(1),ROUND_HALF_UP) for a,_ in pairs],[r[0] for r in con.execute("select cast(a as bigint) from t").fetchall()])
cmp('pl floor',[a.to_integral_value(rounding='ROUND_FLOOR') for a,_ in pairs],df.select(pl.col('a').floor())['a'].to_list())
cmp('pl cmp', [1 if a<b else 0 for a,b in pairs],[int(x) for x in df.select(pl.col('a')<pl.col('b'))['a'].to_list()])
print('done',len(pairs))
