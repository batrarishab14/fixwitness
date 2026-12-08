"""Wrap public dbt-package SQL (rendered 'new' side from benchmark/upstream_fixes) as single-table DuckDB functions.
Each case: SQL text is the real dbt-utils / dbt-expectations macro output (not written by us); the schema is ours."""
import json, pathlib
H = pathlib.Path(__file__).parent
T = {"integer": "int", "text": "str", "date": "date"}
d = json.load(open(H.parent / "upstream_fixes" / "cases_rendered.json"))
seen = set()
for c in d:
    if c["status"] != "ok" or set(c["tables"]) != {"t"} or not c["tables"]["t"]: continue
    key = (c["repo"], c["macro"])
    if key in seen: continue          # one case per macro
    seen.add(key)
    sch = {k: T[v] for k, v in c["tables"]["t"].items()}
    src = f'''"""{c["repo"]}.{c["macro"]} rendered SQL (source commit {c["source"]}). Public code, not written by us."""
import duckdb
SCHEMA = {sch!r}
SQL = {c["new"]!r}

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
'''
    (H / "cases" / f'{c["id"].lower()}_{c["macro"]}.py').write_text(src)
print(len(seen), "cases")
