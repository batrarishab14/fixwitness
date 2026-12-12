"""Writes cases/<id>/{before.py,after.py,meta.json} from spec.py, then FROZEN.sha256. Run once; probe adds labels first."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from spec import CASES
for c in CASES:
    d = os.path.join(ROOT, "cases", c["id"]); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "before.py"), "w").write(c["before"]); open(os.path.join(d, "after.py"), "w").write(c["after"])
    json.dump({"id": c["id"], "row": c["row"], "function": "f", "framework": c["framework"], "kind": c["kind"],
               "label_author": "Claude (same author as the tool); label from tools/probe.py (plain pandas/Polars, no fixwitness code)"},
              open(os.path.join(d, "meta.json"), "w"), indent=1)
print(len(CASES), "cases written")
