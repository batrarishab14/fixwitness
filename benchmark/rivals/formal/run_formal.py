"""Run provensql + sql-equivalence-guard on fixwitness cases. python run_formal.py OUT.csv"""
import csv, json, os, sys, time, signal, tempfile, importlib.util, warnings
warnings.filterwarnings("ignore")
FW = "/home/user/fixwitness/benchmark"
def load(s):
    sp = importlib.util.spec_from_file_location("c_"+s, f"{FW}/{s}/cases_sql.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.CASES
cases = []
for s in ["market23","documented_extra","fresh_set"]:
    for c in load(s):
        cases.append(dict(set=s,id=c["id"],label=c["expected"],old=c["old"],new=c["new"],schema=c["schema"],od=c.get("old_dialect"),nd=c.get("new_dialect")))
for c in json.load(open(f"{FW}/upstream_fixes/cases_rendered.json")):
    if c["status"]=="ok": cases.append(dict(set="upstream_fixes",id=c["id"],label=c["label"],old=c["old"],new=c["new"],schema=c["tables"],od=None,nd=None))
import sqlglot
def todq(sql,d):
    return sql if d in (None,"duckdb") else sqlglot.transpile(sql,read=d,write="duckdb")[0]
from provensql.compare import compare
from provensql import catalog as cat
import yaml
BQ={"integer":"INT64","number":"FLOAT64","text":"STRING","date":"DATE"}
GT={"integer":"int","number":"double","text":"varchar","date":"date"}
from sql_equivalence_guard.schema import TableSpec, ColumnSpec
from sql_equivalence_guard.oracle import run_trials
class TO(Exception): pass
def h(*a): raise TO()
signal.signal(signal.SIGALRM,h)
def timed(f,limit=120):
    signal.alarm(limit); t=time.time()
    try: r=f()
    except TO: r=("timeout","")
    except Exception as e: r=("error",f"{type(e).__name__}: {str(e)[:100]}")
    finally: signal.alarm(0)
    return r+(round(time.time()-t,2),)
def prov(c,usecat):
    def f():
        catalog=None
        if usecat:
            p=tempfile.mktemp(suffix=".yml"); yaml.safe_dump({"tables":{t:{"columns":{k:BQ[v] for k,v in cols.items()}} for t,cols in c["schema"].items()}},open(p,"w")); catalog=cat.load(p)
        v=compare(todq(c["old"],c["od"]),todq(c["new"],c["nd"]),catalog=catalog)
        t=v.type.value
        return ({"EQUIVALENT":"equivalent","DIFFERENT":"different","SCHEMA_CHANGE":"different","UNKNOWN":"unknown"}[t], f"{t}: {v.reason}"[:110])
    return timed(f)
def guard(c,bias):
    def f():
        specs={t:TableSpec(t,tuple(ColumnSpec(k,GT[v],nullable=True) for k,v in cols.items())) for t,cols in c["schema"].items()}
        r=run_trials(todq(c["old"],c["od"]),todq(c["new"],c["nd"]),specs,200,60,1337,edge_case_bias=bias)
        return ("equivalent" if r.equivalent else "different", f"{r.n_differing}/{r.n_trials} trials differ")
    return timed(f)
rows=[]
for c in cases:
    r=dict(set=c["set"],id=c["id"],label=c["label"])
    for name,fn in [("provensql_nocat",lambda:prov(c,False)),("provensql_cat",lambda:prov(c,True)),("guard_bias0",lambda:guard(c,0.0)),("guard_bias0.3",lambda:guard(c,0.3))]:
        v,d,t=fn(); r[name]=v; r[name+"_s"]=t; r[name+"_detail"]=d
    rows.append(r); print(c["set"],c["id"],{k:r[k] for k in r if not k.endswith(("_s","_detail")) and k not in("set","id")},flush=True)
with open(sys.argv[1],"w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
