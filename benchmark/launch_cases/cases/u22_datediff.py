"""dbt-utils.datediff rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/7871a21). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'date', 'b': 'date'}
SQL = "select (datediff('day', a, b) / 7 + case\n            when date_part('dow', (a)::timestamp) <= date_part('dow', (b)::timestamp) then\n                case when a <= b then 0 else -1 end\n            else\n                case when a <= b then 1 else 0 end\n        end) as v from t"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
