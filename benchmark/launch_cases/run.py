"""Real DuckDB bumps x public dbt-package SQL. One run, untuned. python benchmark/launch_cases/run.py"""
import csv, json, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE.parent / "upgrade_bumps"))
from fixwitness.equiv.versiondiff import check_versions
import importlib.util as _u; _s=_u.spec_from_file_location("ub",HERE.parent/"upgrade_bumps"/"run.py"); _m=_u.module_from_spec(_s); _s.loader.exec_module(_m); classify=_m.classify
BUMPS = [("L1","1.0.0","1.1.3"),("L2","1.1.3","1.2.2"),("L3","1.2.2","1.3.2"),("L4","1.3.2","1.4.5"),("L5","1.4.5","1.5.6"),("L6","1.5.6","2.0.1")]
PD = "pandas==2.2.3 numpy<2"
rows = []
only = sys.argv[1:]
for bid, a, b in BUMPS:
    if only and bid not in only: continue
    for case in sorted((HERE/"cases").glob("*.py")):
        t0 = time.time()
        try:
            r = check_versions(f"{case}:f", None, f"python=3.11 duckdb=={a} {PD}", f"python=3.11 duckdb=={b} {PD}", stack="pandas", packages=["duckdb","pandas"])
            cx = r["counterexample"]; res = "same" if not cx else classify(cx)
            det = json.dumps({k: cx[k] for k in cx if k in ("rows","before","after")}, default=str)[:700] if cx else ""
        except Exception as e:
            res, det = "error", f"{type(e).__name__}: {str(e)[:200]}"
        rows.append([bid, a, b, case.stem, res, det, round(time.time()-t0,1)]); print(rows[-1], flush=True)
out = HERE / ("results_" + "_".join(only or ["all"]) + ".csv")
with open(out, "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["bump","before","after","case","result","detail","seconds"]); w.writerows(rows)
