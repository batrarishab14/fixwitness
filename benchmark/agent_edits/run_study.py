"""python benchmark/agent_edits/run_study.py  -- compares, per agent edit: (1) the agent's own tests, (2) a row-count + column-sum diff
on a neutral sample, (3) fixwitness sql-equiv (200 inputs, seed 1337, default settings, untuned), against (4) an ORACLE label
(independent random generator in this file, 500 inputs, NULL/duplicate heavy; every disagreement reviewed by hand)."""
import csv, os, random, subprocess, sys, collections
import duckdb
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from tasks import TASKS
from fixwitness import sqlequiv
HERE = os.path.dirname(__file__); OUT = os.path.join(HERE, "agent_output")
PY = sys.executable

def mk(con, schema, rows):
    for n, cols in schema.items():
        con.execute(f"create table {n} (" + ", ".join(f"{c} {t}" for c, t in cols.items()) + ")")
        for r in rows[n]: con.execute(f"insert into {n} values ({','.join('?'*len(r))})", r)

def val(ty, rng, nullp, rich):
    if rng.random() < nullp: return None
    if ty == "integer": return rng.choice([0, 1, 2, 3, 5, 80, 90, 100, -1]) if rich else rng.randint(1, 100)
    if ty == "double": return rng.choice([0.0, 1.5, 10.0, 50.0, 120.0]) if rich else round(rng.uniform(1, 500), 2)
    if ty == "text": return rng.choice(["a", "b", "c", "d", "", "paid", "cancelled", "x y"]) if rich else rng.choice(["a", "b", "c", "d", "paid", "cancelled"])
    if ty == "date": return f"2024-01-{rng.randint(1,4):02d}"
    if ty == "timestamp": return f"2024-01-0{rng.randint(1,3)} 0{rng.randint(0,2)}:00:00"
    raise ValueError(ty)

def gen(schema, rng, nrows, nullp, rich):
    return {n: [[val(t, rng, nullp, rich) for t in cols.values()] for _ in range(rng.randint(0, nrows))] for n, cols in schema.items()}

def run(sql, schema, rows):
    con = duckdb.connect(); mk(con, schema, rows)
    return con.execute(sql).fetchall()

def norm(res): return collections.Counter(tuple(None if x is None else (('nan' if x != x else round(x, 6)) if isinstance(x, float) else x) for x in r) for r in res)

def oracle(old, new, schema):
    rng = random.Random(4242)
    for i in range(500):
        rows = gen(schema, rng, rng.choice([2, 4, 8]), rng.choice([0.0, 0.2, 0.4]), True)
        try: a = norm(run(old, schema, rows))
        except Exception as e: continue
        try: b = norm(run(new, schema, rows))
        except Exception as e: return "different", f"new errors: {e}"
        if a != b: return "different", f"{rows} old={dict(a)} new={dict(b)}"[:400]
    return "same", ""

def sample_diff(old, new, schema):
    """row-count + sum of every numeric output column on one 'typical' 200-row sample per table (5% NULLs, no edge-case values)."""
    rng = random.Random(7)
    rows = {n: [[val(t, rng, 0.05, False) for t in cols.values()] for _ in range(200)] for n, cols in schema.items()}
    try:
        a, b = run(old, schema, rows), run(new, schema, rows)
    except Exception as e: return "different", f"error {e}"
    def summ(r):
        sums = []
        for j in range(len(r[0]) if r else 0):
            col = [x[j] for x in r if isinstance(x[j], (int, float)) and not isinstance(x[j], bool)]
            sums.append(round(sum(col), 4) if col else None)
        return len(r), sums
    sa, sb = summ(a), summ(b)
    if not a and not b: return "same", ""
    return ("same", "") if sa == sb or (len(a) == len(b) and not a) else ("different", f"{sa} vs {sb}")

def agent_tests(d):
    r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", d], capture_output=True, text=True)
    return "pass" if r.returncode == 0 else "fail"

def main():
    rows = []
    for t in TASKS:
        d = os.path.join(OUT, t["id"]); old = t["old"]; new = open(os.path.join(d, "new.sql")).read().strip().rstrip(";")
        try:
            r = sqlequiv.check_equivalence(old, new, {n: {c: ("number" if ty == "double" else ty) for c, ty in cols.items()} for n, cols in t["schema"].items()}, None, None, 200, 1337, False); fw, fd = r["verdict"], r.get("detail", "")
        except Exception as e: fw, fd = "error", str(e)
        o, od = oracle(old, new, t["schema"]); s, sd = sample_diff(old, new, t["schema"])
        rows.append(dict(id=t["id"], oracle=o, agent_tests=agent_tests(d), sample_diff=s, fixwitness=fw,
                         oracle_detail=od.replace("\n", " ")[:300], fw_detail=fd.replace("\n", " ")[:200]))
    path = os.path.join(HERE, "results_untuned.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    bad = [r for r in rows if r["oracle"] == "different"]; ok = [r for r in rows if r["oracle"] == "same"]
    print(f"edits {len(rows)}: wrong {len(bad)}, equivalent {len(ok)}")
    for name, flag in [("agent tests fail", lambda r: r["agent_tests"] == "fail"), ("row-count/sum diff", lambda r: r["sample_diff"] == "different"),
                       ("fixwitness", lambda r: r["fixwitness"] == "different")]:
        print(f"{name}: caught {sum(flag(r) for r in bad)}/{len(bad)}, false alarms {sum(flag(r) for r in ok)}/{len(ok)}")
    print("missed by tests AND sample diff:", [r["id"] for r in bad if r["agent_tests"] == "pass" and r["sample_diff"] == "same"],
          "-> fixwitness catches:", [r["id"] for r in bad if r["agent_tests"] == "pass" and r["sample_diff"] == "same" and r["fixwitness"] == "different"])
    for r in rows:
        if (r["oracle"] == "different") != (r["fixwitness"] == "different"): print("FW DISAGREES", r)
main()
