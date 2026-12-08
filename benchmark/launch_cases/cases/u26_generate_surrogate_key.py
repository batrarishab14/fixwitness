"""dbt-utils.generate_surrogate_key rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/28d55dd). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = "select md5(cast(coalesce(cast(a as varchar), '_dbt_utils_surrogate_key_null_') as varchar)) as v from t"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
