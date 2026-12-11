"""python run_tool.py {fixwitness|provensql|seg0|seg15} OUT.csv   -- one run of one tool on cases.json (frozen, see FROZEN.sha256).
Untuned: no setting was changed after seeing any result. Verdicts: 'flagged' (tool says the two differ), 'clean' (tool says same / found nothing),
'could_not_run' (error or UNKNOWN). Needs the venv of that tool (see RESULTS.md)."""
import csv, json, os, sys, tempfile, time, importlib.metadata as md
HERE = os.path.dirname(os.path.abspath(__file__))
tool, out = sys.argv[1], sys.argv[2]
cases = json.load(open(os.path.join(HERE, "cases.json")))

def run_fixwitness(c):
    from fixwitness import sqlequiv
    r = sqlequiv.check_equivalence(c["old"], c["new"], c["tables"], None, None, 200, 1337, False)
    v = r["verdict"]
    return ("flagged" if v == "different" else "clean" if v == "equivalent" else "could_not_run"), v + ": " + r.get("detail", "")

_YT = {"integer": "INT64", "text": "STRING", "date": "DATE", "timestamp": "TIMESTAMP"}
def run_provensql(c):
    import yaml
    from provensql import catalog as cat
    from provensql.compare import compare
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "cat.yaml")
        yaml.safe_dump({"tables": {t: {"columns": {k: _YT[v] for k, v in cols.items()}} for t, cols in c["tables"].items()}}, open(p, "w"))
        v = compare(c["old"], c["new"], catalog=cat.load(p))
    t = v.type.value
    return ("flagged" if t in ("DIFFERENT", "SCHEMA_CHANGE") else "clean" if t == "EQUIVALENT" else "could_not_run"), t + ": " + v.reason

_ST = {"integer": ("int", 0, 40), "text": ("varchar", None, None), "date": ("date", None, None), "timestamp": ("timestamp", None, None)}
def run_seg(c, bias):
    from sql_equivalence_guard.schema import ColumnSpec, TableSpec
    from sql_equivalence_guard.oracle import run_trials
    specs = {t: TableSpec(t, tuple(ColumnSpec(k, _ST[v][0], nullable=True, low=_ST[v][1], high=_ST[v][2]) for k, v in cols.items())) for t, cols in c["tables"].items()}
    r = run_trials(c["old"], c["new"], specs, 200, 60, 1337, edge_case_bias=bias)
    return ("flagged" if r.n_differing else "clean"), f"{r.n_differing}/{r.n_trials} trials differ"

def vers():
    names = {"fixwitness": ["fixwitness-data", "duckdb", "sqlglot"], "provensql": ["provensql", "duckdb", "sqlglot"]}.get(tool, ["duckdb"])
    v = {n: md.version(n) for n in names}
    if tool.startswith("seg"): v["sql-equivalence-guard"] = md.version("sql-equivalence-guard") + " (git fb3bca78)"
    return json.dumps(v)

rows = []
for c in cases:
    t0 = time.time()
    try:
        s, d = {"fixwitness": run_fixwitness, "provensql": run_provensql, "seg0": lambda x: run_seg(x, 0.0), "seg15": lambda x: run_seg(x, 0.15)}[tool](c)
    except Exception as e:
        s, d = "could_not_run", f"{type(e).__name__}: {str(e)[:150]}"
    rows.append(dict(id=c["id"], set=c["set"], label=c["label"], disputed_label=c["disputed_label"], tool=tool, status=s, detail=d.replace("\n", " ")[:200], seconds=round(time.time() - t0, 1)))
V = vers()
for r in rows: r["versions"] = V
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
dif = [r for r in rows if r["label"] == "different"]; eq = [r for r in rows if r["label"] == "equivalent"]
print(tool, V, f"caught {sum(r['status']=='flagged' for r in dif)}/{len(dif)} false alarms {sum(r['status']=='flagged' for r in eq)}/{len(eq)} could_not_run {sum(r['status']=='could_not_run' for r in rows)}")
