"""dbt-utils.get_url_parameter rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/b752214). Public code, not written by us."""
import duckdb
SCHEMA = {'u': 'str'}
SQL = "select nullif(split_part(split_part(u, 'g=', 2), '&', 1),'') as v from t"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
