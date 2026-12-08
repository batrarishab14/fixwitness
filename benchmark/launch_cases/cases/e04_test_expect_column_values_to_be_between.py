"""dbt-expectations.test_expect_column_values_to_be_between rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/f045ee6). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = 'with grouped_expression as (\n\n    select\n        \n        \n\na\n >= 1 and\n\na\n <= 5\n as expression\n    from t\n    \n\n),\nvalidation_errors as (\n\n    select\n        *\n    from\n        grouped_expression\n    where\n        not(expression = true)\n\n)\n\nselect count(*)\nfrom validation_errors'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
