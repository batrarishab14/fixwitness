"""python benchmark/agent_gate100/run_study.py A_DIR B_DIR OUT_CSV  -- 100-task AI-edit study (8 Dec 2026), one run, untuned. ORACLE v2 (after reading first-run disagreements: literal-aware pools, None/NaN equal, row order ignored for pandas); first-run CSV kept as results_first_run.csv.
For each task and each arm (A = agent without the tool, B = agent that ran fixwitness check-edit itself) it records:
  oracle        independent random generator in THIS file (not fixwitness's): old vs new, 500 inputs SQL / 600 pandas, NULL/dup/tie heavy; skips inputs where old errors
  agent_tests   the agent's own pytest file (arm A only)
  sample_diff   row count + sums of numeric columns on one typical 200-row sample (row-count diff baseline)
  check_edit    fixwitness.checkedit.check_edit(new, before=old) verdict SAME / DIFFERS / UNVERIFIED (default settings, seed 1337)
"""
import csv, importlib.util, os, random, subprocess, sys, collections, warnings, json
from concurrent.futures import ProcessPoolExecutor
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from prep import ALL
import duckdb, pandas as pd, numpy as np
from fixwitness import checkedit
PY = sys.executable
TEXT = ["a", "b", "c", "d", "", " x ", "paid", "cancelled", "completed", "returned", "placed", "A@b.com", "a@b.com", "http://x.com/p?q=1", "2024-01-05", "ab", "cd1"]

TEXT += ["https://www.example.com/a/b", "http://x.com", "www.x.com", "x.com/p?id=7&b=2", "ab,cd", "Ab Cd"]
POOLS = {}   # filled per task with literals harvested from the OLD code (oracle v2, see README)

def val(ty, rng, nullp):
    if rng.random() < nullp: return None
    ext = POOLS.get(ty, [])
    if ext and rng.random() < 0.5: return rng.choice(ext)
    if ty == "integer": return rng.choice([0, 1, 2, 3, 5, 7, 10, 100, -1])
    if ty == "double": return rng.choice([0.0, 1.5, 10.0, 10.0, 50.0, 120.0, -3.0, 0.5])
    if ty == "text": return rng.choice(TEXT)
    if ty == "date": return f"2024-0{rng.randint(1,3)}-{rng.randint(1,9):02d}"
    if ty == "timestamp": return f"2024-0{rng.randint(1,2)}-0{rng.randint(1,4)} 0{rng.randint(0,2)}:00:00"
    raise ValueError(ty)

def harvest(old):
    import re as _re
    lits = _re.findall(r"'([^']*)'", old); nums = [int(x) for x in _re.findall(r"(?<![\w.])(\d{1,4})(?![\w.])", old)]
    P = {"text": [l for l in lits if not _re.fullmatch(r"\d{4}-\d\d-\d\d.*", l)], "integer": nums + [n + 1 for n in nums] + [n - 1 for n in nums]}
    dts = [l for l in lits if _re.fullmatch(r"\d{4}-\d\d-\d\d", l)]
    P["date"] = dts + [d[:8] + f"{max(1, int(d[8:10]) - 1):02d}" for d in dts] + [d[:8] + f"{min(28, int(d[8:10]) + 1):02d}" for d in dts]
    P["timestamp"] = [d + " 00:00:00" for d in P["date"]]
    return P

def norm(res):
    return collections.Counter(tuple(None if x is None else (('nan' if x != x else round(x, 6)) if isinstance(x, float) else str(x) if not isinstance(x, (int, str)) else x) for x in r) for r in res)

def sql_run(sql, schema, rows):
    con = duckdb.connect()
    for n, cols in schema.items():
        con.execute(f"create table {n} (" + ", ".join(f"{c} {t}" for c, t in cols.items()) + ")")
        for r in rows[n]: con.execute(f"insert into {n} values ({','.join('?'*len(r))})", r)
    return con.execute(sql).fetchall()

def sql_oracle(old, new, schema):
    POOLS.clear(); POOLS.update(harvest(old))
    rng = random.Random(4242); ok = 0
    for _ in range(500):
        nullp = rng.choice([0.0, 0.2, 0.4])
        rows = {n: [[val(t, rng, nullp) for t in cols.values()] for _ in range(rng.randint(0, rng.choice([2, 4, 8])))] for n, cols in schema.items()}
        try: a = norm(sql_run(old, schema, rows))
        except Exception: continue
        ok += 1
        try: b = norm(sql_run(new, schema, rows))
        except Exception as e: return "different", f"new errors: {str(e)[:100]} on {json.dumps(rows, default=str)[:200]}"
        if a != b: return "different", f"{json.dumps(rows, default=str)[:250]} old={dict(a)} new={dict(b)}"[:500]
    return ("same" if ok else "oracle_no_valid_input"), f"valid inputs {ok}"

def sql_sample(old, new, schema):
    rng = random.Random(7)
    rows = {n: [[val(t, rng, 0.05) for t in cols.values()] for _ in range(200)] for n, cols in schema.items()}
    try: a, b = sql_run(old, schema, rows), sql_run(new, schema, rows)
    except Exception as e: return "different"
    def summ(r):
        return len(r), [round(sum(x[j] for x in r if isinstance(x[j], (int, float)) and not isinstance(x[j], bool) and x[j] == x[j]), 4) for j in range(len(r[0]))] if r else []
    return "same" if summ(a) == summ(b) else "different"

def load(path):
    spec = importlib.util.spec_from_file_location("m" + str(abs(hash(path))), path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m.f

def frame(schema, rng, n, nullp):
    d = {}
    for c, ty in schema.items():
        if ty == "int": d[c] = [rng.choice([0, 1, 2, 3, 5, 7, 10, 100, -1]) for _ in range(n)]
        elif ty == "float": d[c] = [None if rng.random() < nullp else rng.choice([0.0, 1.5, 10.0, 10.0, 50.0, 120.0, -3.0, 0.5]) for _ in range(n)]
        elif ty == "str": d[c] = [None if rng.random() < nullp else rng.choice(TEXT) for _ in range(n)]
        elif ty == "timestamp": d[c] = [None if rng.random() < nullp else f"2024-0{rng.randint(1,2)}-0{rng.randint(1,4)} 0{rng.randint(0,2)}:00:00" for _ in range(n)]
    df = pd.DataFrame(d)
    for c, ty in schema.items():
        if ty == "float": df[c] = df[c].astype("float64")
        if ty == "str": df[c] = df[c].astype("object")
        if ty == "timestamp": df[c] = pd.to_datetime(df[c])
    return df

def rows_of(x):
    x = x.reset_index() if isinstance(x, pd.Series) else x.reset_index(drop=True)
    x = pd.DataFrame(x)
    return list(map(str, x.columns)), collections.Counter(tuple(None if (v is None or v is pd.NaT or (isinstance(v, float) and v != v)) else (round(float(v), 6) if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool) else str(v)) for v in r) for r in x.itertuples(index=False, name=None))

def same(a, b):
    try:
        ca, ra = rows_of(a); cb, rb = rows_of(b)
        return ca == cb and ra == rb
    except Exception: return False

def pd_oracle(fo, fn, schema):
    rng = random.Random(99); ok = 0
    for i in range(600):
        df = frame(schema, rng, rng.choice([0, 1, 3, 6, 10]), [0.0, 0.0, 0.25, 0.5][i % 4])
        try: a = fo(df.copy())
        except Exception: continue
        ok += 1
        try: b = fn(df.copy())
        except Exception as e: return "different", f"new errors {str(e)[:80]} on {df.to_dict('list')}"[:300]
        if not same(a, b): return "different", f"{df.to_dict('list')}"[:300]
    return ("same" if ok else "oracle_no_valid_input"), f"valid inputs {ok}"

def pd_sample(fo, fn, schema):
    df = frame(schema, random.Random(7), 200, 0.0)
    def sig(x):
        if isinstance(x, pd.Series): x = x.reset_index()
        num = x.select_dtypes("number"); return len(x), [round(float(num[c].sum()), 4) for c in num.columns]
    try: return "same" if sig(fo(df.copy())) == sig(fn(df.copy())) else "different"
    except Exception: return "different"

def agent_tests(d):
    r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", d], capture_output=True, text=True, timeout=300)
    return "pass" if r.returncode == 0 else "fail"

def fw(d, t):
    isp = t["id"].startswith("P")
    try:
        if isp: res = checkedit.check_edit(os.path.join(d, "new.py") + ":f", before=os.path.join(d, "old.py"), schema=", ".join(f"{c}={ty}" for c, ty in t["schema"].items()).replace(" ", ""), out_dir=None)
        else: res = checkedit.check_edit(os.path.join(d, "new.sql"), before=os.path.join(d, "old.sql"), schema=os.path.join(d, "schema.sql"), out_dir=None)
        return res["status"], str(res.get("reason", ""))[:200].replace("\n", " ")
    except Exception as e: return "ERROR", str(e)[:200]

def one(args):
    arm, root, tid = args; t = ALL[tid]; d = os.path.join(root, tid); isp = tid.startswith("P")
    row = dict(arm=arm, id=tid, kind="pandas" if isp else "sql", source=t["source"][:80])
    try:
        if isp:
            fo, fn = load(os.path.join(d, "old.py")), load(os.path.join(d, "new.py"))
            o, od = pd_oracle(fo, fn, t["schema"]); s = pd_sample(fo, fn, t["schema"])
        else:
            old = open(os.path.join(d, "old.sql")).read().strip().rstrip(";"); new = open(os.path.join(d, "new.sql")).read().strip().rstrip(";")
            o, od = sql_oracle(old, new, t["schema"]); s = sql_sample(old, new, t["schema"])
    except Exception as e: o, od, s = "harness_error", str(e)[:200], "different"
    row.update(oracle=o, sample_diff=s)
    row["agent_tests"] = agent_tests(d) if arm == "A" else ""
    row["check_edit"], row["check_detail"] = fw(d, t)
    row["oracle_detail"] = od.replace("\n", " ")[:400]
    return row

if __name__ == "__main__":
    A, B, out = sys.argv[1:4]
    jobs = [("A", A, i) for i in sorted(ALL)] + [("B", B, i) for i in sorted(ALL)]
    import multiprocessing as mp
    # one fresh process per edit: the pandas adapter is a process-wide singleton that accumulates literals across calls (see README, 'state leak')
    fresh = os.environ.get('FW_STUDY_REUSE_PROCS') is None
    with ProcessPoolExecutor(6, mp_context=mp.get_context('spawn'), max_tasks_per_child=1 if fresh else None) as ex: rows = list(ex.map(one, jobs))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("wrote", out, len(rows))
