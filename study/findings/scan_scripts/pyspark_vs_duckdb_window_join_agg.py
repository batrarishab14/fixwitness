import random, duckdb, math
from pyspark.sql import SparkSession
spark=SparkSession.builder.master('local[2]').config('spark.ui.enabled','false').config('spark.sql.shuffle.partitions','2').config('spark.sql.ansi.enabled','false').getOrCreate()
spark.sparkContext.setLogLevel('ERROR')
random.seed(7); con=duckdb.connect(); bad=[]; n_ok=0
def nz(r): return [tuple(None if x is None else (round(x,6) if isinstance(x,float) else x) for x in row) for row in r]
fns=['row_number()','rank()','dense_rank()','ntile(3)','lag(v)','lead(v,2)','lag(v,1,-1)','first_value(v)','last_value(v)','first_value(v,true)','sum(v)','count(v)','avg(v)','min(v)','max(v)','percent_rank()','cume_dist()','nth_value(v,2)','count(*)']
frames=['','rows between unbounded preceding and current row','rows between 1 preceding and 1 following','range between 1 preceding and 1 following','rows between current row and unbounded following','range between unbounded preceding and current row']
for it in range(250):
    n=random.randint(1,10)
    rows=[(i,random.choice([1,2,None]),random.choice([None,0.0,1.0,2.0,3.0,-1.0,2.5])) for i in range(n)]
    spark.createDataFrame(rows,'id int,g int,v double').createOrReplaceTempView('t')
    con.execute('drop table if exists t');con.execute('create table t(id int,g int,v double)');con.executemany('insert into t values(?,?,?)',rows)
    fn=random.choice(fns);fr=random.choice(frames);part=random.choice(['','partition by g'])
    order=random.choice(['order by v nulls last,id','order by v desc nulls first,id','order by id'])
    if fn in('row_number()','rank()','dense_rank()','ntile(3)','lag(v)','lead(v,2)','lag(v,1,-1)','percent_rank()','cume_dist()') and fr: fr=''
    fn2=fn.replace('first_value(v,true)','first_value(v ignore nulls)') 
    q=f"select id,{fn} over({part} {order} {fr}) from t order by id"
    qd=f"select id,{fn2} over({part} {order} {fr}) from t order by id"
    try: a=nz(spark.sql(q).collect())
    except Exception as e: continue
    try: b=nz(con.execute(qd).fetchall())
    except Exception as e: continue
    n_ok+=1
    if a!=b: bad.append((q,rows,a,b))
print('window compared',n_ok,'diffs',len(bad))
for q,r,a,b in bad[:3]: print(q,r,a,b,sep='\n')
# joins/agg
bad=[];m=0
for it in range(250):
    def mk(k): return [(i,random.choice([1.0,2.0,3.0,None,float('nan')])) for i in range(random.randint(0,6))]
    l=mk(0);r=mk(0)
    spark.createDataFrame(l,'x int,k double').createOrReplaceTempView('L');spark.createDataFrame(r,'y int,k double').createOrReplaceTempView('R')
    for tn,rr in(('L',l),('R',r)):
        con.execute(f'drop table if exists {tn}');con.execute(f'create table {tn}({"x" if tn=="L" else "y"} int,k double)');con.executemany(f'insert into {tn} values(?,?)',rr)
    how=random.choice(['inner','left','right','full','left semi','left anti'])
    dh={'left semi':'semi','left anti':'anti'}.get(how,how)
    qs=f"select L.x{'' if 'semi' in how or 'anti' in how else ',R.y'} from L {how} join R on L.k=R.k"
    qd=f"select L.x{'' if 'semi' in how or 'anti' in how else ',R.y'} from L {dh} join R on L.k=R.k"
    key=lambda t:tuple((x is None,x) for x in t)
    a=sorted(nz(spark.sql(qs).collect()),key=key);b=sorted(nz(con.execute(qd).fetchall()),key=key);m+=1
    if a!=b: bad.append((qs,l,r,a,b))
print('join compared',m,'diffs',len(bad))
for x in bad[:2]: print(x)
# aggregates over nan/null
bad=[]
for it in range(200):
    vals=[random.choice([None,1.0,2.0,float('nan'),-1.0,float('inf')]) for _ in range(random.randint(1,6))]
    rows=[(i,random.choice([1,2]),v) for i,v in enumerate(vals)]
    spark.createDataFrame(rows,'id int,g int,v double').createOrReplaceTempView('t')
    con.execute('drop table if exists t');con.execute('create table t(id int,g int,v double)');con.executemany('insert into t values(?,?,?)',rows)
    for ag in ['sum(v)','avg(v)','min(v)','max(v)','count(distinct v)','stddev_samp(v)','var_pop(v)','median(v)','any_value(v)','collect_list(v)','count_if(v>1)']:
        d={'collect_list(v)':'list(v)','count_if(v>1)':'count(*) filter (where v>1)','any_value(v)':'NULL'}.get(ag,ag)
        if d=='NULL' or 'list' in d: continue
        a=spark.sql(f'select g,{ag} from t group by g order by g').collect();b=con.execute(f'select g,{d} from t group by g order by g').fetchall()
        def f(x):
            return [(r[0],'nan' if isinstance(r[1],float) and math.isnan(r[1]) else (round(r[1],6) if isinstance(r[1],float) else r[1])) for r in x]
        if f(a)!=f(b): bad.append((ag,rows,f(a),f(b)))
from collections import Counter
print('agg diffs',Counter(x[0] for x in bad))
seen=set()
for x in bad:
    if x[0] not in seen: print(x); seen.add(x[0])
