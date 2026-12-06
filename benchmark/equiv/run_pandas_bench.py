"""Run the pandas equivalence benchmark. Usage: python benchmark/equiv/run_pandas_bench.py [out.csv]"""
import csv, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from fixwitness.equiv import driver, pandas_adapter as pa
from fixwitness.equiv.types import compare_tables
from fixwitness.equiv.adapter import Table
from cases_pandas import CASES, SCHEMA

def _numsig(t):
    sums = []
    for i in range(len(t.columns)):
        v = [r[i] for r in t.rows if isinstance(r[i], (int, float)) and not isinstance(r[i], bool) and r[i] == r[i]]
        sums.append(str(round(sum(v), 9)) if v else None)
    return (len(t.rows), sorted(map(str, sums)))

def main(out):
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for c in CASES:
            po, pn = os.path.join(d, c["id"] + "_old.py"), os.path.join(d, c["id"] + "_new.py")
            open(po, "w").write(c["old"]); open(pn, "w").write(c["new"])
            a = pa.PandasAdapter()
            try:
                r = driver.check(a, po + ":f", pn + ":f", SCHEMA, n=3)
                fw = "equivalent" if r["proof"]["verdict"] == "pass" else "different"
            except Exception as e:
                fw = "error"
            try:
                bo, bn = a.load(po + ":f", "before"), a.load(pn + ":f", "after")
                t0 = a.make_inputs(SCHEMA, None, 3)[0]       # first generated input = the "typical sample"
                o, n = driver._run(a, bo, t0), driver._run(a, bn, t0)
                b1 = "different" if compare_tables(o, n) else "equivalent"
                b2 = "different" if _numsig(o) != _numsig(n) else "equivalent"
            except Exception:
                b1 = b2 = "error"
            rows.append(dict(id=c["id"], kind=c["kind"], expected=c["expected"], fixwitness=fw,
                             B1_sample_output=b1, B2_counts_sums=b2))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for r in rows: print(r["id"], r["expected"], r["fixwitness"], r["B1_sample_output"], r["B2_counts_sums"])

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "benchmark/equiv/results_pandas.csv")
