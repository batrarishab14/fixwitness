"""Widened DuckDB run: 301 expressions (7 functions) under 7 bumps, one run, untuned.

Bumps: the 4 newest-series pairs from SELECTION_RULE.md, plus 3 older pairs (about 2 to 3 years back, DuckDB 0.9.2 to 1.1.3).
    python benchmark/silent_change/wide/run_duckdb_wide.py   # writes results_duckdb_wide.csv
"""
import csv, importlib.util, json, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
from fixwitness.equiv.versiondiff import check_versions  # noqa: E402

spec = importlib.util.spec_from_file_location("ub", HERE.parent.parent / "upgrade_bumps" / "run.py")
ub = importlib.util.module_from_spec(spec); spec.loader.exec_module(ub)  # reuse classify()

PY = "3.12"
BUMPS = [
    ("OLD_0.9.2_0.10.3", "duckdb==0.9.2", "duckdb==0.10.3"),
    ("OLD_0.10.3_1.0.0", "duckdb==0.10.3", "duckdb==1.0.0"),
    ("OLD_1.0.0_1.1.3", "duckdb==1.0.0", "duckdb==1.1.3"),
    ("DB_1.2.2_1.3.2", "duckdb==1.2.2", "duckdb==1.3.2"),
    ("DB_1.3.2_1.4.5", "duckdb==1.3.2", "duckdb==1.4.5"),
    ("DB_1.4.5_1.5.6", "duckdb==1.4.5", "duckdb==1.5.6"),
    ("DB_1.5.6_2.0.1", "duckdb==1.5.6", "duckdb==2.0.1"),
]

def spec_for(pins):
    py = "3.11" if pins.startswith("duckdb==0.") else PY  # duckdb 0.9.x has no 3.12 wheel
    return f"python={py} {pins} pandas==2.2.3"


def diff_detail(case, cx):
    """Name the expressions whose output differs: output column j is the j-th non-SELECT expression."""
    import ast  # read EXPRS without importing duckdb in this process
    tree = ast.parse(case.read_text(encoding="utf-8"))
    exprs = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "EXPRS")
    scalar = [e for e in exprs if not e.upper().startswith(("SELECT", "WITH"))]
    b, a = cx["before"], cx["after"]
    out = {"rows": cx.get("rows"), "diff_exprs": []}
    if len(b) == len(a) and b and len(b[0]) == len(scalar):
        for j, e in enumerate(scalar):
            cells = [(b[i][j], a[i][j]) for i in range(len(b)) if b[i][j] != a[i][j]]
            if cells:
                out["diff_exprs"].append({"expr": e, "before": cells[0][0], "after": cells[0][1]})
    else:
        out["raw"] = {"before": b, "after": a}
    return out

if __name__ == "__main__":
    rows = []
    cases = sorted((HERE / "cases_duckdb").glob("*.py"))
    for bid, pb, pa in BUMPS:
        for case in cases:
            t0 = time.time()
            try:
                r = check_versions(f"{case}:f", None, spec_for(pb), spec_for(pa), stack="pandas", packages=["duckdb", "pandas"])
                cx = r["counterexample"]
                if not cx:
                    res, detail = "same", ""
                else:
                    res = ub.classify(cx)
                    detail = json.dumps(diff_detail(case, cx), default=str)[:3000]
            except Exception as exc:
                res, detail = "error", f"{type(exc).__name__}: {str(exc)[:200]}"
            rows.append([bid, pb, pa, case.stem, res, detail, round(time.time() - t0, 1)])
            print(rows[-1], flush=True)
    with open(HERE / "results_duckdb_wide.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bump", "before", "after", "function", "result", "detail", "seconds"])
        w.writerows(rows)
