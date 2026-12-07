import polars as pl, numpy as np
print("polars", pl.__version__)
def run(name, f):
    try: r=f(); print("OK   ", name, r)
    except BaseException as e: print("FAIL ", name, type(e).__name__, str(e).splitlines()[0][:150])
base = lambda: pl.DataFrame({"index_1": np.repeat(np.arange(100),10), "index_2": np.repeat(np.arange(100),10)})
def issue():
    df=base(); df=pl.concat([df[0:500],df[500:]]); df=df.filter(df["index_1"]==0)
    df=df.with_columns(index_2=pl.Series(values=[0]*10)); df.set_sorted("index_2"); return df.height
run("issue repro", issue)
def expr():
    df=base(); df=pl.concat([df[0:500],df[500:]]); df=df.filter(pl.col("index_1")==0)
    df=df.with_columns(index_2=pl.Series(values=[0]*10)); df.set_sorted("index_2"); return df.height
run("expr filter", expr)
def simple():
    df=pl.DataFrame({"a":[0,0,0]}).filter(pl.Series([True,True,True])).with_columns(b=pl.Series([0,0,0])); df.set_sorted("b"); return df.height
run("simple series filter", simple)
