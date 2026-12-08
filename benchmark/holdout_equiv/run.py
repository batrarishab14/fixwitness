"""Usage: python benchmark/holdout_equiv/run.py [cases_module] [out.csv]"""
from importlib.metadata import version as _version
import csv, importlib, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from fixwitness import sqlequiv
from fixwitness.equiv import driver
from fixwitness.equiv.pandas_adapter import PandasAdapter
from fixwitness.equiv.polars_adapter import PolarsAdapter

def main(mod, out):
    cases = importlib.import_module(mod).CASES
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for c in cases:
            detail = ""
            try:
                if c["stack"] == "sql":
                    r = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], None, None, 200, 1337, c["ordered"])
                    v, detail = r["verdict"], r.get("detail", "")
                    if v not in ("equivalent", "different"): v = "error"
                else:
                    po, pn = os.path.join(d, c["id"] + "_o.py"), os.path.join(d, c["id"] + "_n.py")
                    open(po, "w").write(c["old"]); open(pn, "w").write(c["new"])
                    a = (PandasAdapter if c["stack"] == "pandas" else PolarsAdapter)()
                    r = driver.check(a, po + ":f", pn + ":f", c["schema"], n=3, ordered=c["ordered"])
                    v = "equivalent" if r["proof"]["verdict"] == "pass" else "different"
                    cx = r.get("counterexample"); detail = str(cx)[:150] if cx else ""
            except Exception as e:
                v, detail = "error", f"{type(e).__name__}: {e}"
            rows.append(dict(id=c["id"], stack=c["stack"], expected=c["expected"], verdict=v, detail=detail.replace("\n", " ")[:150]))
    for _r in rows: _r["duckdb"] = _version("duckdb"); _r["sqlglot"] = _version("sqlglot")  # versions the numbers were measured with
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for st in ("sql", "pandas", "polars", None):
        rs = [r for r in rows if st is None or r["stack"] == st]
        dif = [r for r in rs if r["expected"] == "different"]; eq = [r for r in rs if r["expected"] == "equivalent"]
        hit = sum(r["verdict"] == "different" for r in dif); fa = sum(r["verdict"] != "equivalent" for r in eq)
        print(f"{st or 'ALL':7} caught {hit}/{len(dif)}  false alarms {fa}/{len(eq)}  errors {sum(r['verdict']=='error' for r in rs)}")
    for r in rows:
        if (r["expected"] == "different") != (r["verdict"] == "different"): print("WRONG", r["id"], r["expected"], r["verdict"], r["detail"][:100])

if __name__ == "__main__":
    main(*(sys.argv[1:3] or ["cases", "benchmark/holdout_equiv/results.csv"]))
