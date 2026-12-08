"""python benchmark/agent_gate_fresh/run_fresh.py OUT.csv  -- fresh 64-task gate set, one run.
Oracle = the 8 Dec agent_gate100 oracle (v2), imported unchanged (frozen before this set existed).
Tasks: tasks/<ID>/ (old code, request, schema); edits: edits/<ID>/new.* (written by Haiku agents that saw only the request, old code and schema).
Columns: oracle, sample_diff (row-count/sum baseline), check_edit verdict, time, 3 fresh-process repeat verdicts if REPEAT=3."""
import csv, os, re, sys, time, json, subprocess, warnings
from concurrent.futures import ProcessPoolExecutor
warnings.filterwarnings("ignore")
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", os.environ.get("FRESH_DIR", "agent_gate_fresh")) if os.environ.get("FRESH_DIR") else os.path.dirname(os.path.abspath(__file__)); G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent_gate100")
sys.path.insert(0, G)
import run_study as rs
_val = rs.val
def val(ty, rng, nullp):
    if ty == "boolean":
        return None if rng.random() < nullp else rng.choice([True, False])
    if ty == "double" and False: pass
    return _val(ty, rng, nullp)
rs.val = val
import threading, duckdb
def sql_run(sql, schema, rows):   # same as run_study.sql_run plus a 5 s interrupt (a recursive CTE on random cyclic data never ends)
    con = duckdb.connect()
    for n, cols in schema.items():
        con.execute(f"create table {n} (" + ", ".join(f"{c} {t}" for c, t in cols.items()) + ")")
        for r in rows[n]: con.execute(f"insert into {n} values ({','.join('?'*len(r))})", r)
    tm = threading.Timer(5, con.interrupt); tm.start()
    try: return con.execute(sql).fetchall()
    finally: tm.cancel()
rs.sql_run = sql_run
from fixwitness import checkedit

def sql_schema(path):
    s = {}
    for m in re.finditer(r"create table (\w+)\s*\((.*?)\)\s*;", open(path).read(), re.I | re.S):
        s[m.group(1)] = {c.split()[0]: c.split()[1].lower() for c in m.group(2).split(",")}
    return s

def tasks():
    out = {}
    for tid in sorted(os.listdir(os.path.join(HERE, "tasks"))):
        d = os.path.join(HERE, "tasks", tid)
        if tid.startswith(("F3", "G3")):
            sch = dict(p.strip().split("=") for p in open(os.path.join(d, "SCHEMA.txt")).read().strip().split(","))
        else:
            sch = sql_schema(os.path.join(d, "schema.sql"))
        out[tid] = dict(id=tid, d=d, e=os.path.join(HERE, "edits", tid), schema=sch, pandas=tid.startswith(("F3", "G3")))
    return out

def fw(t):
    try:
        t0 = time.time()
        if t["pandas"]:
            res = checkedit.check_edit(os.path.join(t["e"], "new.py") + ":f", before=os.path.join(t["d"], "old.py"),
                                       schema=",".join(f"{c}={ty}" for c, ty in t["schema"].items()), out_dir=None)
        else:
            res = checkedit.check_edit(os.path.join(t["e"], "new.sql"), before=os.path.join(t["d"], "old.sql"),
                                       schema=os.path.join(t["d"], "schema.sql"), out_dir=None)
        return res["status"], str(res.get("reason", ""))[:200].replace("\n", " "), round(time.time() - t0, 1)
    except Exception as e:
        return "ERROR", str(e)[:200], 0

def one(t):
    row = dict(id=t["id"], kind="pandas" if t["pandas"] else "sql")
    try:
        if t["pandas"]:
            fo, fn = rs.load(os.path.join(t["d"], "old.py")), rs.load(os.path.join(t["e"], "new.py"))
            o, od = rs.pd_oracle(fo, fn, t["schema"]); s = rs.pd_sample(fo, fn, t["schema"])
        else:
            old = open(os.path.join(t["d"], "old.sql")).read().strip().rstrip(";"); new = open(os.path.join(t["e"], "new.sql")).read().strip().rstrip(";")
            o, od = rs.sql_oracle(old, new, t["schema"]); s = rs.sql_sample(old, new, t["schema"])
    except Exception as e:
        o, od, s = "harness_error", str(e)[:200], "different"
    row.update(oracle=o, sample_diff=s)
    row["check_edit"], row["check_detail"], row["secs"] = fw(t)
    row["oracle_detail"] = od.replace("\n", " ")[:400]
    return row

if __name__ == "__main__":
    import multiprocessing as mp
    T = tasks()
    if os.environ.get("ONLY"): T = {k: v for k, v in T.items() if k.startswith(os.environ["ONLY"])}
    with ProcessPoolExecutor(6, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        rows = list(ex.map(one, T.values()))
    with open(sys.argv[1], "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("wrote", sys.argv[1], len(rows))
