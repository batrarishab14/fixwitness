import csv, json, sys, time, subprocess, tempfile, importlib.util
FW="/home/user/fixwitness/benchmark"
def load(s):
    sp=importlib.util.spec_from_file_location("c_"+s,f"{FW}/{s}/cases_sql.py"); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.CASES
cases=[]
for s in ["market23","documented_extra","fresh_set"]:
    for c in load(s): cases.append(dict(set=s,id=c["id"],label=c["expected"],old=c["old"],new=c["new"],schema=c["schema"]))
for c in json.load(open(f"{FW}/upstream_fixes/cases_rendered.json")):
    if c["status"]=="ok": cases.append(dict(set="upstream_fixes",id=c["id"],label=c["label"],old=c["old"],new=c["new"],schema=c["tables"]))
rows=[]
for c in cases:
    c["bound"]=3; p=tempfile.mktemp(suffix=".json"); json.dump(c,open(p,"w")); t=time.time()
    try:
        o=subprocess.run(["/tmp/rv/v2/bin/python","/tmp/rv/h/veri_one.py",p],capture_output=True,text=True,timeout=60,cwd="/tmp/rv/VeriEQL")
        r=json.loads(o.stdout.strip().splitlines()[-1]) if o.stdout.strip() else {"v":"error","d":"crash "+o.stderr[-80:].replace("\n"," ")}
    except subprocess.TimeoutExpired: r={"v":"timeout","d":""}
    rows.append(dict(set=c["set"],id=c["id"],label=c["label"],verieql=r["v"],verieql_s=round(time.time()-t,2),detail=r["d"])); print(c["set"],c["id"],r["v"],r["d"][:60],flush=True)
with open(sys.argv[1],"w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
