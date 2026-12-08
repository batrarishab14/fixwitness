"""dbt-utils.test_expression_is_true rendered SQL (source commit https://github.com/dbt-labs/dbt-utils/commit/c15d55e). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int'}
SQL = 'select count(*) as n from (\nwith meet_condition as (\n    select * from t where 1=1\n)\n\nselect\n    1\nfrom meet_condition\n\nwhere not(a > 0)\n) q'

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
