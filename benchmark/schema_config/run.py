"""python benchmark/schema_config/run.py -- verdict per case from fixwitness.schemadiff."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from fixwitness import schemadiff
from cases import CASES

bad = 0
for c in CASES:
    f = schemadiff.diff_manifests(c["old"], c["new"]); v = schemadiff.verdict(f)
    print(c["id"], c["expected"], v, "|", "; ".join(x.kind for x in f))
    bad += v != c["expected"]
dif = [c for c in CASES if c["expected"] == "different"]
print(f"caught {sum(schemadiff.verdict(schemadiff.diff_manifests(c['old'], c['new']))=='different' for c in dif)}/{len(dif)}  "
      f"wrong {bad}/{len(CASES)}")
