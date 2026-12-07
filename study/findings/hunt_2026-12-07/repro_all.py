"""Minimal repros for the 2026-12-07 cross-engine hunt. Run: python repro_all.py
Each block prints what the library returns and what a reference (Python, other
engines, or the library's own other kernels) returns. Memory-risky repros (H01)
are guarded by an address-space limit so they fail fast instead of eating RAM."""
import resource, math, warnings
warnings.filterwarnings("ignore")
import pyarrow as pa, pyarrow.compute as pc, pandas as pd, numpy as np, polars as pl, duckdb

def T(label, f):
    try: print(f"{label}: {f()}")
    except BaseException as e: print(f"{label}: EXC {type(e).__name__}: {str(e)[:90]}")

print("versions: pyarrow", pa.__version__, "pandas", pd.__version__, "polars", pl.__version__, "duckdb", duckdb.__version__, "numpy", np.__version__)

print("\n## H01 pyarrow replace_substring with empty pattern (run in subprocess; expect MemoryError/OOM)")
import subprocess, sys
code = ("import resource;resource.setrlimit(resource.RLIMIT_AS,(2<<30,2<<30));import pyarrow as pa,pyarrow.compute as pc\n"
        "print(pc.replace_substring(pa.array(['abc']),'','-').to_pylist())")
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
print("  pyarrow:", (r.stdout.strip() or r.stderr.strip().splitlines()[-1]))
print("  python 'abc'.replace('', '-') =", 'abc'.replace('', '-'), "| polars =", pl.Series(['abc']).str.replace_all('', '-', literal=True).to_list(),
      "| pyarrow replace_substring_regex =", pc.replace_substring_regex(pa.array(['abc']), '', '-').to_pylist())

print("\n## H02 pyarrow utf8_lpad/rpad/center with negative width")
for fn in ("utf8_lpad", "utf8_rpad", "utf8_center"):
    T(f"  {fn}(['a'], -1)", lambda: getattr(pc, fn)(pa.array(["a"]), -1, " ").to_pylist())
print("  python 'a'.ljust(-1) =", repr('a'.ljust(-1)), "| polars pad_start(-1) raises a clear error")

print("\n## H03 pyarrow round() with ndigits <= -309 returns input unchanged")
T("  round([1.5,123.0], -308)", lambda: pc.round(pa.array([1.5, 123.0]), -308).to_pylist())
T("  round([1.5,123.0], -309)", lambda: pc.round(pa.array([1.5, 123.0]), -309).to_pylist())
T("  round([1.5,123.0], -400)", lambda: pc.round(pa.array([1.5, 123.0]), -400).to_pylist())
print("  python round(1.5, -400) =", round(1.5, -400), "| duckdb round(1.5,-400) =", duckdb.sql("select round(1.5::double,-400)").fetchall())

print("\n## H04 pyarrow treats -0.0 and 0.0 as distinct in hashing kernels, equal() says equal")
a = pa.array([0.0, -0.0])
T("  equal(0.0,-0.0)", lambda: pc.equal(a[0], a[1]).as_py())
T("  unique", lambda: pc.unique(a).to_pylist())
T("  is_in(value_set=[0.0])", lambda: pc.is_in(a, value_set=pa.array([0.0])).to_pylist())
T("  group_by sum", lambda: pa.table({"x": a, "v": [1, 2]}).group_by("x").aggregate([("v", "sum")]).to_pylist())
T("  polars unique / group_by", lambda: (pl.Series([0.0, -0.0]).unique().to_list(), pl.DataFrame({"x": [0.0, -0.0], "v": [1, 2]}).group_by("x").agg(pl.col("v").sum()).to_dicts()))
T("  pandas unique / groupby", lambda: (pd.Series([0.0, -0.0]).unique().tolist(), pd.DataFrame({"x": [0.0, -0.0], "v": [1, 2]}).groupby("x").v.sum().to_dict()))
T("  duckdb count(distinct)", lambda: duckdb.sql("select count(distinct x) from (values (0.0::double),(-0.0::double)) v(x)").fetchall())

print("\n## H05 pandas/numpy round(decimals) overflows to inf for large finite floats")
T("  pandas Series([1e308]).round(2)", lambda: pd.Series([1e308]).round(2).tolist())
T("  numpy np.round(1e308, 2)", lambda: float(np.round(np.float64(1e308), 2)))
print("  python round(1e308,2) =", round(1e308, 2), "| polars =", pl.Series([1e308]).round(2).to_list(), "| duckdb =", duckdb.sql("select round(1e308,2)").fetchall())

print("\n## H06 duckdb sign(NaN) returns 0")
print("  duckdb sign('nan'::double) =", duckdb.sql("select sign('nan'::double)").fetchall(), "| polars =", pl.Series([float('nan')]).sign().to_list(), "| pyarrow =", pc.sign(pa.array([float('nan')])).to_pylist(), "| numpy =", np.sign(np.nan))

print("\n## H07 rolling sum/mean: overflow to inf poisons every later window with NaN (pandas and polars)")
x = [1e308, 1e308, -1e308, 1.0, 2.0]
print("  polars rolling_sum(2) =", pl.Series(x).rolling_sum(2).to_list())
print("  pandas rolling(2).sum() =", pd.Series(x).rolling(2).sum().tolist())
print("  duckdb frame sum        =", [r[0] for r in duckdb.sql("select sum(x) over (order by i rows between 1 preceding and current row) from (select unnest([1e308,1e308,-1e308,1.0,2.0]) x, unnest(range(5)) i) order by i").fetchall()])
print("  two-term float sum (numpy)=", [None] + [float(np.float64(x[i-1]) + np.float64(x[i])) for i in range(1, 5)])

print("\n## H08 two-digit year pivot: polars maps %y 69 -> 2069, python/pandas/duckdb -> 1969")
import datetime as dt
print("  python =", dt.datetime.strptime("69-01-01", "%y-%m-%d").date(), "| pandas =", pd.to_datetime(pd.Series(["69-01-01"]), format="%y-%m-%d").dt.date.tolist(),
      "| duckdb =", duckdb.sql("select strptime('69-01-01','%y-%m-%d')::date").fetchall(), "| polars =", pl.Series(["69-01-01"]).str.to_date("%y-%m-%d").to_list())
