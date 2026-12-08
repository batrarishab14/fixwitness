"""From the TITLE only of duckdb/duckdb#29811 'ROUND(DOUBLE, INTEGER) loses exact halfway values when the scaled product reaches 2^52'. Our own repro."""
import duckdb
SCHEMA = {"x": "float"}

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql("select x, round(x, 2) as r2, round(x, 0) as r0, round(x, 1) as r1 from t").df()
