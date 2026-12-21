#!/usr/bin/env python3
"""Write or check SHA-256 digests of generated SQL inputs (no queries executed)."""
import argparse, importlib.util, json, os, platform, subprocess, sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
MAX_INPUTS, SEED = 200, 1337

CONSTRAINT_CASES = [
    {"id": "constraints/PK_DEDUP", "old": "SELECT DISTINCT id, val FROM t", "new": "SELECT id, val FROM t",
     "schema_sql": "CREATE TABLE t (id INTEGER PRIMARY KEY, val INTEGER)"},
    {"id": "constraints/PK_COUNT", "old": "SELECT COUNT(DISTINCT order_id) AS n FROM orders",
     "new": "SELECT COUNT(*) AS n FROM orders",
     "schema_sql": "CREATE TABLE orders (order_id INTEGER PRIMARY KEY, amount INTEGER)"},
    {"id": "constraints/NN_COALESCE", "old": "SELECT id, COALESCE(name, '') AS name FROM u",
     "new": "SELECT id, name FROM u", "schema_sql": "CREATE TABLE u (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"},
    {"id": "constraints/NN_FILTER", "old": "SELECT COUNT(*) AS n FROM ev WHERE amt IS NOT NULL",
     "new": "SELECT COUNT(*) AS n FROM ev", "schema_sql": "CREATE TABLE ev (id INTEGER PRIMARY KEY, amt INTEGER NOT NULL)"},
    {"id": "constraints/UNIQ_EMAIL", "old": "SELECT COUNT(DISTINCT email) AS n FROM users",
     "new": "SELECT COUNT(email) AS n FROM users", "schema_sql": "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE)"},
    {"id": "constraints/UNIQ_NN_JOIN", "old": "SELECT a.k, a.v, b.w FROM a LEFT JOIN b ON a.k = b.k",
     "new": "SELECT a.k, a.v, b.w FROM a INNER JOIN b ON a.k = b.k",
     "schema_sql": "CREATE TABLE a (k INTEGER PRIMARY KEY, v INTEGER NOT NULL); CREATE TABLE b (k INTEGER UNIQUE, w INTEGER)"},
]

def _pkg_ver(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "missing"

def git_commit() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "unknown"
    except OSError:
        return "unknown"

def build_meta() -> dict:
    return {"commit": git_commit(), "duckdb": _pkg_ver("duckdb"), "sqlglot": _pkg_ver("sqlglot"), "python": platform.python_version()}

def _load_module(mod_name: str, path: Path, extra_dir: Path | None = None):
    if extra_dir is not None:
        sys.path.insert(0, str(extra_dir))
    try:
        spec = importlib.util.spec_from_file_location(mod_name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if extra_dir is not None and str(extra_dir) in sys.path:
            sys.path.remove(str(extra_dir))

def load_benchmark_cases() -> tuple[list[dict], list[str]]:
    cbn = _load_module("golden_cbn", ROOT / "scripts" / "check_benchmark_numbers.py")
    cases: list[dict] = []
    skipped: list[str] = []
    for name, (runner_rel, _csv, _col) in cbn.BENCH.items():
        set_dir = ROOT / os.path.dirname(runner_rel)
        cases_py, rendered = set_dir / "cases_sql.py", set_dir / "cases_rendered.json"
        if cases_py.is_file():
            sys.modules.pop("cases_sql", None)
            raw = getattr(_load_module(f"golden_cases_{name}", cases_py, set_dir), "CASES", None)
            if raw is None:
                skipped.append(name)
                continue
            for c in raw:
                cases.append({"id": f"{name}/{c['id']}", "old": c["old"], "new": c["new"], "schema": c["schema"],
                              "old_dialect": c.get("old_dialect"), "new_dialect": c.get("new_dialect"),
                              "ordered": bool(c.get("ordered", False))})
        elif rendered.is_file():
            for c in json.loads(rendered.read_text(encoding="utf-8")):
                if c.get("status") == "ok":
                    cases.append({"id": f"{name}/{c['id']}", "old": c["old"], "new": c["new"], "schema": c["tables"],
                                  "old_dialect": None, "new_dialect": None, "ordered": False})
        else:
            skipped.append(name)
    return cases, skipped

def all_cases() -> tuple[list[dict], list[str]]:
    bench, skipped = load_benchmark_cases()
    return bench + list(CONSTRAINT_CASES), skipped

def digest_inputs(inputs) -> str:
    from fixwitness.sqlequiv import _sha
    return _sha(json.dumps([[i.label, i.tables] for i in inputs], sort_keys=True, default=str))

def case_digests(case: dict, max_inputs: int = MAX_INPUTS, seed: int = SEED) -> dict:
    from fixwitness.sqlequiv import (Input, generate_inputs, harvest_agg_thresholds, harvest_bounds,
                                     harvest_dates, harvest_strings, join_key_classes, parse_schema, sanitize_refs)
    old_dialect, new_dialect = case.get("old_dialect"), case.get("new_dialect")
    if case.get("schema_sql"):
        from fixwitness.constraints import parse_constraints
        schema = parse_schema(case["schema_sql"], case.get("schema_dialect"))
        constraints = parse_constraints(case["schema_sql"], case.get("schema_dialect")) or None
    else:
        schema, constraints = case["schema"], case.get("constraints") or None
    constraints = {t: c for t, c in (constraints or {}).items() if t in schema} or None
    old_sql = sanitize_refs(case["old"], schema, old_dialect)
    new_sql = sanitize_refs(case["new"], schema, new_dialect)
    dl = old_dialect or new_dialect
    keys = join_key_classes(schema, old_sql, new_sql, dialect=dl)
    inputs = generate_inputs(schema, seed, max_inputs, harvest_dates(old_sql, new_sql),
                             harvest_strings(old_sql, new_sql, dialect=dl), keys, None,
                             harvest_bounds(old_sql, new_sql, dialect=dl),
                             harvest_agg_thresholds(old_sql, new_sql, dialect=dl),
                             witness_sqls=(old_sql, new_sql), witness_dialect=dl)
    if constraints:
        from fixwitness.constraints import split_inputs
        inputs, illegal, _repaired = split_inputs(inputs, schema, constraints, Input)
        return {"digest": digest_inputs(inputs), "n_inputs": len(inputs),
                "illegal_digest": digest_inputs([i for i, _why in illegal]), "n_illegal": len(illegal)}
    return {"digest": digest_inputs(inputs), "n_inputs": len(inputs)}

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Write or check SHA-256 digests of generated SQL inputs.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", help="write golden JSON to this path")
    g.add_argument("--check", help="compare current digests with this golden JSON")
    args = p.parse_args(argv)
    cases, skipped = all_cases()
    for name in skipped:
        print(f"skipped {name}: cases not found", file=sys.stderr)
    results = {c["id"]: case_digests(c) for c in cases}
    if args.write:
        out = Path(args.write)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"_meta": build_meta(), **results}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {len(results)} digests to {out}")
        return 0
    if args.check:
        exp = {k: v for k, v in json.loads(Path(args.check).read_text(encoding="utf-8")).items() if k != "_meta"}
        bad = 0
        for k in sorted(set(exp) | set(results)):
            if k not in exp:
                print(f"EXTRA {k}: {results[k]}"); bad += 1
            elif k not in results:
                print(f"MISSING {k}: {exp[k]}"); bad += 1
            elif results[k] != exp[k]:
                print(f"MISMATCH {k}: expected {exp[k]}, got {results[k]}"); bad += 1
        if bad:
            print(f"{bad} mismatch(es) across {len(exp)} golden cases")
            return 1
        print(f"ok: {len(results)} golden cases match")
        return 0
    print(json.dumps({"_meta": build_meta(), **results}, indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    sys.exit(main())
