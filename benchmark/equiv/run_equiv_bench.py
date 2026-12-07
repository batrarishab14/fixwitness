"""Run the SQL equivalence benchmark. Usage: python benchmark/equiv/run_equiv_bench.py [out.csv]"""
from importlib.metadata import version as _version
import csv, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from fixwitness import sqlequiv
from cases_sql import CASES

def typical(schema):
    inp = sqlequiv.generate_inputs(schema, 1337, 1)[0]   # "typical rows"
    return inp.tables

def _numsig(t):
    """Row count and the sum of every numeric column (what a reconciliation looks at)."""
    sums = []
    for i, _ in enumerate(t.columns):
        vals = [r[i] for r in t.rows if isinstance(r[i], (int, float)) and not isinstance(r[i], bool)]
        sums.append(round(sum(vals), 9) if vals else None)
    return (len(t.rows), sorted(map(str, sums)))

def baselines(c):
    """B1: outputs equal on the typical-rows input. B2: row count and numeric column sums equal on it."""
    from fixwitness import semantics
    t = typical(c["schema"])
    semantics.ENABLED = False  # baselines only translate; dialect semantics are fixwitness' addition
    try:
        o = sqlequiv._run(c["old"], c["old_dialect"], c["schema"], t)
        n = sqlequiv._run(c["new"], c["new_dialect"], c["schema"], t)
    finally:
        semantics.ENABLED = True
    if o[0] != "ok" or n[0] != "ok":
        return "error", "error"
    b1 = "different" if sqlequiv.compare(o, n, False) else "equivalent"
    b2 = "different" if _numsig(o[1]) != _numsig(n[1]) else "equivalent"
    return b1, b2

def main(out):
    rows = []
    for c in CASES:
        rec = sqlequiv.check_equivalence(c["old"], c["new"], c["schema"], c["old_dialect"], c["new_dialect"], 200, 1337, False)
        rows.append(dict(id=c["id"], kind=c["kind"], expected=c["expected"], fixwitness=rec["verdict"], B1_sample_output=baselines(c)[0], B2_counts_sums=baselines(c)[1],
                         inputs_run=rec.get("inputs_run", ""), detail=rec.get("detail", "")[:120].replace("\n", " ")))
    for _r in rows: _r["duckdb"] = _version("duckdb"); _r["sqlglot"] = _version("sqlglot")  # versions the numbers were measured with
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for r in rows: print(r["id"], r["expected"], r["fixwitness"], r["detail"][:60])

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "benchmark/equiv/results_sql.csv")
