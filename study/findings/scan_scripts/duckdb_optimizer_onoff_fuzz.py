import sqlglot, duckdb, random, sys, math
from sqlglot.optimizer import optimize
from sqlglot.optimizer.simplify import simplify
seed=int(sys.argv[1]); N=int(sys.argv[2]); random.seed(seed)
con=duckdb.connect()
con.execute("create table a(id int, x int, y int, s varchar, b boolean)")
con.execute("create table b(id int, x int, z double)")
import itertools
vals=[None,0,1,2,-1,5]
rows=[(i,random.choice(vals),random.choice(vals),random.choice([None,'','a','B']),random.choice([None,True,False])) for i in range(12)]
con.executemany("insert into a values(?,?,?,?,?)",rows)
con.executemany("insert into b values(?,?,?)",[(random.choice([None,1,2,3,5,7]),random.choice(vals),random.choice([None,0.0,1.5,-2.0])) for i in range(8)])
schema={"a":{"id":"int","x":"int","y":"int","s":"varchar","b":"boolean"},"b":{"id":"int","x":"int","z":"double"}}
def num(d=0):
    c=random.random()
    if d>2 or c<0.35: return random.choice(["a.x","a.y","a.id","1","0","NULL","2"])
    o=random.choice(["+","-","*"]) 
    if c<0.55: return f"({num(d+1)} {o} {num(d+1)})"
    if c<0.65: return f"COALESCE({num(d+1)}, {num(d+1)})"
    if c<0.72: return f"NULLIF({num(d+1)}, {num(d+1)})"
    if c<0.8: return f"(CASE WHEN {pred(d+1)} THEN {num(d+1)} ELSE {num(d+1)} END)"
    if c<0.85: return f"ABS({num(d+1)})"
    if c<0.9: return f"({num(d+1)} / 2)"
    return f"({num(d+1)} % 3)"
def pred(d=0):
    c=random.random()
    if d>2 or c<0.3: 
        op=random.choice(["=","<>","<",">=","<=",">"]); return f"{num(d+1)} {op} {num(d+1)}"
    if c<0.45: return f"({pred(d+1)} AND {pred(d+1)})"
    if c<0.6: return f"({pred(d+1)} OR {pred(d+1)})"
    if c<0.7: return f"NOT ({pred(d+1)})"
    if c<0.78: return f"{num(d+1)} IS NULL"
    if c<0.83: return f"{num(d+1)} IS NOT NULL"
    if c<0.88: return f"{num(d+1)} IN ({num(d+1)}, {num(d+1)})"
    if c<0.92: return f"{num(d+1)} NOT IN (1, {num(d+1)})"
    if c<0.96: return f"{num(d+1)} BETWEEN {num(d+1)} AND {num(d+1)}"
    return random.choice(["a.b","NOT a.b","a.b = TRUE","a.b IS NOT FALSE","a.s LIKE 'a%'","a.s = ''","TRUE","FALSE","NULL"])
def query():
    j=random.random()
    if j<0.4: frm="a"
    elif j<0.6: frm="a JOIN b ON a.id = b.id"
    elif j<0.75: frm="a LEFT JOIN b ON a.id = b.id"
    elif j<0.85: frm="a LEFT JOIN b ON a.id = b.id AND "+pred(2).replace("b.","bb.")
    else: frm="a CROSS JOIN b"
    jn= "b" in frm
    def nm(e): return e if jn else e
    sel=", ".join(f"{num()} AS c{i}" for i in range(2))
    q=f"SELECT {sel} FROM {frm}"
    if random.random()<0.7: q+=f" WHERE {pred()}"
    r=random.random()
    if r<0.2: q=f"SELECT c0, c1 FROM ({q}) t WHERE {random.choice(['c0 > 0','c1 IS NULL','c0 = c1','NOT (c0 < 1)','c0 IN (1,2)'])}"
    elif r<0.3: q=f"SELECT a.x AS c0, COUNT(*) AS c1 FROM a WHERE {pred()} GROUP BY a.x HAVING {random.choice(['COUNT(*) > 1','a.x IS NOT NULL','a.x > 0','SUM(a.y) > 0'])}"
    elif r<0.4: q=f"SELECT a.x AS c0, a.y AS c1 FROM a WHERE a.id IN (SELECT id FROM b WHERE {pred().replace('a.','b.')}) " 
    elif r<0.5: q=f"SELECT a.x AS c0, a.y AS c1 FROM a WHERE NOT EXISTS (SELECT 1 FROM b WHERE b.id = a.id AND b.x > {random.choice(['0','a.x','a.y'])})"
    elif r<0.58: q=f"SELECT a.x AS c0, a.y AS c1 FROM a WHERE a.x NOT IN (SELECT x FROM b)"
    elif r<0.66: q=f"WITH w AS (SELECT * FROM a WHERE {pred()}) SELECT w.x AS c0, w.y AS c1 FROM w WHERE {pred().replace('a.','w.')}"
    elif r<0.72: q=f"SELECT DISTINCT a.x AS c0, a.y AS c1 FROM a WHERE {pred()}"
    elif r<0.8: q=f"SELECT a.x AS c0, a.y AS c1 FROM a WHERE a.x > (SELECT MIN(x) FROM b)"
    return q
def run0(sql):
    try: rs=con.execute(sql).fetchall()
    except Exception as e: return ('ERR',str(e)[:60])
    return sorted(([("N" if v is None else (round(v,6) if isinstance(v,float) else v)) for v in r] for r in rs), key=repr)

def runo(sql,opt):
    c=duckdb.connect()
    c.execute("create table a as select * from (select * from rows_a)") if False else None
    return None
con2=duckdb.connect()
for tn in ['a','b']:
    pass
import copy
con2.execute("create table a(id int, x int, y int, s varchar, b boolean)")
con2.execute("create table b(id int, x int, z double)")
con2.executemany("insert into a values(?,?,?,?,?)",con.execute("select * from a").fetchall())
con2.executemany("insert into b values(?,?,?)",con.execute("select * from b").fetchall())
def norm(rs): return sorted(([("N" if v is None else (round(v,6) if isinstance(v,float) else v)) for v in r] for r in rs), key=repr)
bad=0;n=0
for k in range(N):
    q=query()
    if "bb." in q: continue
    con2.execute("pragma enable_optimizer")
    try: r0=norm(con2.execute(q).fetchall())
    except Exception as e: continue
    con2.execute("pragma disable_optimizer")
    try: r1=norm(con2.execute(q).fetchall())
    except Exception as e: r1=('ERR',str(e)[:50])
    n+=1
    if r0!=r1: bad+=1; print("### DUCK OPT DIFF",q,"\n opt=",str(r0)[:200],"\n noopt=",str(r1)[:200])
print(n,bad)
