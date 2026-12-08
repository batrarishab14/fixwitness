"""dbt-expectations.test_expect_column_distinct_values_to_be_in_set rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/6b0d84e). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'str'}
SQL = "with all_values as (\n\n    select distinct\n        a as value_field\n\n    from t\n    \n\n),\nset_values as (\n\n    select\n        'a' as value_field\n    union all\n    select\n        'b' as value_field\n    \n    \n\n),\nunique_set_values as (\n\n    select distinct value_field\n    from\n        set_values\n\n),\nvalidation_errors as (\n    -- values from the model that are not in the set\n    select\n        v.value_field\n    from\n        all_values v\n        left outer join\n        unique_set_values s on v.value_field = s.value_field\n    where\n        s.value_field is null\n\n)\n\nselect count(*) as validation_errors\nfrom validation_errors"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
