"""One untuned run of fixwitness on the fresh pandas and Polars cases. Usage: run_fresh.py <out_prefix>"""
import csv, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixwitness.equiv import driver, pandas_adapter as pa, polars_adapter as pla
import cases_pandas_fresh as P, cases_polars_fresh as L

def run(cases, adapter_cls, schema, tag, d):
    rows = []
    for c in cases:
        po, pn = os.path.join(d, tag + c["id"] + "_old.py"), os.path.join(d, tag + c["id"] + "_new.py")
        open(po, "w").write(c["old"]); open(pn, "w").write(c["new"])
        try:
            r = driver.check(adapter_cls(), po + ":f", pn + ":f", schema, n=3)
            verdict = "equivalent" if r["proof"]["verdict"] == "pass" else "different"
        except Exception as e:
            verdict = "error:" + type(e).__name__
        rows.append(dict(adapter=tag, id=c["id"], kind=c["kind"], expected=c["expected"], fixwitness=verdict))
    return rows

if __name__ == "__main__":
    out = sys.argv[1]
    with tempfile.TemporaryDirectory() as d:
        rows = run(P.cases(), pa.PandasAdapter, P.SCHEMA, "pandas_", d) + run(L.cases(), pla.PolarsAdapter, L.SCHEMA, "polars_", d)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for r in rows: print(*r.values())
