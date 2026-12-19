"""Score a run directory. Rule v1 (run_real.py): any model with role 'edited' that DIFFERS makes the case FAIL.
Rule v2 (written 19 Dec after seeing tuned run 2): only models whose file is one of the commit's changed files count.
Reason: dbt-impact also marks as 'edited' models whose compiled SQL changed for reasons outside the commit (graph-derived models such as
int_all_graph_resources, integration seed changes). v2 verdict: any commit file's model DIFFERS -> FAIL; all commit files' models SAME -> PASS
(a commit file not compared -> NOT_DEFINITE). Usage: score.py RUN_DIR"""
import glob, json, sys, collections
run = sys.argv[1]; c1 = collections.Counter(); c2 = collections.Counter(); rows = []
for f in sorted(glob.glob(f"{run}/D*/result.json")):
    r = json.load(open(f)); c1[r["verdict"]] += 1
    ms = r.get("models") or []
    if r["verdict"] == "NOT_DEFINITE" and not ms: v2 = "NOT_DEFINITE"
    else:
        # model name from file name (dbt model = file stem)
        stems = {p.split("/")[-1][:-4] for p in r["files"].split(";")}
        by = {m["model"]: m["status"] for m in ms}
        sub = {s: by.get(s) for s in stems}
        if any(v == "DIFFERS" for v in sub.values()): v2 = "FAIL"
        elif all(v == "SAME" for v in sub.values()): v2 = "PASS"
        else: v2 = "NOT_DEFINITE"
    c2[v2] += 1; rows.append((r["id"], r["verdict"], v2))
print("rule v1:", dict(c1)); print("rule v2:", dict(c2))
print([x for x in rows if x[1] != "NOT_DEFINITE" or x[2] != "NOT_DEFINITE"])
