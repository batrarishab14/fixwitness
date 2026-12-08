"""dbt-expectations.test_expect_compound_columns_to_be_unique rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/9b567fc). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int', 'b': 'int', 'c': 'int'}
SQL = 'select count(*) as n from (\nwith validation_errors as (\n\n    select\n        a,b\n    from t\n    where\n        1=1\n        and not (\n        a is null or \n        b is null\n        \n    )\n    \n    group by\n        a,b\n    having count(*) > 1\n\n)\nselect * from validation_errors\n) q'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
