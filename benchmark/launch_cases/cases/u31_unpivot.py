"""dbt-utils.unpivot rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/4f3d3aa). Public code, not written by us."""
import duckdb
SCHEMA = {'id': 'int', 'X': 'int', 'y': 'int'}
SQL = "select\n        x,\n      cast('id' as varchar) as field_name,\n      cast(id as integer) as value\n    from t\n    union all\n    select\n        x,\n      cast('y' as varchar) as field_name,\n      cast(y as integer) as value\n    from t"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
