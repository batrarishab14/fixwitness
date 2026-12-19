"""Check each Gemini label on DuckDB with random data (NULLs, duplicates, boundary dates/literals).
wrong -> some dataset must make `mart` differ; correct -> no dataset may (N datasets each).
Usage: python label_check.py [N]"""
import json, random, re, sys, datetime as dt
from pathlib import Path
import duckdb
from schemas import S
here = Path(__file__).parent
N = int(sys.argv[1]) if len(sys.argv) > 1 else 400

def render(sql):
    sql = re.sub(r"\{\{\s*source\('raw',\s*'(\w+)'\)\s*\}\}", r"\1", sql)
    return re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", sql)

def gen(con, ddl, lits, rng):
    for stmt in filter(None, ddl.split(";")):
        m = re.match(r"create table (\w+)\((.*)\)", stmt.strip())
        tbl, cols = m.group(1), [c.strip().split() for c in m.group(2).split(",")]
        con.execute(stmt)
        for _ in range(rng.randint(0, 14)):
            row = []
            for _, ty in cols:
                if rng.random() < 0.15: row.append(None); continue
                if ty == "int": row.append(rng.randint(1, 5))
                elif ty == "double": row.append(float(rng.randint(1, 50)))
                elif ty == "boolean": row.append(rng.random() < .5)
                elif ty == "date": row.append(rng.choice([dt.date(2025,12,31), dt.date(2026,1,1), dt.date(2026,1,31), dt.date(2026,2,15), dt.date(2026,12,31), dt.date(2027,1,1)]))
                elif ty == "timestamp": row.append(rng.choice([dt.datetime(2026,3,1)]))
                else: row.append(rng.choice(lits + ["x", "y"]))
            con.execute(f"insert into {tbl} values ({','.join('?'*len(row))})", row)

def mart(case, edited, rng_seed):
    d = here / "cases" / case
    meta = json.loads((d / "meta.json").read_text())
    sqls = {m: render((d / f"{m}.sql").read_text()) for m in ("stg", "int", "mart")}
    if edited: sqls[meta["edited_model"]] = render(meta["edited_sql"])
    return sqls

res = {}
for d in sorted((here / "cases").iterdir()):
    case = d.name
    meta = json.loads((d / "meta.json").read_text())
    base, edit = mart(case, False, 0), mart(case, True, 0)
    lits = sorted(set(re.findall(r"'([^']+)'", " ".join(base.values()) + " " + " ".join(edit.values()))))
    lits = [l for l in lits if not re.match(r"\d{4}-", l)]
    ndiff = 0; err = None
    for i in range(N):
        rng = random.Random(i)
        try:
            outs = []
            for sq in (base, edit):
                con = duckdb.connect()
                gen(con, S[case], lits, random.Random(i))
                for m in ("stg", "int", "mart"):
                    con.execute(f"create view {m} as {sq[m]}")
                outs.append(sorted(map(repr, con.execute("select * from mart").fetchall())))
                con.close()
            ndiff += outs[0] != outs[1]
        except Exception as e:
            err = repr(e); break
    ok = (ndiff > 0) if meta["label"] == "wrong" else (ndiff == 0 and err is None)
    res[case] = dict(label=meta["label"], datasets=N, mart_differs_on=ndiff, error=err, label_confirmed=ok)
    print(case, meta["label"], f"differs {ndiff}/{N}", "CONFIRMED" if ok else f"NOT CONFIRMED {err or ''}")
(here / "label_check_result.json").write_text(json.dumps(res, indent=1))
