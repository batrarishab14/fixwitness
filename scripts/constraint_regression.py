"""Dev-set regression for declared constraints: every case of a frozen SQL set (cases/<id>/{old,new}.sql + meta.json,
schemas/<name>.sql) is run twice with the same seed and budget, without and with the schema's constraints.

Prints, per case, the verdict both ways and a class:
  caught_legal          mutation, differs on a LEGAL input (a real catch)
  caught_illegal_only   mutation, differs without constraints, only ILLEGAL_INPUT with them (a catch that needed illegal data)
  missed                mutation, equivalent with constraints
  ok                    control, equivalent
  fa_legal              control flagged different on a LEGAL input (a real false alarm)
  fa_illegal_only       control that was flagged without constraints and is ILLEGAL_INPUT with them (no longer a false alarm)
These sets are dev data once a fix is shaped by them: label any number from here "dev-set re-run, tuned".
Usage: python scripts/constraint_regression.py SET_DIR [--out results.csv] [--jobs 4]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path


def run_case(args):
    d, schemas = args
    from fixwitness import sqlequiv
    from fixwitness.constraints import parse_constraints
    meta = json.loads((d / "meta.json").read_text())
    text = (schemas / meta["schema"]).read_text()
    schema = sqlequiv.parse_schema(text)
    cons = parse_constraints(text) or None
    old, new = (d / "old.sql").read_text(), (d / "new.sql").read_text()
    out = {"id": meta["id"], "expected": meta["expected"], "has_constraints": bool(cons)}
    for name, c in (("plain", None), ("constrained", cons)):
        try:
            r = sqlequiv.check_equivalence(old, new, schema, None, None, 200, 1337, False, None, True, c)
            out[name] = r["verdict"]
            out[name + "_inputs"] = r.get("inputs_run", 0)
            ce = r.get("counterexample") or r.get("illegal_counterexample") or {}
            out[name + "_breaks"] = "; ".join(ce.get("breaks", []))
        except Exception as exc:  # a crash is reported, never hidden
            out[name] = f"crash:{type(exc).__name__}"
    mut = meta["expected"] == "different"
    p, c = out["plain"], out["constrained"]
    if mut:
        out["class"] = ("caught_legal" if c == "different" else "caught_illegal_only" if c == "illegal_input" and p == "different"
                        else "missed" if c in ("equivalent",) else "other:" + c)
    else:
        out["class"] = ("ok" if c == "equivalent" else "fa_legal" if c == "different"
                        else "fa_illegal_only" if c == "illegal_input" else "other:" + c)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("set_dir")
    ap.add_argument("--out")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    root = Path(a.set_dir)
    dirs = sorted(p for p in (root / "cases").iterdir() if (p / "meta.json").exists())
    with ProcessPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(run_case, [(d, root / "schemas") for d in dirs]))
    for r in rows:
        print(f"{r['id']:8} {r['expected']:11} plain={r['plain']:13} constrained={r['constrained']:13} {r['class']}")
    from collections import Counter
    cnt = Counter(r["class"] for r in rows)
    mut = [r for r in rows if r["expected"] == "different"]
    print("\nclasses:", dict(cnt))
    print(f"mutations: {len(mut)}; differs without constraints: {sum(r['plain'] == 'different' for r in mut)}; "
          f"caught on legal input: {cnt['caught_legal']}")
    if a.out:
        with open(a.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
            w.writeheader()
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
