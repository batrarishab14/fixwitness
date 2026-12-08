import csv, collections, statistics, sys
def rd(p): return {(r["set"],r["id"]):r for r in csv.DictReader(open(p))}
F=rd("/tmp/rv/formal.csv"); S=rd("/tmp/rv/ss.csv"); V=rd("/tmp/rv/veri.csv")
fw={}
for s in ["market23","documented_extra","fresh_set","upstream_fixes"]:
    for r in csv.DictReader(open(f"/tmp/rv/fw_{s}.csv")):
        fw[(s,r["id"])]=r
def norm_ss(v): return {"EQ":"equivalent"}.get(v,"unknown" if v in("NEQ","UNKNOWN","TIMEOUT") else "error")
tools={}
for k,r in F.items():
    for t in ["provensql_nocat","provensql_cat","guard_bias0","guard_bias0.3"]:
        tools.setdefault(t,{})[k]=(r[t],float(r[t+"_s"]))
for k,r in S.items(): tools.setdefault("sqlsolver",{})[k]=(norm_ss(r["sqlsolver"]),float(r["sqlsolver_s"]))
for k,r in V.items(): tools.setdefault("verieql_b3",{})[k]=(r["verieql"],float(r["verieql_s"]))
for k,r in fw.items():
    v=r.get("verdict") or r.get("fixwitness") or ""
    tools.setdefault("fixwitness",{})[k]=({"different":"different","equivalent":"equivalent"}.get(v,"error" if v=="error" else "unknown"),0)
lab={k:r["label"] for k,r in F.items()}
groups={"all_106":None,"65_sql":("market23","documented_extra","fresh_set"),"upstream_fixes":("upstream_fixes",)}
print("| tool | set | caught | false alarms | abstained/unknown | errors/timeouts | median s |")
print("|---|---|---|---|---|---|---|")
for g,ss in groups.items():
    for t,d in tools.items():
        ks=[k for k in lab if (ss is None or k[0] in ss) and k in d]
        bug=[k for k in ks if lab[k]=="different"]; ctl=[k for k in ks if lab[k]=="equivalent"]
        caught=sum(d[k][0]=="different" for k in bug); fa=sum(d[k][0]=="different" for k in ctl)
        unk=sum(d[k][0]=="unknown" for k in ks); err=sum(d[k][0] in("error","timeout") for k in ks)
        wrongeq=sum(d[k][0]=="equivalent" for k in bug)
        med=statistics.median([d[k][1] for k in ks]) if ks else 0
        print(f"| {t} | {g} | {caught}/{len(bug)} | {fa}/{len(ctl)} | {unk} | {err} | {med:.2f} |  proved-equiv-on-bug={wrongeq}")
