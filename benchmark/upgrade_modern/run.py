"""One untuned run of every (bump x wrapper) in BUMPS_FROZEN_v2.csv. numpy<2 is added for pandas<2.2 (pandas 2.0/2.1 break on numpy 2); fixed before the run."""
import csv, subprocess, json, sys
from concurrent.futures import ThreadPoolExecutor
H="/home/user/fixwitness/benchmark/upgrade_modern/"
jobs=[]
for r in csv.DictReader(open(H+"BUMPS_FROZEN_v2.csv")):
    for w in r["wrappers"].split(";"):
        jobs.append((r,w))
def run(j):
    r,w=j
    cmd=["/tmp/v/bin/fixwitness","upgrade",r["lib"],f"{H}wrappers/{w}.py:f","--from",r["old"],"--to",r["new"],"--python",r["python"],"--json"]
    if w.startswith("pl_") or w=="pd_clean_names": cmd+=["--with","pyjanitor==0.32.87"]
    if r["lib"]=="pandas" and r["old"] < "2.2": cmd+=["--with","numpy<2"]
    try:
        c=subprocess.run(cmd,capture_output=True,text=True,timeout=1200)
        try: d=json.loads(c.stdout); v=d.get("verdict"); det=str(d.get("detail",""))[:300]; ce=json.dumps(d.get("counterexample"))[:800]
        except Exception: v="nojson"; det=(c.stdout+c.stderr)[-300:]; ce=""
        return [r["bump"],r["lib"],r["old"],r["new"],r["label"],w,c.returncode,v,det.replace("\n"," "),ce]
    except Exception as e:
        return [r["bump"],r["lib"],r["old"],r["new"],r["label"],w,"","TIMEOUT",str(e),""]
with ThreadPoolExecutor(1) as ex: res=list(ex.map(run,jobs))
w=csv.writer(open(H+"results_untuned_run2.csv","w",newline=""));w.writerow("bump,lib,old,new,label,wrapper,rc,verdict,detail,counterexample".split(","));w.writerows(res)
