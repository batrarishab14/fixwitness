"""Independent label oracle: runs before/after on random plain pandas/Polars frames (nulls, ties, boundary dates), NO fixwitness code.
A mutation with no difference in 600 trials is DROPPED, a control with a difference is DROPPED. Usage: python tools/probe.py [--write]"""
import datetime as dt, importlib.util, json, math, os, sys
import numpy as np, pandas as pd, polars as pl
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
rng = np.random.default_rng(11)
AS_OF = dt.date(2024, 6, 30)
BOUNDS = [dt.date(2024, 3, 31), dt.date(2024, 4, 1), dt.date(2024, 4, 2), dt.date(2023, 12, 30), dt.date(2023, 12, 31), dt.date(2024, 1, 1),
          dt.date(2024, 6, 16), dt.date(2024, 6, 23), dt.date(2024, 6, 22), dt.date(2024, 2, 29), dt.date(2024, 3, 1), dt.date(2024, 3, 2), dt.date(2024, 2, 29)]
def nanf(n, lo, hi, p=.2):
    v = rng.uniform(lo, hi, n).round(1); return [None if rng.random() < p else float(x) for x in v]
def rows(kind, n):
    if kind == "events_asof":
        return {"event_date": [None if rng.random() < .1 else BOUNDS[int(rng.integers(0, len(BOUNDS)))] for _ in range(n)], "v": list(rng.integers(0, 5, n).astype(int))}
    if kind == "orders": return {"price": nanf(n, 0, 20), "k": list(rng.integers(0, 3, n).astype(int))}
    if kind == "scores": return {"team_id": list(rng.integers(1, 4, n).astype(int)), "pts": [None if rng.random() < .2 else int(x) for x in rng.integers(8, 13, n)]}
    if kind == "two_frames": return {"team_id": list(rng.integers(1, 4, n).astype(int)), "pts": [int(x) for x in rng.integers(0, 6, n)]}
def load(path):
    spec = importlib.util.spec_from_file_location("m_" + str(abs(hash(path))), path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m.f
def mk(fw, d):
    if fw == "pandas":
        df = pd.DataFrame(d)
        if "event_date" in df.columns: df["event_date"] = pd.to_datetime(df["event_date"])
        return df
    return pl.DataFrame(d, strict=False)
def norm(x):
    if isinstance(x, pl.DataFrame): x = x.to_pandas()
    if isinstance(x, pd.Series): x = x.to_frame()
    cols = list(x.columns)
    rws = [tuple(None if (v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT) else (round(v, 9) if isinstance(v, float) else v) for v in r) for r in x.astype(object).itertuples(index=False)]
    return cols, sorted(rws, key=repr)
def run(fn, args):
    try: return norm(fn(*args))
    except Exception as e: return ("ERR", type(e).__name__)
def diff_any(c, before, after, trials=600):
    for _ in range(trials):
        n = int(rng.integers(0, 7)); fw = c["framework"]; kind = c["kind"]
        a = [mk(fw, rows(kind, n))]
        if kind == "events_asof": a.append(AS_OF)
        if kind == "two_frames": a.append(mk(fw, rows(kind, int(rng.integers(0, 6)))))
        if kind == "orders" and rng.random() < .5 and "discount" not in a[0].columns:
            pass
        ra, rb = run(before, a), run(after, a)
        if ra != rb: return True
        if kind == "orders":  # with an explicit discount column too
            d = rows(kind, n); d["discount"] = nanf(n, 0, 1); a2 = [mk(fw, d)]
            if run(before, a2) != run(after, a2): return True
    return False
sys.path.insert(0, HERE)
from spec import CASES
out = {}
for c in CASES:
    d = os.path.join(ROOT, "cases", c["id"])
    differs = diff_any(c, load(d + "/before.py"), load(d + "/after.py"))
    if c["row"] == "mutation": lab = "DIVERGENT_EXPECTED" if differs else "DROPPED_NO_DIFFERENCE"
    else: lab = "EQUIVALENT" if not differs else "DROPPED_CONTROL_DIFFERS"
    out[c["id"]] = lab; print(c["id"], c["row"], lab, flush=True)
if "--write" in sys.argv:
    for k, lab in out.items():
        p = os.path.join(ROOT, "cases", k, "meta.json"); m = json.load(open(p)); m["label"] = lab; json.dump(m, open(p, "w"), indent=1)
