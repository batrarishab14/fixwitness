"""dbt-utils.test_at_least_one rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/5b36260). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = 'select count(*) as n from (\nselect *\nfrom (\n    with pruned_rows as (\n      select\n        a\n      from t\n      where a is not null\n      limit 1\n    )\n    select\n        \n        \n      \n      count(a) as filler_column\n\n    from pruned_rows\n\n    \n\n    having count(a) = 0\n\n) validation_errors\n) q'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
