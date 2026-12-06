import polars as pl, random, sys, math
seed=int(sys.argv[1]); N=int(sys.argv[2]); random.seed(seed)
def mk():
    n=random.randint(0,12)
    return pl.DataFrame({'k':[random.choice([None,0,1,2,3]) for _ in range(n)],'x':[random.choice([None,-1,0,1,2,5]) for _ in range(n)],
      'f':[random.choice([None,0.0,1.5,-2.5,float('nan')]) for _ in range(n)],'s':[random.choice([None,'','a','bb','Ab']) for _ in range(n)],'i':list(range(n))},
      schema={'k':pl.Int64,'x':pl.Int64,'f':pl.Float64,'s':pl.String,'i':pl.Int64})
def e(d=0):
    c=random.random()
    if d>2 or c<.3: return random.choice([pl.col('x'),pl.col('k'),pl.lit(1),pl.lit(None,dtype=pl.Int64),pl.col('i')])
    a,b=e(d+1),e(d+1)
    return random.choice([lambda:a+b,lambda:a-b,lambda:a*b,lambda:a.fill_null(b),lambda:pl.when(p(d+1)).then(a).otherwise(b),lambda:a.abs(),lambda:a.shift(random.choice([-1,1])),lambda:a.cum_sum(),lambda:a.sum().over('k'),lambda:a.max().over('k'),lambda:a.rank().over('k'),lambda:a.cum_max().over('k'),lambda:a.first(),lambda:a.last(),lambda:a.n_unique(),lambda:a.is_in([1,2]).cast(pl.Int64), lambda:a.clip(0,2), lambda:a.floordiv(2),lambda:a%3])()
def p(d=0):
    c=random.random()
    a,b=e(d+1),e(d+1)
    if d>2 or c<.4: return random.choice([lambda:a>b,lambda:a==b,lambda:a<=b,lambda:a.is_null(),lambda:a.is_not_null(),lambda:a.is_in([0,1,None]), lambda:a.is_between(0,2),lambda:a.eq_missing(b),lambda:pl.col('s').str.starts_with('a'),lambda:pl.col('f').is_nan(),lambda:pl.col('f')>0])()
    if c<.6: return p(d+1)&p(d+1)
    if c<.8: return p(d+1)|p(d+1)
    return ~p(d+1)
ops=[]
def pipeline(lf):
    for _ in range(random.randint(1,4)):
        c=random.random()
        if c<.25: lf=lf.filter(p())
        elif c<.45: lf=lf.with_columns(e().alias(random.choice(['x','k','n1'])))
        elif c<.55: lf=lf.select(['k','x','i',e().alias('n1')]) if False else lf.sort(random.choice(['k','x','i']),nulls_last=random.random()<.5,descending=random.random()<.5,maintain_order=True)
        elif c<.62: lf=lf.head(random.randint(0,6))
        elif c<.68: lf=lf.tail(random.randint(0,6))
        elif c<.72: lf=lf.slice(random.randint(0,4),random.randint(0,5))
        elif c<.80: lf=lf.unique(subset=random.choice([['k'],['k','x'],['s']]),keep=random.choice(['first','last']),maintain_order=True)
        elif c<.88: lf=lf.group_by('k',maintain_order=True).agg(pl.col('x').sum().alias('x'),pl.col('i').min().alias('i'),pl.col('x').first().alias('f')).with_columns(pl.col('f').cast(pl.Float64),pl.lit('a').alias('s'))
        elif c<.94: lf=lf.join(lf.select(['k',pl.col('x').alias('x2')]).unique(subset=['k'],maintain_order=True),on='k',how=random.choice(['left','inner']),maintain_order='left').drop('x2')
        else: lf=lf.explode(pl.col('s').str.split('')) if False else lf.drop_nulls(random.choice(['k','x']))
        if 'n1' in lf.collect_schema().names(): lf=lf.drop('n1')
    return lf
bad=0
for _ in range(N):
    df=mk(); st=random.getstate()
    try: lf=pipeline(df.lazy())
    except Exception as ex: continue
    try:
        a=lf.collect(optimizations=pl.QueryOptFlags.none()) 
    except Exception as ex: a=('ERR',type(ex).__name__)
    try: b=lf.collect()
    except Exception as ex: b=('ERR',type(ex).__name__)
    try: c=lf.collect(engine='streaming')
    except Exception as ex: c=('ERR',type(ex).__name__)
    def key(x): return x if isinstance(x,tuple) else (x.columns,[[ (None if v is None else ('nan' if isinstance(v,float) and math.isnan(v) else v)) for v in r] for r in x.rows()])
    ka,kb,kc=key(a),key(b),key(c)
    for nm,k in [('opt',kb),('stream',kc)]:
        if k!=ka:
            bad+=1; print(f"### DIFF noopt vs {nm}\n{df}\nplan:\n{lf.explain(optimized=False)}\nnoopt={str(ka)[:300]}\n{nm}={str(k)[:300]}")
            break
    if bad>=3: break
print("done",bad)
