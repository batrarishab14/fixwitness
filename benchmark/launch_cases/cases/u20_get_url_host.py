"""dbt-utils.get_url_host rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/296de1f). Public code, not written by us."""
import duckdb
SCHEMA = {'u': 'str'}
SQL = "select try_cast(split_part(split_part(replace(replace(replace(u, 'android-app://', ''), 'http://', ''), 'https://', ''), '/', 1), '?', 1) as varchar) as v from t"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
