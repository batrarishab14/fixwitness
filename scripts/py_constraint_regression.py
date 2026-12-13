"""Dev-set regression for Python SCHEMA constraints on a frozen set laid out like gemini-fresh-O/run2_declared_schema
(cases/<id>/{before,after}.py + meta.json with schema {table: {col: {dtype, not_null, unique, min}}}).

Each case is run twice on the same files and budget: constraints ignored (_use_constraints=False) and honoured.
Classes: caught_legal, caught_illegal_only (FAIL only without constraints), missed, ok, fa_legal, fa_illegal_only, unsure.
Composite uniqueness (meta 'constraints' key) is not expressible in SCHEMA and is left out; those cases are reported as such.
Dev-set re-run, TUNED: label any number from it so.
Usage: PYTHONPATH=src python scripts/py_constraint_regression.py CASES_DIR [--out results.csv]"""
import csv, json, re, shutil, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

KINDS = {"str", "int", "float", "bool", "date", "timestamp", "decimal"}


def build_spec(meta):
    frames = {}
    for t, cols in meta["schema"].items():
        if isinstance(cols, dict) and cols and all((isinstance(v, dict) and "dtype" in v) or v in KINDS for v in cols.values()):
            spec = {}
            for c, v in cols.items():
                if isinstance(v, str):
                    spec[c] = v
                    continue
                kind = v["dtype"] if v["dtype"] in KINDS else "str"
                o = {"kind": kind}
                for k in ("not_null", "unique", "min"):
                    if v.get(k) not in (None, False):
                        o[k] = v[k]
                spec[c] = o if len(o) > 1 else kind
            frames[t] = spec
    if not frames:
        return None
    return next(iter(frames.values())) if len(frames) == 1 else frames


def one(args):
    src, work = args
    from fixwitness.equiv.engine import verify_change
    meta = json.loads((src / "meta.json").read_text())
    d = Path(work) / meta["id"]
    d.mkdir(parents=True)
    spec = build_spec(meta)
    for f in ("before.py", "after.py"):
        text = (src / f).read_text()
        text = re.sub(r"^SCHEMA\s*=.*$", "", text, flags=re.M)
        if spec:
            text += f"\nSCHEMA = {spec!r}\n"
        (d / f).write_text(text)
    fn = meta["function"]
    out = {"id": meta["id"], "expected": meta["expected"], "composite_unique_not_expressed": "constraints" in meta["schema"]}
    for name, use in (("plain", False), ("constrained", True)):
        try:
            r = verify_change(f"{d}/after.py:{fn}", None, f"{d}/before.py:{fn}", None, None, 3, False, None, use)
            out[name] = r.get("verdict")
            out[name + "_status"] = r.get("status")
            out[name + "_caveat"] = bool(r.get("caveat"))
        except Exception as exc:
            out[name] = f"crash:{type(exc).__name__}"
    mut = meta["expected"] != "equivalent"
    p, c = out["plain"], out["constrained"]
    if c == "INCONCLUSIVE":
        out["class"] = "unsure"
    elif mut:   # a PASS carrying a caveat on a mutation is a miss; it needed illegal data to differ
        out["class"] = ("caught_legal" if c == "FAIL" else "caught_illegal_only" if c == "ILLEGAL_INPUT" else "missed_caveat" if c == "PASS" and out.get("constrained_caveat") else "missed" if c == "PASS" else "other:" + str(c))
    else:
        out["class"] = (("ok_caveat" if out.get("constrained_caveat") else "ok") if c == "PASS" else "fa_legal" if c == "FAIL" else "fa_illegal_only" if c == "ILLEGAL_INPUT" else "other:" + str(c))
    return out


if __name__ == "__main__":
    root = Path(sys.argv[1])
    work = tempfile.mkdtemp()
    dirs = sorted(p for p in root.iterdir() if (p / "meta.json").exists())
    with ProcessPoolExecutor(3) as ex:
        rows = list(ex.map(one, [(d, work) for d in dirs]))
    for r in rows:
        print(f"{r['id']:8} {r['expected']:11} plain={r['plain']:13} constrained={r['constrained']:13} {r['class']}")
    from collections import Counter
    print("classes:", dict(Counter(r["class"] for r in rows)))
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r})); w.writeheader(); w.writerows(rows)
    shutil.rmtree(work, ignore_errors=True)
