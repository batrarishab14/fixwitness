"""Dev-set runner for declared pandas/Polars constraints: reads cases/<id>/{before.py,after.py,meta.json} and runs each pair
as FILE.py:function twice with the same inputs setting, once with only `col=kind` (plain) and once with the declared schema.

meta.json: {"id", "role", "function", "schema": {frame: {"columns": {col: {dtype, not_null, unique, min}}, "unique_together": [...],
"min_rows": n}}, "expected": "equivalent" | "different", "framework": "pandas" | "polars" | "pandas->polars"}. Cases whose meta.json
does not parse are listed as unreadable, never dropped silently.

Classes (same names as scripts/constraint_regression.py):
  caught_legal          mutation, FAIL with the declared schema (a catch on legal input)
  caught_illegal_only   mutation, FAIL plain, PASS-with-caveat / ILLEGAL_INPUT declared (needed illegal data)
  missed                mutation, PASS declared and plain
  ok / ok_caveat        control, PASS (ok_caveat: PASS that carries a caveat)
  fa_legal              control, FAIL declared (a real false alarm)
  fa_illegal_only       control, ILLEGAL_INPUT declared
Sets shape the fix once re-run: label numbers "dev-set re-run, tuned".
Usage: python scripts/declared_py_regression.py SET_DIR [--out results.csv]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


def plain_schema(decl: dict) -> str:
    kinds = {}
    for f in decl.values():
        for c, d in f["columns"].items():
            kinds[c] = d["dtype"]
    return ",".join(f"{c}={k}" for c, k in kinds.items())


def run_case(d: Path) -> dict:
    from fixwitness.equiv.engine import EquivError, verify_change
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    out = {"id": meta["id"], "expected": meta["expected"]}
    fn = meta["function"]
    for name, schema in (("plain", plain_schema(meta["schema"])), ("declared", meta["schema"])):
        try:
            r = verify_change(f"{d}/after.py:{fn}", None, f"{d}/before.py:{fn}", schema, None, 3, False, None)
            out[name] = r["verdict"] + (":" + r["status"] if r["verdict"] == "INCONCLUSIVE" else "")
            out[name + "_caveat"] = bool(r.get("caveat"))
            ce = r.get("counterexample") or r.get("illegal_counterexample") or {}
            out[name + "_breaks"] = "; ".join(ce.get("breaks", []))
        except EquivError as exc:
            out[name] = f"error:{exc}"[:120]
        except Exception as exc:  # a crash is reported, never hidden
            out[name] = f"crash:{type(exc).__name__}"
    p, c = out.get("plain", ""), out.get("declared", "")
    if meta["expected"] == "different":
        out["class"] = ("caught_legal" if c == "FAIL" else "caught_illegal_only" if p == "FAIL" and (out.get("declared_caveat") or "ILLEGAL" in c)
                        else "missed" if c == "PASS" else "other:" + c)
    else:
        out["class"] = (("ok_caveat" if out.get("declared_caveat") else "ok") if c == "PASS" else "fa_legal" if c == "FAIL"
                        else "fa_illegal_only" if "ILLEGAL" in c else "other:" + c)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("set_dir")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows, unreadable = [], []
    for d in sorted(p for p in (Path(a.set_dir) / "cases").iterdir() if p.is_dir()):
        try:
            rows.append(run_case(d))
        except Exception as exc:
            unreadable.append(f"{d.name}: {type(exc).__name__}: {exc}")
        else:
            r = rows[-1]
            print(f"{r['id']:10} {r['expected']:11} plain={r.get('plain',''):14} declared={r.get('declared',''):14} {r['class']}", flush=True)
    if a.out:
        fields = ["id", "expected", "plain", "declared", "declared_caveat", "declared_breaks", "class"]
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    classes: dict = {}
    for r in rows:
        classes[r["class"]] = classes.get(r["class"], 0) + 1
    print("classes:", classes)
    for u in unreadable:
        print("unreadable:", u)
    return 0


if __name__ == "__main__":
    sys.exit(main())
