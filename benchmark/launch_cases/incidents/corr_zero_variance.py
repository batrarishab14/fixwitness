"""Public report: duckdb/duckdb#22532 'corr and regr_slope now return NaN instead of NULL for zero-variance inputs in DuckDB 1.5.2'.
Function is a plain pipeline step written from the issue title only."""
import duckdb
SCHEMA = {"g": "str", "x": "float", "y": "float"}

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql("select g, corr(x, y) as c, regr_slope(y, x) as s from t group by g order by g").df()
