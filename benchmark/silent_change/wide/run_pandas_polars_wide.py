"""Widened pandas and Polars runs (73 and 70 expressions, 3 functions each), one run, untuned.

Bumps: the 4 current pairs from SELECTION_RULE.md for each library, plus 2 older pairs
(pandas 2.0.3 -> 2.1.4; Polars 0.20.31 -> 1.0.0 and 1.0.0 -> 1.9.0; about 2 to 3 years back).
    python benchmark/silent_change/wide/run_pandas_polars_wide.py   # writes results_pandas_polars_wide.csv
"""
import csv, importlib.util, json, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402
import run_duckdb_wide as rd  # noqa: E402  (reuses diff_detail and the classes)
ub = rd.ub

BUMPS = [
    ("OLD_PD_2.0.3_2.1.4", "pandas", "2.0.3", "2.1.4", "3.11"),
    ("PD_2.1.4_2.2.3", "pandas", "2.1.4", "2.2.3", "3.12"),
    ("PD_2.2.3_2.3.3", "pandas", "2.2.3", "2.3.3", "3.12"),
    ("PD_2.3.3_3.0.6", "pandas", "2.3.3", "3.0.6", "3.12"),
    ("PD_3.0.6_3.1.2", "pandas", "3.0.6", "3.1.2", "3.12"),
    ("OLD_PL_0.20.31_1.0.0", "polars", "0.20.31", "1.0.0", "3.12"),
    ("OLD_PL_1.0.0_1.9.0", "polars", "1.0.0", "1.9.0", "3.12"),
    ("PL_1.43.2_1.44.2", "polars", "1.43.2", "1.44.2", "3.12"),
    ("PL_1.44.2_2.0.0", "polars", "1.44.2", "2.0.0", "3.12"),
    ("PL_2.0.0_2.1.0", "polars", "2.0.0", "2.1.0", "3.12"),
    ("PL_2.1.0_2.2.0", "polars", "2.1.0", "2.2.0", "3.12"),
]


def spec(lib, ver, py):
    pin = f"pandas=={ver}" if lib == "pandas" else f"polars=={ver}"
    return f"python={py} {pin}" + (" numpy<2" if lib == "pandas" and ver.startswith(("1.", "2.0")) else "")


if __name__ == "__main__":
    rows = []
    for bid, lib, vb, va, py in BUMPS:
        stack = "pandas" if lib == "pandas" else "polars"
        cases = sorted((HERE / f"cases_{lib}").glob("*.py"))
        for case in cases:
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec(lib, vb, py), spec(lib, va, py), stack=stack, packages=[lib])
                cx = r["counterexample"]
                if not cx:
                    res, detail = "same", ""
                else:
                    res = ub.classify(cx)
                    detail = json.dumps(rd.diff_detail(case, cx), default=str)[:3000]
            except Exception as exc:
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, vb, va, case.stem, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results_pandas_polars_wide.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bump", "before", "after", "function", "result", "detail", "seconds"])
        w.writerows(rows)
