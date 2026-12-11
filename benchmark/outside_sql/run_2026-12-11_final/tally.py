import csv,json,collections,sys
D=sys.argv[1];rows=list(csv.DictReader(open(f"{D}/cases.csv")));out=[]
for r in rows:
    t=open(f"{D}/{r['id']}/out.txt").read()
    try:j,_=json.JSONDecoder().raw_decode(t.lstrip());s=j["status"];d=j.get("detail","")
    except Exception:s="ERROR";d=t[:200]
    out.append({**r,"status":s,"detail":d.replace("\n"," ").replace("\x1b[4m","").replace("\x1b[0m","")[:200]})
w=csv.DictWriter(open(f"{D}/results_final.csv","w"),fieldnames=list(out[0]));w.writeheader();w.writerows(out)
print(len(out),collections.Counter(o["status"] for o in out))
for k in("plain","templated"):print(k,collections.Counter(o["status"] for o in out if o["stratum"]==k))
print(collections.Counter(o["repo"].split("/")[1]+":"+o["status"] for o in out))
b=collections.Counter()
for o in out:
    d=o["detail"]
    for k,l in[("no table is read","no table read"),("could not read the SQL","parser rejects"),("unknown table alias","struct/alias"),("not found in derived","derived-table column"),("not qualified","unqualified column"),("non-table source","table function"),("failed on every generated input","engine rejected inferred input"),("dialect","dialect gate"),("SELECT *","select-star only")]:
        if k in d:b[(o["status"],l)]+=1;break
    else:b[(o["status"],d[:50])]+=1
print(b.most_common())
