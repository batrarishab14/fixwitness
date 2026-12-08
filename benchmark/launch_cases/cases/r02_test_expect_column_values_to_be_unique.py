"""dbt-expectations.test_expect_column_values_to_be_unique rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/4aa1387). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = 'with validation_errors as (\n\n    select\n        a\n    from t\n    where 1=1\n    \n    group by\n        a\n    having count(*) > 1\n\n)\nselect count(*) from validation_errors'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
