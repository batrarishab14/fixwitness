import sys, json, pandas as pd
from fixwitness.equiv import pandas_adapter as pa, driver
SCHEMA={"datetime":"timestamp","group":"str","value":"int"}
p="benchmark/pandas_adapter/gh59350.py:resample_sum"
print("pandas", pd.__version__)
for mode in pa.INDEX_MODES[1:]:
    for n in (3,10):
        r=driver.check(pa.PandasAdapter(perturb_after=mode),p,p,SCHEMA,n=n)
        print(mode,"n=",n,r["proof"]["verdict"], r["counterexample"] and (len(r["counterexample"]["rows"]), r["counterexample"]["before"], r["counterexample"]["after"]))
print("--- key column first")
S2={"group":"str","datetime":"timestamp","value":"int"}
for mode in pa.INDEX_MODES[1:]:
    r=driver.check(pa.PandasAdapter(perturb_after=mode),p,p,S2,n=3)
    print(mode,r["proof"]["verdict"], r["counterexample"] and (len(r["counterexample"]["rows"]), r["counterexample"]["before"], r["counterexample"]["after"]))
