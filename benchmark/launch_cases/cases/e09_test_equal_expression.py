"""dbt-expectations.test_equal_expression rendered SQL (source commit https://github.com/calogica/dbt-expectations/commit/1dd8bd6). Public code, not written by us."""
import duckdb
SCHEMA = {'a': 'int', 'b': 'int', 'c': 'int'}
SQL = "select count(*) as n from (\nwith a as (\n        \n    select\n        'col' as col_1,\n        sum(a) as expression\n    from\n        t\n    group by\n        1\n        \n\n    ),\n    b as (\n        \n    select\n        'col' as col_1,\n        sum(b) as expression\n    from\n        t\n    group by\n        1\n        \n\n    ),\n    final as (\n\n        select\n            coalesce(a.col_1, b.col_1) as col_1,\n            \n            a.expression,\n            b.expression as compare_expression,\n            abs(coalesce(a.expression, 0) - coalesce(b.expression, 0)) as expression_difference,\n            abs(coalesce(a.expression, 0) - coalesce(b.expression, 0))/\n                nullif(a.expression * 1.0, 0) as expression_difference_percent\n        from\n            a\n            full outer join\n            b on\n            a.col_1 = b.col_1 \n            )\n    -- DEBUG:\n    -- select * from final\n    select expression_difference from final\n    where\n        expression_difference > 0.0\n        \n        and expression_difference_percent > 0.5\n) q"

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql(SQL).df()
