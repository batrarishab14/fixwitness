"""Retry of the 8 rows (M15, M16) that failed to BUILD an environment in run 2 (stale env cache dir from invalid run 1). Fresh FIXWITNESS_ENV_DIR; nothing else changed."""
import csv, subprocess, json, os
H="/home/user/fixwitness/benchmark/upgrade_modern/"
env=dict(os.environ,FIXWITNESS_ENV_DIR="/tmp/envs_retry")
out=[]
for r in csv.DictReader(open(H+"BUMPS_FROZEN_v2.csv")):
    if r["bump"] not in("M15","M16"): continue
    for w in r["wrappers"].split(";"):
        c=subprocess.run(["/tmp/v/bin/fixwitness","upgrade","polars",f"{H}wrappers/{w}.py:f","--from",r["old"],"--to",r["new"],"--python","3.12","--with","pyjanitor==0.32.87","--json"],capture_output=True,text=True,env=env,timeout=1200)
        try: d=json.loads(c.stdout)
        except Exception: d={"verdict":"nojson","detail":(c.stdout+c.stderr)[-300:]}
        out.append([r["bump"],r["old"],r["new"],r["label"],w,d.get("verdict"),str(d.get("detail"))[:200].replace("\n"," "),json.dumps(d.get("counterexample"))[:600]])
        print(out[-1][:7],flush=True)
csv.writer(open(H+"results_retry_m15_m16.csv","w",newline="")).writerows([["bump","old","new","label","wrapper","verdict","detail","counterexample"]]+out)
