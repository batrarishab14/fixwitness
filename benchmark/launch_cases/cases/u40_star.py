"""dbt-utils.star rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/fbe2167). Public code, not written by us."""
import duckdb
SCHEMA = {'id': 'int', 'i': 'int', 'x': 'int'}
SQL = 'select "i",\n  "x" from t'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
