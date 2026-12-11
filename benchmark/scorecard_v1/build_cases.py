"""Builds cases.json (scorecard v1) from committed upstream_fixes and the refactor_audit CSV. Run once, then hash."""
import ast, csv, json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
UF = os.path.join(HERE, "..", "upstream_fixes", "cases_rendered.json")
RA_CSV = sys.argv[1]            # refactor-audit/results_untuned.csv (PR 91)
COMMITS = open(sys.argv[3]).read()   # refactor_audit/COMMITS.md (PR 91), for commit links
RA_PY = sys.argv[2]             # refactor_audit/audit.py (PR 91), read only to get the table types
DISPUTED = {  # corrected label, set BEFORE this run from earlier replays (upstream_fixes README, refactor_audit README)
  "UF_U26": "equivalent", "UF_R01": "different", "RA_R04": "different", "RA_R06c": "different", "RA_R06d": "different", "RA_R11b": "different"}
out = []
for c in json.load(open(UF)):
    if c["status"] != "ok": continue
    out.append(dict(id="UF_" + c["id"], set="upstream_fixes", label=c["label"], label_source="maintainer commit message, judged by Claude" if c["label"] == "different" else "maintainer commit message (refactor/cosmetic), judged by Claude",
                    source=c["source"], note=c["note"], tables=c["tables"], old=c["old"], new=c["new"]))
src = open(RA_PY).read()
tree = ast.parse(src)
consts = {}
for n in tree.body:
    if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("T", "T2", "TS", "UQ"):
        consts[n.targets[0].id] = ast.literal_eval(n.value)
tabs = {}
for m in re.finditer(r'^\s*C\("(R\d+)", \w+, "(\w+)", "[^"]+", .*?(?:, (T2|TS|UQ|T|\{"t": \{[^}]*\}\}))(?:, "(?:rows|cols|query|expr)")?.*?tag="?(\w*)"?\)?', src, re.M):
    pass
# simpler and exact: evaluate each C(...) call's tables argument with the AST
for n in ast.walk(tree):
    if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "C":
        a = n.args; rid = a[0].value; tag = ""
        for k in n.keywords:
            if k.arg == "tag": tag = k.value.value
        tb = a[6]
        tabs[rid + tag] = consts[tb.id] if isinstance(tb, ast.Name) else ast.literal_eval(tb)
ra = list(csv.DictReader(open(RA_CSV)))
for r in ra:
    if r["status"] != "checked": continue
    cid = r["id"]
    out.append(dict(id="RA_" + cid, set="refactor_audit", label="equivalent", label_source="maintainer commit subject says refactor/cleanup/simplify",
                    source=re.search(r"\((https://github.com/[^)]*/commit/" + r["sha"] + r"\w*)\)", COMMITS).group(1), note=r["macro"],
                    tables=tabs[cid], old=r["old"], new=r["new"]))
for o in out:
    o["disputed_label"] = DISPUTED.get(o["id"], "")
json.dump(out, open(os.path.join(HERE, "cases.json"), "w"), indent=1, sort_keys=True)
print(len(out), sum(o["label"] == "different" for o in out), sum(o["label"] == "equivalent" for o in out), sum(bool(o["disputed_label"]) for o in out))
