"""python benchmark/rivals/summarize.py -- tables from results.csv (rivals) and fixwitness run outputs (fw_<set>.csv in this folder)."""
import csv, os, sys
H = os.path.dirname(os.path.abspath(__file__))
rows = list(csv.DictReader(open(os.path.join(H, "results.csv"))))
fw = {}
for s in ["market23", "documented_extra", "fresh_set"]:
    for r in csv.DictReader(open(os.path.join(H, f"fixwitness_{s}.csv"))): fw[(s, r["id"])] = r["verdict"]
for r in rows: r["fixwitness"] = fw[(r["set"], r["id"])]
tools = [k for k in rows[0] if k not in ("set", "id", "expected", "duckdb", "sqlglot", "reladiff", "sqlmesh", "datacompy")]
def tab(sel, name):
    d = [r for r in rows if sel(r) and r["expected"] == "different"]; e = [r for r in rows if sel(r) and r["expected"] == "equivalent"]
    print(f"\n### {name}: {len(d)} bug cases, {len(e)} controls")
    print("| tool | caught | false alarms | errors |"); print("|---|---|---|---|")
    for t in tools:
        c = sum(r[t] == "different" for r in d); fa = sum(r[t] == "different" for r in e); er = sum(r[t].startswith("error") for r in d + e)
        print(f"| {t} | {c}/{len(d)} | {fa}/{len(e)} | {er} |")
tab(lambda r: True, "ALL 65 cases (3 sets)")
for s in ["market23", "documented_extra", "fresh_set"]: tab(lambda r, s=s: r["set"] == s, s)
print("\n### Cases where tools disagree with the label (per tool)")
for t in tools:
    bad = [f"{r['id']}({'miss' if r['expected']=='different' else 'FA' if r[t]=='different' else 'err'})" for r in rows if (r["expected"] == "different") != (r[t] == "different")]
    print(f"- {t}: {', '.join(bad)}")
