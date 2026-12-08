"""feature-engine 0.31.0 (public package) x real pandas bumps, one run untuned. python benchmark/launch_cases/run_pj.py [id]"""
import csv, json, sys, time, importlib.util as u
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from fixwitness.equiv.versiondiff import check_versions
s=u.spec_from_file_location("ub",HERE.parent/"upgrade_bumps"/"run.py"); m=u.module_from_spec(s); s.loader.exec_module(m)
BUMPS=[("P1","2.2.3","2.3.3"),("P2","2.3.3","3.0.5"),("P3","3.0.5","3.1.2")]
only=sys.argv[1:]; rows=[]
for bid,a,b in BUMPS:
    if only and bid not in only: continue
    for case in sorted((HERE/"fe").glob("*.py")):
        t0=time.time()
        try:
            r=check_versions(f"{case}:f",None,f"python=3.12 pandas=={a} feature-engine==1.9.3 numpy<3",f"python=3.12 pandas=={b} feature-engine==1.9.3 numpy<3",stack="pandas",packages=["pandas","feature-engine"])
            cx=r["counterexample"]; res="same" if not cx else m.classify(cx)
            det=json.dumps({k:cx[k] for k in cx if k in("rows","before","after")},default=str)[:700] if cx else ""
        except Exception as e: res,det="error",f"{type(e).__name__}: {str(e)[:250]}"
        rows.append([bid,a,b,case.stem,res,det,round(time.time()-t0,1)]); print(rows[-1],flush=True)
with open(HERE/("results_fe_"+"_".join(only or ["all"])+".csv"),"w",newline="") as fh:
    w=csv.writer(fh); w.writerow(["bump","before","after","case","result","detail","seconds"]); w.writerows(rows)
