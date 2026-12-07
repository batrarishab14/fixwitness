import csv, json, os, sys, time, subprocess, tempfile, importlib.util, re
FW="/home/user/fixwitness/benchmark"
def load(s):
    sp=importlib.util.spec_from_file_location("c_"+s,f"{FW}/{s}/cases_sql.py"); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.CASES
cases=[]
for s in ["market23","documented_extra","fresh_set"]:
    for c in load(s): cases.append(dict(set=s,id=c["id"],label=c["expected"],old=c["old"],new=c["new"],schema=c["schema"]))
for c in json.load(open(f"{FW}/upstream_fixes/cases_rendered.json")):
    if c["status"]=="ok": cases.append(dict(set="upstream_fixes",id=c["id"],label=c["label"],old=c["old"],new=c["new"],schema=c["tables"]))
T={"integer":"INT","number":"DOUBLE","text":"VARCHAR(100)","date":"DATE"}
env=dict(os.environ,LD_LIBRARY_PATH="/tmp/rv/SQLSolver/lib")
rows=[]
for c in cases:
    d=tempfile.mkdtemp()
    one=lambda s: re.sub(r"\s+"," ",s).strip()
    open(d+"/a","w").write(one(c["old"])+"\n"); open(d+"/b","w").write(one(c["new"])+"\n")
    open(d+"/s","w").write("\n".join(f"CREATE TABLE {t} ( "+", ".join(f"{k} {T[v]}" for k,v in cols.items())+" );" for t,cols in c["schema"].items())+"\n")
    t=time.time()
    try:
        p=subprocess.run(["java","-jar","/tmp/rv/SQLSolver/build/libs/sqlsolver-v1.1.0.jar",f"-sql1={d}/a",f"-sql2={d}/b",f"-schema={d}/s","-print"],capture_output=True,text=True,timeout=90,env=env)
        out=[l for l in p.stdout.splitlines() if l.strip() and "Picked" not in l]
        m=re.findall(r"^\[(\w+)\]",p.stdout,re.M)
        verdict=m[0] if m else "ERROR"
        det=(out[-1] if out else p.stderr.strip().splitlines()[-1:] and p.stderr.strip().splitlines()[-1])[:110]
    except subprocess.TimeoutExpired: verdict,det="TIMEOUT",""
    rows.append(dict(set=c["set"],id=c["id"],label=c["label"],sqlsolver=verdict,sqlsolver_s=round(time.time()-t,2),detail=det)); print(rows[-1]["set"],c["id"],verdict,flush=True)
with open(sys.argv[1],"w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
