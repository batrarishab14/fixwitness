"""PySpark widened run: 24 Spark SQL expressions, 4 current pairs, one run, untuned (pinned, sandbox)."""
import csv, json, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402
import run_duckdb_wide as rd  # noqa: E402
ub = rd.ub
BUMPS = [("PS_3.5.10_4.0.5", "3.5.10", "4.0.5"), ("PS_4.0.5_4.1.4", "4.0.5", "4.1.4"),
         ("PS_4.1.4_4.2.1", "4.1.4", "4.2.1"), ("PS_4.2.1_4.3.0", "4.2.1", "4.3.0")]
def spec(v): return f"python=3.12 pyspark=={v} pandas==2.2.3"
if __name__ == "__main__":
    rows = []
    for bid, vb, va in BUMPS:
        for case in sorted((HERE / "cases_pyspark").glob("*.py")):
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec(vb), spec(va), stack="pandas", packages=["pyspark", "pandas"])
                cx = r["counterexample"]
                res, detail = ("same", "") if not cx else (ub.classify(cx), json.dumps(rd.diff_detail(case, cx), default=str)[:3000])
            except Exception as exc:
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, vb, va, case.stem, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results_pyspark_wide.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["bump", "before", "after", "function", "result", "detail", "seconds"]); w.writerows(rows)
