#!/usr/bin/env python3
"""Fail if a committed benchmark number no longer reproduces.

    python scripts/check_benchmark_numbers.py [market23 documented_extra fresh_set equiv]

Re-runs the SQL benchmarks with the installed duckdb and sqlglot and compares every case's verdict with the committed
results CSV. Fails (exit 1) if any verdict differs, or if the DuckDB minor version differs from the one recorded in the CSV
(the `duckdb` column).
Not covered, on purpose: benchmark/realmodels (clones external dbt projects, hours of runtime), benchmark/rivals/formal (needs
SQLSolver, VeriEQL and Java builds; its CSVs are a record), benchmark/mutation and benchmark/dialects (run for an hour or more). When a change is intended, regenerate the CSV with the benchmark's own runner and update its README.
"""
import csv, importlib.util, os, sys, tempfile
from importlib.metadata import version

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
# name: (runner, function arguments, committed csv, verdict column)
BENCH = {
    "market23": ("benchmark/market23/run.py", "benchmark/market23/results.csv", "verdict"),
    "documented_extra": ("benchmark/documented_extra/run.py", "benchmark/documented_extra/results.csv", "verdict"),
    "fanout_fresh": ("benchmark/fanout_fresh/run.py", "benchmark/fanout_fresh/results_untuned.csv", "verdict"),
    "fanout_multikey": ("benchmark/fanout_multikey/run.py", "benchmark/fanout_multikey/results_untuned.csv", "verdict"),
    "fresh_set": ("benchmark/fresh_set/run.py", "benchmark/fresh_set/results_current.csv", "verdict"),
    "fresh_set2": ("benchmark/fresh_set2/run.py", "benchmark/fresh_set2/results_current.csv", "verdict"),
    "upstream_fixes": ("benchmark/upstream_fixes/run.py", "benchmark/upstream_fixes/results_current.csv", "verdict"),
    "equiv": ("benchmark/equiv/run_equiv_bench.py", "benchmark/equiv/results_sql.csv", "fixwitness"),
}

def load(path):
    path = os.path.join(ROOT, path)
    sys.path.insert(0, os.path.dirname(path))
    sys.modules.pop("cases_sql", None)   # every benchmark has its own cases_sql.py
    sp = importlib.util.spec_from_file_location("bench_" + os.path.basename(os.path.dirname(path)), path)
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); sys.path.pop(0); return m

def minor(v): return ".".join(v.split(".")[:2])

def main(names):
    bad = []
    for name in names or BENCH:
        runner, committed, col = BENCH[name]
        old = list(csv.DictReader(open(os.path.join(ROOT, committed))))
        rec = {r.get("duckdb", "") for r in old}
        if rec != {version("duckdb")} and {minor(x) for x in rec} != {minor(version("duckdb"))}:
            bad.append(f"{name}: committed CSV was measured with duckdb {sorted(rec)}, installed {version('duckdb')}")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "o.csv"); load(runner).main(out)
            new = {r["id"]: r[col] for r in csv.DictReader(open(out))}
        for r in old:
            if new.get(r["id"]) != r[col]:
                bad.append(f"{name} {r['id']}: committed {r[col]}, now {new.get(r['id'])}")
        extra = set(new) - {r["id"] for r in old}
        if extra: bad.append(f"{name}: cases not in the committed CSV: {sorted(extra)}")
        print(f"{name}: {len(old)} cases compared, duckdb {version('duckdb')}, sqlglot {version('sqlglot')}", flush=True)
    for b in bad: print("NUMBER CHANGED:", b)
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
