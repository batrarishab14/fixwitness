# Independent blind reviewer harness: sqlglot transpile (dialect -> duckdb), run old and new on hand-written
# inputs covering NULLs, empty strings, tabs, long strings, negatives, boundaries, and date edges.
# Does NOT read any answer key. Usage: python3 -I review.py <dialect> <blind_csv> <out_csv>
import csv, sys, math
import duckdb, sqlglot

dialect, blind_csv, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]

D = lambda s: s  # dates passed as strings, cast by duckdb
ROWS = [
 # id, grp, name, first_name, last_name, d1, d2, amount, divisor, tags, code
 (1,"north","Alice","Ann","Lee","2026-03-02","2026-03-03",2.5,2,"a,b,c","AB12"),
 (2,"north","alice","Bob",None,"2026-03-02","2026-03-06",3.5,0,"x,y","xAB12y"),
 (3,"south","","","","2026-02-28","2026-03-01",2.4999,3,"",""),
 (4,"south",None,None,None,None,None,None,None,None,None),
 (5,"",'\tTab\t'," ",None,"2024-02-29","2024-03-01",-3.0,-1,",x","-7"),
 (6,None,"a"*200,"Ann","Lee","2026-01-05","2026-01-04",0.0,2,"x,,y","000042"),
 (7,"Nör","AB","Zed","Q","2026-12-31","2027-01-01",2.5000001,2,None,"ABAB"),
 (8,"north","a%_b","Ann","Lee","2026-03-02","2026-03-02",1e9,2,"a,b,c","AB12"),
 (9,"south","Alice","Ann",None,"2026-01-01","2026-12-31",-0.0,5,"  ","AB"),
 (10,"north","BOB","X","Y","2026-06-15","2026-05-15",0.1,0,"q","xx"),
 (11,"north","alice","Ann","Lee","2026-03-02","2026-03-03",2.5,2,"a,b,c","AB12"),  # duplicate of 1
 (12,"south"," ","", " ","2026-07-04","2026-07-04",100.0,7,"1,2,3","-0"),
 (13,"north","Ünï","Mo","Ka","2025-12-29","2026-01-12",None,2,"u","AB"),
 (14,"south","zed","Zed","Q","2026-09-30","2026-10-01",2.5,2,"z",""),
]
COLS = ["id","grp","name","first_name","last_name","d1","d2","amount","divisor","tags","code"]
TYPES = {"d1":"DATE","d2":"DATE"}

def make_con():
    con = duckdb.connect()
    ddl = ", ".join(f"{c} {TYPES.get(c,'DOUBLE' if c=='amount' else 'BIGINT' if c in('id','divisor') else 'VARCHAR')}" for c in COLS)
    con.execute(f"CREATE TABLE t ({ddl})")
    con.executemany(f"INSERT INTO t VALUES ({','.join('?'*len(COLS))})", ROWS)
    return con

import datetime as _dt
def norm(v):
    if isinstance(v, _dt.datetime) and v.time() == _dt.time(0):
        return v.date()  # DATE vs midnight TIMESTAMP is the same value
    if isinstance(v, float):
        if math.isnan(v): return "NaN"
        return round(v, 9) + 0.0
    return v

def run(sql, ordered):
    try:
        duck = sqlglot.transpile(sql, read=dialect, write="duckdb")
        if len(duck) != 1: return ("ERR", "multi-statement")
        con = make_con()
        rows = con.execute(duck[0]).fetchall()
        rows = [tuple(norm(x) for x in r) for r in rows]
        if not ordered:
            rows = sorted(rows, key=lambda r: tuple("~N" if x is None else repr(x) for x in r))
        return ("OK", rows)
    except Exception as e:  # noqa: BLE001
        return ("ERR", type(e).__name__ + ": " + str(e).splitlines()[0][:120])

with open(blind_csv) as f:
    pairs = list(csv.DictReader(f))
out = []
for p in pairs:
    ordered = p["ordered"].strip().lower() == "true"
    b = run(p["before_sql"], ordered)
    a = run(p["after_sql"], ordered)
    if b[0] == "ERR" or a[0] == "ERR":
        verdict = "error" if (b[0] == a[0] and b[1] == a[1]) else "differ"
        note = f"before={b[1] if b[0]=='ERR' else 'ok'} after={a[1] if a[0]=='ERR' else 'ok'}"
    else:
        verdict = "equivalent" if b[1] == a[1] else "differ"
        note = ""
        if verdict == "differ":
            # first differing row for evidence
            bl, al = b[1], a[1]
            diffs = [i for i in range(max(len(bl), len(al))) if (bl[i] if i < len(bl) else None) != (al[i] if i < len(al) else None)]
            note = f"rows before={len(bl)} after={len(al)}; first diff at result row {diffs[0]}: before={bl[diffs[0]] if diffs[0]<len(bl) else None} after={al[diffs[0]] if diffs[0]<len(al) else None}"
    out.append({"pair": p["pair"], "reviewer_label": verdict, "evidence": note})

with open(out_csv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["pair","reviewer_label","evidence"])
    w.writeheader(); w.writerows(out)
from collections import Counter
print(dialect, Counter(r["reviewer_label"] for r in out))
