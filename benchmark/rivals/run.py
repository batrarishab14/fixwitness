"""Rivals vs fixwitness on the documented SQL cases. python benchmark/rivals/run.py [out.csv]
Rivals (all real packages, see README.md): sqlglot.diff (static), sqlglot canonical-form equality, and
sample-data diffing (audit_helper-style multiset diff, datacompy, reladiff, sqlmesh TableDiff) on generated sample data.
Does not touch benchmark/realrepo/holdout.csv."""
import csv, os, random, sys, datetime as dt, tempfile, itertools, warnings
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); B = os.path.dirname(HERE)
import duckdb, sqlglot, pandas as pd
from sqlglot import diff, exp
from sqlglot.diff import Keep
from sqlglot.optimizer import optimize
import importlib.util
def load(s):
    sp = importlib.util.spec_from_file_location("c_" + s, os.path.join(B, s, "cases_sql.py")); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.CASES
SETS = {s: load(s) for s in ["market23", "documented_extra", "fresh_set"]}

# ---------------- static rivals
def to_duck(sql, d):
    return sqlglot.transpile(sql, read=d, write="duckdb")[0]
def static_diff(c):
    a = sqlglot.parse_one(c["old"], read=c["old_dialect"]); b = sqlglot.parse_one(c["new"], read=c["new_dialect"])
    edits = [e for e in diff(a, b) if not isinstance(e, Keep)]
    return "different" if edits else "equivalent"
def canon(sql, d, schema):
    t = sqlglot.parse_one(sql, read=d)
    t = optimize(t, schema={k: {c: ("DOUBLE" if ty == "number" else "VARCHAR" if ty == "text" else ty.upper()) for c, ty in v.items()} for k, v in schema.items()}, dialect=d)
    return t.sql(dialect="duckdb")
def canon_eq(c):
    try:
        return "equivalent" if canon(c["old"], c["old_dialect"], c["schema"]) == canon(c["new"], c["new_dialect"], c["schema"]) else "different"
    except Exception as e:
        return "error"

# ---------------- sample data
VOC = ["alpha", "beta", "gamma", "delta", "red", "green", "blue", "north", "south", "east", "west", "x"]
EDGE_TXT = ["", " ", "ALPHA", "Beta"]
def gen_value(ty, rnd, edge):
    nullp = 0.15 if edge else 0.05
    if rnd.random() < nullp: return None
    if ty == "integer":
        return rnd.choice([0, -1, 1, 2, 100]) if edge and rnd.random() < .2 else rnd.randint(0, 40)
    if ty == "number":
        return rnd.choice([0.0, -5.5, 0.125, 1e6]) if edge and rnd.random() < .2 else rnd.randint(0, 4000) / 4  # quarter grid: exact in binary, so sums do not differ by float order
    if ty == "date":
        if edge and rnd.random() < .3: return rnd.choice([dt.date(2024, 2, 29), dt.date(2024, 12, 31), dt.date(2024, 1, 1), dt.date(2024, 7, 1), dt.date(2024, 3, 31)])
        return dt.date(2023, 1, 1) + dt.timedelta(days=rnd.randint(0, 1095))
    pool = VOC + (EDGE_TXT if edge else [])
    return rnd.choice(pool)
def make_db(schema, seed, n, edge):
    rnd = random.Random(seed); con = duckdb.connect(); con.execute("set default_null_order='nulls_last'")  # Postgres/Snowflake-style default for ascending order
    for t, cols in schema.items():
        data = {c: [gen_value(ty, rnd, edge) for _ in range(n)] for c, ty in cols.items()}
        df = pd.DataFrame(data)
        for c, ty in cols.items():
            if ty == "date": df[c] = pd.to_datetime(df[c])
            if ty == "integer": df[c] = df[c].astype("Int64")
        con.register("tmp_" + t, df)
        con.execute(f"create table {t} as select * from tmp_{t}")
        con.unregister("tmp_" + t)
        if any(ty == "date" for ty in cols.values()):
            for c, ty in cols.items():
                if ty == "date": con.execute(f"alter table {t} alter {c} type date")
    return con

def keyed(con, name, sql, ordered):
    """materialise a query result with a synthetic row key (all columns + occurrence number), as one has to
    for key-based diff tools when an output has no declared primary key"""
    con.execute(f"create or replace table {name}_raw as {sql}")
    cols = [r[0] for r in con.execute(f"describe {name}_raw").fetchall()]
    keyexpr = " || '|' || ".join(f"coalesce(cast(\"{c}\" as varchar), '<NULL>')" for c in cols)
    part = ", ".join(f'"{c}"' for c in cols)
    con.execute(f"create or replace table {name} as select {keyexpr} || '#' || cast(row_number() over (partition by {part}) as varchar) as _k, * from {name}_raw")
    return cols

def tool_multiset(con, c):  # dbt audit_helper compare_queries semantics: rows only in A / only in B (multiset)
    o, n = to_duck(c["old"], c["old_dialect"]), to_duck(c["new"], c["new_dialect"])
    if c["ordered"]:
        a = con.execute(o).fetchall(); b = con.execute(n).fetchall(); return a != b
    return bool(con.execute(f"select count(*) from (({o}) except all ({n}) ) ").fetchone()[0] or con.execute(f"select count(*) from (({n}) except all ({o}))").fetchone()[0])

def tool_datacompy(con, c):
    import datacompy
    o, n = to_duck(c["old"], c["old_dialect"]), to_duck(c["new"], c["new_dialect"])
    keyed(con, "o", o, False); keyed(con, "n", n, False)
    a = con.execute("select * from o").df(); b = con.execute("select * from n").df()
    cmp = datacompy.PandasCompare(a, b, join_columns="_k", df1_name="old", df2_name="new")
    return not cmp.matches()

_CNT = itertools.count()
def uniq(path): return path.replace('.duckdb', f'{next(_CNT)}.duckdb')
def tool_reladiff(con, c, path):
    path = uniq(path)
    import reladiff
    # reladiff needs a file/db: copy outputs into a duckdb file
    o, n = to_duck(c["old"], c["old_dialect"]), to_duck(c["new"], c["new_dialect"])
    keyed(con, "o", o, False); keyed(con, "n", n, False)
    if os.path.exists(path): os.remove(path)
    f = duckdb.connect(path)
    con.execute("create or replace table kk as select _k, dense_rank() over (order by _k) as _i from (select _k from o union select _k from n)")
    for nm in "on":
        df = con.execute(f"select kk._i, {nm}.* from {nm} join kk using (_k)").df(); f.register("d_" + nm, df); f.execute(f"create table {nm} as select * from d_{nm}")
    f.close()
    db = reladiff.connect(f"duckdb://{path}")
    t1 = reladiff.connect_to_table(f"duckdb://{path}", "o", "_i"); t2 = reladiff.connect_to_table(f"duckdb://{path}", "n", "_i")
    res = list(reladiff.diff_tables(t1, t2, threaded=False))
    return len(res) > 0

def tool_sqlmesh(con, c, path):
    path = uniq(path)
    from sqlmesh.core.engine_adapter import create_engine_adapter
    from sqlmesh.core.table_diff import TableDiff
    o, n = to_duck(c["old"], c["old_dialect"]), to_duck(c["new"], c["new_dialect"])
    keyed(con, "o", o, False); keyed(con, "n", n, False)
    if os.path.exists(path): os.remove(path)
    f = duckdb.connect(path)
    for nm in "on":
        df = con.execute(f"select * from {nm}").df(); f.register("d_" + nm, df); f.execute(f"create table {nm} as select * from d_{nm}")
    f.close()
    ad = create_engine_adapter(lambda: duckdb.connect(path), "duckdb")
    td = TableDiff(adapter=ad, source="o", target="n", on=["_k"], source_alias="old", target_alias="new")
    d = td.row_diff()
    return not (d.s_only_count == 0 and d.t_only_count == 0 and d.join_count == d.full_match_count)

def run_sample(c, tool, edge, seeds=(1, 2, 3), n=1000, tmp=None):
    for s in seeds:
        try:
            con = make_db(c["schema"], s, n, edge)
            if tool == "multiset": r = tool_multiset(con, c)
            elif tool == "datacompy": r = tool_datacompy(con, c)
            elif tool == "reladiff": r = tool_reladiff(con, c, os.path.join(tmp, "r.duckdb"))
            elif tool == "sqlmesh": r = tool_sqlmesh(con, c, os.path.join(tmp, "s.duckdb"))
            if r: return "different"
        except Exception as e:
            return "error:" + type(e).__name__ + ":" + str(e)[:80].replace("\n", " ")
    return "equivalent"

def main(out):
    tmp = tempfile.mkdtemp(); rows = []
    tools = {"sqlglot_diff": lambda c: static_diff(c), "sqlglot_canonical": canon_eq}
    for tl in ["multiset", "datacompy", "reladiff", "sqlmesh"]:
        for edge in (False, True):
            tools[f"{tl}_{'edge' if edge else 'generic'}"] = (lambda tl, edge: lambda c: run_sample(c, tl, edge, tmp=tmp))(tl, edge)
    for sname, cases in SETS.items():
        for c in cases:
            r = dict(set=sname, id=c["id"], expected=c["expected"])
            for t, fn in tools.items():
                try: r[t] = fn(c)
                except Exception as e: r[t] = "error:" + type(e).__name__ + ":" + str(e)[:80].replace("\n", " ")
            rows.append(r)
            print(sname, c["id"], {k: v[:11] for k, v in r.items() if k in tools}, flush=True)
    from importlib.metadata import version as _v
    for r in rows: r.update(duckdb=_v("duckdb"), sqlglot=_v("sqlglot"), reladiff=_v("reladiff"), sqlmesh=_v("sqlmesh"), datacompy=_v("datacompy"))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results.csv"))
