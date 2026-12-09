"""sqlglot widened run: 50 fixed SQL translations in 3 functions, under 4 current and 2 older bumps, one run, untuned.

Bumps: current 4 pairs by rule R1 (30.35.0 -> 30.36.0 -> 30.37.0 -> 30.38.0 -> 30.39.0 is 4 adjacent pairs; sqlglot releases every patch),
plus 2 older pairs from the 25.x line (about 2 to 3 years back).
"""
import csv, json, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402
import run_duckdb_wide as rd  # noqa: E402
ub = rd.ub
BUMPS = [
    ("SG_30.35_30.36", "30.35.0", "30.36.0"), ("SG_30.36_30.37", "30.36.0", "30.37.0"),
    ("SG_30.37_30.38", "30.37.0", "30.38.0"), ("SG_30.38_30.39", "30.38.0", "30.39.0"),
    ("OLD_SG_25.10_25.11", "25.10.0", "25.11.0"), ("OLD_SG_25.20_25.21", "25.20.0", "25.21.0"),
]
def spec(v): return f"python=3.12 sqlglot=={v} pandas==2.2.3"
if __name__ == "__main__":
    rows = []
    for bid, vb, va in BUMPS:
        for case in sorted((HERE / "cases_sqlglot").glob("*.py")):
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec(vb), spec(va), stack="pandas", packages=["sqlglot", "pandas"])
                cx = r["counterexample"]
                res, detail = ("same", "") if not cx else (ub.classify(cx), json.dumps(rd.diff_detail(case, cx), default=str)[:3000])
            except Exception as exc:
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, vb, va, case.stem, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results_sqlglot_wide.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["bump", "before", "after", "function", "result", "detail", "seconds"]); w.writerows(rows)
