"""dbt-utils.test_accepted_range rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/3da9568). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = "select count(*) as n from (\nwith meet_condition as(\n  select *\n  from t\n),\n\nvalidation_errors as (\n  select *\n  from meet_condition\n  where\n    -- never true, defaults to an empty result set. Exists to ensure any combo of the `or` clauses below succeeds\n    1 = 2\n    -- records with a value >= min_value are permitted. The `not` flips this to find records that don't meet the rule.\n    or not a >= 0\n    -- records with a value <= max_value are permitted. The `not` flips this to find records that don't meet the rule.\n    or not a <= 5\n)\n\nselect *\nfrom validation_errors\n) q"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
