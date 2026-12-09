"""Silent-change record: run the existing 32-function battery under the 12 bumps in SELECTION_RULE.md, one run.

    python benchmark/silent_change/run.py   # writes results.csv (needs a package index via uv)
"""
import csv, json, sys, time
from pathlib import Path

HERE = Path(__file__).parent
CASES = HERE.parent / "upgrade_bumps" / "cases"
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE.parent / "upgrade_bumps"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402
from run import classify  # noqa: E402  (same classes as the earlier run)

PY = "3.12"
BUMPS = [
    ("PD_2.1.4_2.2.3", "pandas", "pandas==2.1.4", "pandas==2.2.3"),
    ("PD_2.2.3_2.3.3", "pandas", "pandas==2.2.3", "pandas==2.3.3"),
    ("PD_2.3.3_3.0.6", "pandas", "pandas==2.3.3", "pandas==3.0.6"),
    ("PD_3.0.6_3.1.2", "pandas", "pandas==3.0.6", "pandas==3.1.2"),
    ("DB_1.2.2_1.3.2", "duckdb", "duckdb==1.2.2", "duckdb==1.3.2"),
    ("DB_1.3.2_1.4.5", "duckdb", "duckdb==1.3.2", "duckdb==1.4.5"),
    ("DB_1.4.5_1.5.6", "duckdb", "duckdb==1.4.5", "duckdb==1.5.6"),
    ("DB_1.5.6_2.0.1", "duckdb", "duckdb==1.5.6", "duckdb==2.0.1"),
    ("PL_1.43.2_1.44.2", "polars", "polars==1.43.2", "polars==1.44.2"),
    ("PL_1.44.2_2.0.0", "polars", "polars==1.44.2", "polars==2.0.0"),
    ("PL_2.0.0_2.1.0", "polars", "polars==2.0.0", "polars==2.1.0"),
    ("PL_2.1.0_2.2.0", "polars", "polars==2.1.0", "polars==2.2.0"),
]

def spec(pins, lib):
    extra = " pandas==2.2.3" if lib == "duckdb" else ""
    return f"python={PY} {pins}{extra}"

if __name__ == "__main__":
    rows = []
    cases = sorted(CASES.glob("*.py"))
    for bid, lib, pb, pa in BUMPS:
        prefix = {"pandas": "pd_", "duckdb": "db_", "polars": "pl_"}[lib]
        stack = "pandas" if lib in ("pandas", "duckdb") else "polars"
        pkgs = ["duckdb", "pandas"] if lib == "duckdb" else [stack]
        for case in cases:
            if not case.stem.startswith(prefix):
                continue
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec(pb, lib), spec(pa, lib), stack=stack, packages=pkgs)
                cx = r["counterexample"]
                res = "same" if not cx else classify(cx)
                detail = json.dumps({k: cx[k] for k in cx if k in ("rows", "before", "after")}, default=str)[:600] if cx else ""
            except Exception as exc:
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, lib, pb, pa, case.stem, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bump", "library", "before", "after", "function", "result", "detail", "seconds"])
        w.writerows(rows)
