"""python benchmark/agent_gate_fresh/reliability.py OUT.csv -- reliability: every task of both fresh sets checked in 3 FRESH
processes (subprocess each) with a 180 s hang limit. Records verdict, first 120 chars of reason, seconds; flags tasks where the 3 runs
disagree, hang, or print a traceback."""
import csv, os, subprocess, sys, json, time
from concurrent.futures import ThreadPoolExecutor
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = r'''
import sys, json
from fixwitness import checkedit
d, e, pandas, sch = sys.argv[1:5]
if pandas == "1": r = checkedit.check_edit(e + ":f", before=d + "/old.py", schema=sch, out_dir=None)
else: r = checkedit.check_edit(e, before=d + "/old.sql", schema=d + "/schema.sql", out_dir=None)
print(json.dumps({"status": r["status"], "reason": str(r.get("reason"))[:120], "old": json.dumps(r.get("old_result"), default=str)[:200], "new": json.dumps(r.get("new_result"), default=str)[:200]}))
'''
def jobs():
    for s in ("agent_gate_fresh", "agent_gate_fresh2"):
        for t in sorted(os.listdir(f"{B}/{s}/tasks")):
            d = f"{B}/{s}/tasks/{t}"; pandas = t[1] == "3" and t[0] in "FG" and t[2] == "_" if False else t.startswith(("F3", "G3"))
            e = f"{B}/{s}/edits/{t}/" + ("new.py" if pandas else "new.sql")
            sch = open(d + "/SCHEMA.txt").read().strip().replace(" ", "") if pandas else ""
            for k in range(3): yield (t, k, d, e, int(pandas), sch)
def run(j):
    t, k, d, e, p, sch = j; t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-c", CODE, d, e, str(p), sch], capture_output=True, text=True, timeout=180)
        tb = "Traceback" in r.stderr
        out = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"status": "NOOUTPUT", "reason": r.stderr[-120:], "old": "", "new": ""}
    except subprocess.TimeoutExpired:
        out, tb = {"status": "HANG", "reason": "180s", "old": "", "new": ""}, False
    return dict(task=t, run=k, traceback=tb, secs=round(time.time() - t0, 1), **out)
if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex: rows = list(ex.map(run, jobs()))
    with open(sys.argv[1], "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    by = {}
    for r in rows: by.setdefault(r["task"], []).append(r)
    bad = [t for t, rs in by.items() if len({(r["status"], r["reason"], r["old"], r["new"]) for r in rs}) > 1]
    print("tasks", len(by), "runs", len(rows), "disagree", bad, "hangs", sum(r["status"] == "HANG" for r in rows),
          "tracebacks", sum(r["traceback"] for r in rows), "max secs", max(r["secs"] for r in rows))
