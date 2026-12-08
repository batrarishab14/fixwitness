"""python benchmark/upstream_fixes/run.py [out.csv]  -- one run, default settings (200 inputs, seed 1337), DuckDB.
Reads cases_rendered.json (made by build.py from the upstream repos; labels in cases_def.py)."""
from importlib.metadata import version as _version
import csv, json, os, sys
from fixwitness import sqlequiv

HERE = os.path.dirname(os.path.abspath(__file__))

def main(out):
    cases = [c for c in json.load(open(os.path.join(HERE, "cases_rendered.json"))) if c["status"] == "ok"]
    rows = []
    for c in cases:
        try:
            r = sqlequiv.check_equivalence(c["old"], c["new"], c["tables"], None, None, 200, 1337, False)
            v, d = r["verdict"], r.get("detail", "")
        except Exception as e:
            v, d = "error", f"{type(e).__name__}: {e}"
        rows.append(dict(id=c["id"], label=c["label"], verdict=v, source=c["source"], note=c["note"], detail=d.replace("\n", " ")[:160]))
    for _r in rows: _r["duckdb"] = _version("duckdb"); _r["sqlglot"] = _version("sqlglot")  # versions the numbers were measured with
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    dif = [r for r in rows if r["label"] == "different"]; eq = [r for r in rows if r["label"] == "equivalent"]
    print(f"cases {len(rows)}  caught {sum(r['verdict']=='different' for r in dif)}/{len(dif)}  controls flagged {sum(r['verdict']!='equivalent' for r in eq)}/{len(eq)}  errors {sum(r['verdict']=='error' for r in rows)}")
    for r in rows:
        if (r["label"] == "different") != (r["verdict"] == "different"): print("WRONG", r["id"], r["label"], r["verdict"], r["detail"])

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results_untuned.csv"))
