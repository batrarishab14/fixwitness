"""Run each frozen case once through the engine API; write results CSV. Usage: PYTHONPATH=src python run.py OUT.csv"""
import csv, glob, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
from fixwitness.equiv.engine import verify_change
rows = []
for p in sorted(glob.glob(os.path.join(HERE, "cases", "*", "meta.json"))):
    m = json.load(open(p)); d = os.path.dirname(p)
    try:
        r = verify_change(f"{d}/after.py:{m['fn']}", None, f"{d}/before.py:{m['fn']}", None, None, 3, False, None)
        st, why = r.get("status", ""), str(r.get("reason") or "")[:150]
    except Exception as e:
        st, why = "ERROR", f"{type(e).__name__}: {e}"[:150]
    rows.append({"id": m["id"], "kind": m["kind"], "label": m["label"], "status": st, "reason": why})
with open(sys.argv[1], "w", newline="") as f:
    w = csv.DictWriter(f, ["id", "kind", "label", "status", "reason"]); w.writeheader(); w.writerows(rows)
