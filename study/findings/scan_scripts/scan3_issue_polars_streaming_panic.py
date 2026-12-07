import polars as pl, traceback
print("polars", pl.__version__)
cases = {
 "issue repro": lambda: pl.LazyFrame({"x":[1,2]}).group_by((pl.col.x>1).cum_sum()).agg().collect(engine="streaming"),
 "in-memory same": lambda: pl.LazyFrame({"x":[1,2]}).group_by((pl.col.x>1).cum_sum()).agg().collect(engine="in-memory"),
 "no agg, key expr": lambda: pl.LazyFrame({"x":[1,2]}).group_by(pl.col.x).agg().collect(engine="streaming"),
 "agg sum, key expr": lambda: pl.LazyFrame({"x":[1,2]}).group_by((pl.col.x>1).cum_sum()).agg(pl.col.x.sum()).collect(engine="streaming"),
}
for k,f in cases.items():
    try: print("OK   ", k, f().sort(by=f().columns[0]).to_dicts() if False else f().height)
    except BaseException as e: print("FAIL ", k, type(e).__name__, str(e).splitlines()[0][:150])
