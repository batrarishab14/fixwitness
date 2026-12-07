import json,subprocess
names=json.load(open('names.json'))
out=[]
for n in names:
    try:
        r=subprocess.run(["python","fz.py",n],capture_output=True,text=True,timeout=20)
        o=(r.stdout.strip().split("\n") or [""])[-1]
        if r.returncode!=0: o=f"CRASH rc={r.returncode} {r.stderr.strip()[-120:]}"
    except subprocess.TimeoutExpired: o="HANG(20s)"
    out.append((n,o))
json.dump(out,open('fz_out.json','w'))
for n,o in out:
    if o.startswith(("CRASH","HANG","MEMORY")): print(n,"=>",o)
print(len(out))
