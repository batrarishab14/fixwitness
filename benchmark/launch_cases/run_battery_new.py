"""Existing 32-function battery (upgrade_bumps/cases, ours) on the newest real bumps. One run, untuned."""
import csv, json, sys, time, importlib.util as u
from pathlib import Path
HERE = Path(__file__).parent; B = HERE.parent/"upgrade_bumps"
sys.path.insert(0, str(HERE.parents[1]/"src"))
from fixwitness.equiv.versiondiff import check_versions
s=u.spec_from_file_location("ub",B/"run.py"); m=u.module_from_spec(s); s.loader.exec_module(m)
BUMPS=[("N1","pandas","pandas==2.3.3 numpy<3","pandas==3.0.5 numpy<3"),("N2","pandas","pandas==3.0.5 numpy<3","pandas==3.1.2 numpy<3"),
       ("N3","polars","polars==1.30.0","polars==2.0.0"),("N4","polars","polars==2.0.0","polars==2.2.0"),
       ("N5","duckdb","duckdb==1.4.5","duckdb==1.5.6"),("N6","duckdb","duckdb==1.5.6","duckdb==2.0.1")]
only=sys.argv[1:]; rows=[]
for bid,lib,pb,pa in BUMPS:
    if only and bid not in only: continue
    pre={"pandas":"pd_","polars":"pl_","duckdb":"db_"}[lib]
    extra=" pandas==2.3.3 numpy<3" if lib=="duckdb" else ""
    stack="polars" if lib=="polars" else "pandas"; pkgs=["duckdb","pandas"] if lib=="duckdb" else [lib]
    for case in sorted((B/"cases").glob(pre+"*.py")):
        t0=time.time()
        try:
            r=check_versions(f"{case}:f",None,f"python=3.12 {pb}{extra}",f"python=3.12 {pa}{extra}",stack=stack,packages=pkgs)
            cx=r["counterexample"]; res="same" if not cx else m.classify(cx)
            det=json.dumps({k:cx[k] for k in cx if k in("rows","before","after")},default=str)[:700] if cx else ""
        except Exception as e: res,det="error",f"{type(e).__name__}: {str(e)[:250]}"
        rows.append([bid,pb,pa,case.stem,res,det,round(time.time()-t0,1)]); print(rows[-1],flush=True)
with open(HERE/("results_battery_"+"_".join(only or ["all"])+".csv"),"w",newline="") as fh:
    w=csv.writer(fh); w.writerow(["bump","before","after","case","result","detail","seconds"]); w.writerows(rows)
