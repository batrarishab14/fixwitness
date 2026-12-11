import subprocess, os, csv, sys
REPOS=[("mozilla/bigquery-etl","bigquery-etl","bigquery"),("PostHog/posthog","posthog","clickhouse"),("supabase/supabase","supabase","postgres"),("discourse/discourse","discourse","postgres"),("cockroachdb/cockroach","cockroach","postgres"),("apache/doris","doris","mysql"),("StarRocks/starrocks","starrocks","mysql"),("vitessio/vitess","vitess","mysql"),("dbt-labs/dbt-core","dbt-core",""),("metabase/metabase","metabase","postgres")]
R="/tmp/repos"; OUT=sys.argv[1]
def g(repo,*a):
    return subprocess.run(["git","-C",f"{R}/{repo}",*a],capture_output=True,text=True).stdout
cands={}
for full,d,dia in REPOS:
    out=g(d,"log","--since=2025-01-01","--until=2025-12-10T23:59:59","--no-merges","--no-renames","--format=@@%H","--name-status")
    lst=[];cur=None
    for ln in out.splitlines():
        if ln.startswith("@@"): cur=[ln[2:],[]];lst.append(cur)
        elif ln.strip() and cur: cur[1].append(ln.split("\t"))
    ok=[]
    for h,ch in lst:
        if len(ch)==1 and ch[0][0]=="M" and ch[0][1].endswith(".sql"): ok.append((h,ch[0][1]))
    cands[d]=ok
rows=[];i=0
while len(rows)<50 and any(cands[d] for _,d,_ in REPOS):
    for full,d,dia in REPOS:
        while cands[d] and len(rows)<50:
            h,p=cands[d].pop(0)
            old=g(d,"show",f"{h}^:{p}"); new=g(d,"show",f"{h}:{p}")
            if old.strip() and new.strip() and old!=new and not any(t in old+new for t in ("{{","{%")):
                i+=1;cid=f"S{i:02d}";os.makedirs(f"{OUT}/{cid}",exist_ok=True)
                open(f"{OUT}/{cid}/old.sql","w").write(old);open(f"{OUT}/{cid}/new.sql","w").write(new)
                rows.append((cid,full,h,p,dia,"templated" if ("{{" in old+new or "{%" in old+new) else "plain"));break
w=csv.writer(open(f"{OUT}/cases.csv","w"));w.writerow("id repo commit path dialect stratum".split());w.writerows(rows)
print(len(rows))
