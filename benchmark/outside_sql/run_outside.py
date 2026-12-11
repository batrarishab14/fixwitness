import csv,subprocess,json,sys,re,os
D="/tmp/cases";rows=list(csv.DictReader(open(f"{D}/cases.csv")));out=[]
for r in rows:
    c=r["id"];cmd=["fixwitness","verify",f"{D}/{c}/old.sql",f"{D}/{c}/new.sql","--seed","0","--json","--emit-repro",f"{D}/{c}/repro.sql"]
    if r["dialect"]: cmd+=["--dialect",r["dialect"]]
    try:
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=300);txt=p.stdout+p.stderr;rc=p.returncode
    except subprocess.TimeoutExpired: txt="TIMEOUT";rc=-9
    m=re.search(r'"verdict":\s*"([A-Z_]+)"',txt);v=m.group(1) if m else ("TIMEOUT" if rc==-9 else "ERROR")
    open(f"{D}/{c}/out.txt","w").write(txt)
    out.append({**r,"verdict":v,"rc":rc,"note":txt.strip().replace("\n"," ")[:160]})
    print(c,v,flush=True)
w=csv.DictWriter(open(f"{D}/results.csv","w"),fieldnames=list(out[0]));w.writeheader();w.writerows(out)
