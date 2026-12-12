"""Runs the fresh set once: engine API with FILE.py:FUNCTION on both sides. Usage: PYTHONPATH=src python run_fresh.py OUT.csv"""
import csv, glob, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
from fixwitness.equiv.engine import verify_change
rows = []
for p in sorted(glob.glob(os.path.join(HERE, "cases", "*", "meta.json"))):
    m = json.load(open(p)); d = os.path.dirname(p)
    if m["label"].startswith("DROPPED"):
        continue
    f = m["function"]
    try:
        r = verify_change(os.path.join(d, "after.py") + ":" + f, None, os.path.join(d, "before.py") + ":" + f, None, None, 3, False, None)
        st, why = r.get("status", ""), str(r.get("reason") or "")[:160]
    except Exception as e:
        st, why = "ERROR", f"{type(e).__name__}: {e}"[:160]
    rows.append({"id": m["id"], "row": m["row"], "label": m["label"], "status": st, "reason": why}); print(m["id"], m["row"], st, flush=True)
with open(sys.argv[1], "w", newline="") as fh:
    w = csv.DictWriter(fh, ["id", "row", "label", "status", "reason"]); w.writeheader(); w.writerows(rows)
