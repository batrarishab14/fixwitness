import re, subprocess, sys, csv, os
ROOT = "/tmp/work/clones"
REPOS = ["dbt-utils","dbt-expectations","dbt-audit-helper","dbt-date","elementary","dbt-codegen",
         "dbt-external-tables","dbt_github","dbt_salesforce","dbt-unit-testing"]
FIX = re.compile(r"\b(fix|fixes|fixed|bug|regression|incorrect|wrong|revert)\b", re.I)
CLOSE = re.compile(r"\b(fix|fixes|fixed|close|closes|closed|resolve|resolves|resolved)\s*:?\s*#\d+", re.I)
CTRL = re.compile(r"\b(refactor|cleanup|clean up|rename|simplify|style|format|reorgani[sz]e|no functional)\b", re.I)
EXCL = re.compile(r"bump|dependabot|changelog|release v|version", re.I)
SQL = re.compile(r"(^|/)(models|macros)/.*\.sql$")
def git(repo, *a):
    return subprocess.run(["git","-C",os.path.join(ROOT,repo),*a],capture_output=True,text=True,check=True).stdout
used = [h.strip() for h in open("/tmp/work/hashes.txt") if h.strip()]
rows=[]
for repo in REPOS:
    log = git(repo,"log","--first-parent","--since=2023-01-01","--until=2026-11-30","--format=%H%x09%P%x09%cI%x09%s%x09%b%x1e")
    for rec in log.split("\x1e"):
        rec=rec.strip("\n")
        if not rec: continue
        parts=rec.split("\t",4)
        if len(parts)<4: continue
        h,parents,date,subj=parts[0],parts[1],parts[2],parts[3]
        body=parts[4] if len(parts)>4 else ""
        if len(parents.split())!=1: continue
        text=subj+"\n"+body
        if EXCL.search(subj): continue
        files=git(repo,"show","--name-only","--format=",h).split()
        sql=[f for f in files if SQL.search(f)]
        if not (1<=len(sql)<=5): continue
        if not any("integration_tests" not in f for f in sql): continue
        fix = bool(FIX.search(text)) and (bool(CLOSE.search(text)) or subj.startswith("Revert"))
        ctrl = bool(CTRL.search(text)) and not FIX.search(text)
        if fix: s="fix"
        elif ctrl: s="control"
        else: continue
        if any(h.startswith(u) or u.startswith(h[:7]) and len(u)>=7 and h.startswith(u) for u in used) or any(h[:12]==u[:12] for u in used if len(u)>=12):
            continue
        rows.append(dict(repo=repo,commit=h,date=date,stratum=s,sql_files=len(sql),subject=subj.replace("\t"," ")[:150]))
with open("/tmp/work/mine/eligible.csv","w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
from collections import Counter
c=Counter((r["repo"],r["stratum"]) for r in rows)
for repo in REPOS:
    print(f"{repo:22s} fix={c[(repo,'fix')]:4d} control={c[(repo,'control')]:4d}")
