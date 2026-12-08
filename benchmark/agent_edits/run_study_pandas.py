"""python benchmark/agent_edits/run_study_pandas.py -- same comparison for 10 pandas edits. Oracle: old vs new on 1500 independent random frames
(NaN/None/duplicates/ties/empty), compared with pandas.testing.assert_frame_equal/assert_series_equal; every flagged difference reviewed by hand."""
import csv, importlib.util, os, random, subprocess, sys, tempfile
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from tasks_pandas import TASKS, SCHEMA
from fixwitness.equiv import driver, pandas_adapter as pa
from fixwitness.equiv.types import compare_tables
HERE = os.path.dirname(__file__); OUT = os.path.join(HERE, "agent_output_pandas")

def load(path):
    spec = importlib.util.spec_from_file_location("m" + str(abs(hash(path))), path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m.f

def frame(rng, n, rich):
    cust = [rng.choice(["a", "b", "c", "x", "", None]) if rich else rng.choice(["a", "b", "c", "x"]) for _ in range(n)]
    amt = [rng.choice([0.0, 1.5, 10.0, 10.0, 50.0, 120.0, -3.0, float("nan")]) if rich else round(rng.uniform(1, 300), 2) for _ in range(n)]
    return pd.DataFrame({"id": [rng.randint(-2, 6) for _ in range(n)], "cust": pd.Series(cust, dtype="object"), "amount": amt})

def same(a, b):
    try:
        (pd.testing.assert_series_equal if isinstance(a, pd.Series) else pd.testing.assert_frame_equal)(a, b, check_exact=False); return True
    except Exception: return False

def oracle(fo, fn):
    rng = random.Random(99)
    for _ in range(1500):
        df = frame(rng, rng.choice([0, 1, 3, 6, 10]), True)
        try: a = fo(df.copy())
        except Exception: continue
        try: b = fn(df.copy())
        except Exception as e: return "different", f"new errors on {df.to_dict('list')}"
        if not same(a, b): return "different", f"{df.to_dict('list')}"[:300]
    return "same", ""

def sig(x):
    if isinstance(x, pd.Series): x = x.reset_index()
    num = x.select_dtypes("number")
    return len(x), [round(float(num[c].sum()), 4) for c in num.columns]

def sample_diff(fo, fn):
    df = frame(random.Random(7), 200, False)
    try: return "same" if sig(fo(df.copy())) == sig(fn(df.copy())) else "different"
    except Exception: return "different"

def main():
    rows = []
    for t in TASKS:
        d = os.path.join(OUT, t["id"]); po, pn = os.path.join(d, "old.py"), os.path.join(d, "new.py")
        fo, fn = load(po), load(pn)
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", d], capture_output=True, text=True)
        try:
            res = driver.check(pa.PandasAdapter(), po + ":f", pn + ":f", SCHEMA, n=3); fw = "equivalent" if res["proof"]["verdict"] == "pass" else "different"
        except Exception as e: fw = "error"
        o, od = oracle(fo, fn)
        rows.append(dict(id=t["id"], oracle=o, agent_tests="pass" if r.returncode == 0 else "fail", sample_diff=sample_diff(fo, fn), fixwitness=fw, oracle_detail=od))
    with open(os.path.join(HERE, "results_pandas_untuned.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    bad = [r for r in rows if r["oracle"] == "different"]; ok = [r for r in rows if r["oracle"] == "same"]
    print(f"pandas edits {len(rows)}: wrong {len(bad)}, equivalent {len(ok)}")
    for name, k, v in [("agent tests fail", "agent_tests", "fail"), ("sample diff", "sample_diff", "different"), ("fixwitness", "fixwitness", "different")]:
        print(f"{name}: caught {sum(r[k]==v for r in bad)}/{len(bad)}, false alarms {sum(r[k]==v for r in ok)}/{len(ok)}")
    for r in rows: print(r)
main()
