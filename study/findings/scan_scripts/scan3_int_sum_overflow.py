import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, polars as pl, pyarrow as pa, pyarrow.compute as pc, duckdb
print("polars int64 sum    ", pl.Series([2**62,2**62],dtype=pl.Int64).sum())
print("pandas int64 sum    ", pd.Series([2**62,2**62],dtype="int64").sum())
print("numpy int64 sum     ", np.array([2**62,2**62],dtype=np.int64).sum())
try: print("pyarrow int64 sum   ", pc.sum(pa.array([2**62,2**62])).as_py())
except Exception as e: print("pyarrow int64 sum   ", type(e).__name__, e)
print("duckdb bigint sum   ", duckdb.sql("select sum(x) from (select 4611686018427387904::bigint x union all select 4611686018427387904::bigint)").fetchall()[0][0])
print("polars cumsum       ", pl.Series([2**62,2**62],dtype=pl.Int64).cum_sum().to_list())
