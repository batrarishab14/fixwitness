import sys
from fixwitness.equiv import driver
from fixwitness.equiv.polars_adapter import PolarsAdapter
import polars; print("polars", polars.__version__)
d="benchmark/polars_adapter/"
for a,ordered in [("sort_nulls",1),("sort_nulls",0),("intdiv",0),("grp",1),("grp",0),("join",0),("uniq",0),("refactor",0),("nullfilter",0),("nan",0),("stability",1),("bigthreshold",0)]:
    ad=PolarsAdapter()
    r=driver.check(ad,d+a+"_a.py:f",d+a+"_b.py:f",ad.infer_schema(ad.load(d+a+"_a.py:f","before")),ordered=bool(ordered))
    cx=r["counterexample"]
    print(a,"ordered" if ordered else "unordered",r["proof"]["verdict"],cx and (cx["rows"],cx["before"],cx["after"]))
