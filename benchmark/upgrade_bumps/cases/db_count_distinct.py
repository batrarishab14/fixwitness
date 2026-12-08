"""Battery function db_count_distinct (duckdb). Written before any run; not tuned."""
import duckdb

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    con = duckdb.connect(); con.register("df", df); return con.sql("select k, count(distinct s) as n from df group by k order by k").df()
