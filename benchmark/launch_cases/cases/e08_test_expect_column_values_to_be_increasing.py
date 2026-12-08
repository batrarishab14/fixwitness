"""dbt-expectations.test_expect_column_values_to_be_increasing rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/36e0f65). Public code, not written by us."""
import duckdb
SCHEMA = {'g': 'str', 'a': 'int'}
SQL = 'select count(*) as n from (\nwith all_values as (\n\n    select\n        a as sort_column,g,\n        a as value_field\n    from t\n    \n\n),\nadd_lag_values as (\n\n    select\n        sort_column,g,\n        value_field,\n        lag(value_field) over(partition by g order by sort_column) as value_field_lag\n    from\n        all_values\n\n),\nvalidation_errors as (\n    select\n        *\n    from\n        add_lag_values\n    where\n        value_field_lag is not null\n        and\n        not (value_field > value_field_lag)\n\n)\nselect *\nfrom validation_errors\n) q'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
