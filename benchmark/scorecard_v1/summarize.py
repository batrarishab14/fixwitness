"""python summarize.py  -- reads raw/results_*.csv, prints the head-to-head tables (as written labels, and with the 6 disputed labels corrected)."""
import csv, os
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = [("fixwitness", "fixwitness"), ("provensql", "provensql"), ("seg0", "sql-equivalence-guard bias 0.0"), ("seg15", "sql-equivalence-guard bias 0.15")]
def table(corrected):
    print(f"| tool | caught | missed | false alarms | controls clean | could not run (bugs / controls) |\n|---|---|---|---|---|---|")
    for key, name in TOOLS:
        rows = list(csv.DictReader(open(os.path.join(HERE, "raw", f"results_{key}.csv"))))
        lab = lambda r: (r["disputed_label"] if corrected and r["disputed_label"] else r["label"])
        d = [r for r in rows if lab(r) == "different"]; e = [r for r in rows if lab(r) == "equivalent"]
        c = sum(r["status"] == "flagged" for r in d); m = sum(r["status"] == "clean" for r in d)
        fa = sum(r["status"] == "flagged" for r in e); ok = sum(r["status"] == "clean" for r in e)
        print(f"| {name} | {c}/{len(d)} | {m} | {fa}/{len(e)} | {ok} | {sum(r['status']=='could_not_run' for r in d)} / {sum(r['status']=='could_not_run' for r in e)} |")
    print()
print("### Labels as written (maintainer commit message)"); table(False)
print("### With the 6 disputed labels corrected (U26, R01, R04, R06c, R06d, R11b)"); table(True)
print("### Per set, as written")
for s in ("upstream_fixes", "refactor_audit"):
    print(f"**{s}**\n"); print("| tool | caught | false alarms | could not run |\n|---|---|---|---|")
    for key, name in TOOLS:
        rows = [r for r in csv.DictReader(open(os.path.join(HERE, "raw", f"results_{key}.csv"))) if r["set"] == s]
        d = [r for r in rows if r["label"] == "different"]; e = [r for r in rows if r["label"] == "equivalent"]
        print(f"| {name} | {sum(r['status']=='flagged' for r in d)}/{len(d)} | {sum(r['status']=='flagged' for r in e)}/{len(e)} | {sum(r['status']=='could_not_run' for r in rows)} |")
    print()
