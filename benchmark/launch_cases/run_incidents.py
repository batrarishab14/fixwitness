"""Public-incident reproduction: our functions, written from public issue titles, under the versions the issues name. python benchmark/launch_cases/run_incidents.py"""
import json, sys, importlib.util as u
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]/"src"))
from fixwitness.equiv.versiondiff import check_versions
s=u.spec_from_file_location("ub",HERE.parent/"upgrade_bumps"/"run.py"); m=u.module_from_spec(s); s.loader.exec_module(m)
PD="pandas==2.2.3 numpy<2"
CASES=[("corr_zero_variance","1.5.1","1.5.2"),("str_split_empty","1.0.0","1.1.3"),("str_split_empty","1.1.3","1.2.2"),("str_split_empty","1.2.2","1.5.6")]
for name,a,b in CASES:
    r=check_versions(f"{HERE}/incidents/{name}.py:f",None,f"python=3.11 duckdb=={a} {PD}",f"python=3.11 duckdb=={b} {PD}",stack="pandas",packages=["duckdb","pandas"])
    cx=r["counterexample"]; print(name,a,b,"same" if not cx else m.classify(cx), json.dumps({k:cx[k] for k in cx if k in("rows","before","after")},default=str)[:400] if cx else "",flush=True)
