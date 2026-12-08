"""Runs the function battery (make_cases.py) under 20 real library version bumps, untuned, one run.

    python benchmark/upgrade_bumps/run.py   # writes results.csv; needs a package index (uv)

Bumps are consecutive public releases (PyPI) of pandas, Polars and DuckDB. Each row is one function x one bump.
"""
import csv, json, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402

NP = "numpy<2"
PD = lambda v: f"pandas=={v} numpy<2"
BUMPS = [  # (id, library, python-before, before pins, python-after, after pins)
    ("PD1", "pandas", "3.8", "pandas==1.0.3 numpy<1.24", "3.11", "pandas==1.5.3 numpy<2"),
    ("PD2", "pandas", "3.10", "pandas==1.4.4 numpy<1.24", "3.10", "pandas==1.5.3 numpy<2"),
    ("PD3", "pandas", "3.10", "pandas==1.5.3 numpy<2", "3.11", "pandas==2.0.3 numpy<2"),
    ("PD4", "pandas", "3.11", "pandas==2.0.3 numpy<2", "3.11", "pandas==2.1.4 numpy<2"),
    ("PD5", "pandas", "3.11", "pandas==2.1.4 numpy<2", "3.11", "pandas==2.2.3 numpy<2"),
    ("PD6", "pandas", "3.11", "pandas==2.2.2 numpy<2", "3.11", "pandas==2.2.3 numpy<2"),
    ("PD7", "pandas", "3.10", "pandas==1.3.5 numpy<1.24", "3.10", "pandas==1.5.3 numpy<2"),
    ("PL1", "polars", "3.11", "polars==0.19.19 numpy<2", "3.11", "polars==0.20.25 numpy<2"),
    ("PL2", "polars", "3.11", "polars==0.20.25 numpy<2", "3.11", "polars==0.20.31 numpy<2"),
    ("PL3", "polars", "3.11", "polars==0.20.31 numpy<2", "3.11", "polars==1.0.0 numpy<2"),
    ("PL4", "polars", "3.11", "polars==1.0.0 numpy<2", "3.11", "polars==1.9.0 numpy<2"),
    ("PL5", "polars", "3.11", "polars==1.9.0 numpy<2", "3.11", "polars==1.12.0 numpy<2"),
    ("DB1", "duckdb", "3.11", "duckdb==0.7.1", "3.11", "duckdb==0.8.0"),
    ("DB2", "duckdb", "3.11", "duckdb==0.8.0", "3.11", "duckdb==0.8.1"),
    ("DB3", "duckdb", "3.11", "duckdb==0.8.1", "3.11", "duckdb==0.9.2"),
    ("DB4", "duckdb", "3.11", "duckdb==0.9.2", "3.11", "duckdb==0.10.3"),
    ("DB5", "duckdb", "3.11", "duckdb==0.10.3", "3.11", "duckdb==1.0.0"),
    ("DB6", "duckdb", "3.11", "duckdb==1.0.0", "3.11", "duckdb==1.1.3"),
    ("DB7", "duckdb", "3.11", "duckdb==1.1.3", "3.11", "duckdb==1.2.2"),
    ("DB8", "duckdb", "3.11", "duckdb==1.1.2", "3.11", "duckdb==1.1.3"),
]
PANDAS_FOR_DUCKDB = "pandas==2.2.3 numpy<2"

def spec(py, pins, lib):
    extra = f" {PANDAS_FOR_DUCKDB}" if lib == "duckdb" else ""
    return f"python={py} {pins}{extra}"

def _errored(outs):
    """True when a side raised instead of returning a table (the harness records it as [["RuntimeError"]])."""
    return any(isinstance(x, (list, tuple)) and len(x) == 1 and isinstance(x[0], str) and x[0].endswith("Error") for x in outs)

def classify(cx):
    """'different' = both sides returned values and they differ (the case of interest).
    'crash-before' / 'crash-after' = one side raised on the smallest input: a loud change, not a silent one."""
    b, a = _errored(cx.get("before", [])), _errored(cx.get("after", []))
    if b and not a: return "crash-before"
    if a and not b: return "crash-after"
    if b and a: return "both-crash"
    before, after = [normalise(r) for r in cx["before"]], [normalise(r) for r in cx["after"]]
    if before == after: return "representation"      # same rows in the same order (NaN vs None, -0.0 vs 0.0)
    if sorted(map(repr, before)) == sorted(map(repr, after)): return "order-only"   # same rows, different order
    return "different"

def normalise(row):
    """NaN and None are one missing value; -0.0 and 0.0 are one zero. Used only to split the verdicts."""
    def one(v):
        if v is None or (isinstance(v, float) and v != v): return None
        if isinstance(v, float) and v == 0: return 0.0
        return v
    return tuple(one(v) for v in row) if isinstance(row, (list, tuple)) else row

if __name__ == "__main__":
    rows = []
    cases = sorted((HERE / "cases").glob("*.py"))
    for bid, lib, pyb, pb, pya, pa in BUMPS:
        for case in cases:
            name = case.stem
            if lib == "duckdb" and not name.startswith("db_"): continue
            if lib == "polars" and not name.startswith("pl_"): continue
            if lib == "pandas" and not name.startswith("pd_"): continue
            stack = "pandas" if lib in ("pandas", "duckdb") else "polars"
            pkgs = ["duckdb", "pandas"] if lib == "duckdb" else [stack]
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec(pyb, pb, lib), spec(pya, pa, lib), stack=stack, packages=pkgs)
                cx = r["counterexample"]
                res = "same" if not cx else classify(cx)
                detail = json.dumps({k: cx[k] for k in cx if k in ("rows", "before", "after")}, default=str)[:600] if cx else ""
            except Exception as exc:  # environment or worker failure: recorded, not hidden
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, lib, pb, pa, name, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bump", "library", "before", "after", "function", "result", "detail", "seconds"])
        w.writerows(rows)
