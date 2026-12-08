"""dbt-expectations.test_expression_between rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/51e36d3). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = 'with grouped_expression as (\n    select\n        \n        \n( 1=1 and a >= 0 and a <= 5\n)\n as expression\n    from t\n    \n\n),\nvalidation_errors as (\n\n    select\n        *\n    from\n        grouped_expression\n    where\n        not(expression = true)\n\n)\n\nselect count(*)\nfrom validation_errors'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
