"""python benchmark/documented_extra/run.py [out.csv]  -- one run, default settings (200 inputs, seed 1337)."""
from importlib.metadata import version as _version
import csv, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from fixwitness import sqlequiv
from cases_sql import CASES

def main(out):
    rows = []
    for c in CASES:
        try:
            r = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], c["old_dialect"], c["new_dialect"], 200, 1337, c["ordered"])
            v, d = r["verdict"], r.get("detail", "")
        except Exception as e:
            v, d = "error", f"{type(e).__name__}: {e}"
        rows.append(dict(id=c["id"], expected=c["expected"], verdict=v, source_type=c["source_type"], detail=d.replace("\n", " ")[:140]))
    for _r in rows: _r["duckdb"] = _version("duckdb"); _r["sqlglot"] = _version("sqlglot")  # versions the numbers were measured with
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    dif = [r for r in rows if r["expected"] == "different"]; eq = [r for r in rows if r["expected"] == "equivalent"]
    print(f"caught {sum(r['verdict']=='different' for r in dif)}/{len(dif)}  false alarms {sum(r['verdict']!='equivalent' for r in eq)}/{len(eq)}")
    for r in rows:
        if (r["expected"] == "different") != (r["verdict"] == "different"): print("WRONG", r["id"], r["expected"], r["verdict"], r["detail"])

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "results.csv"))
