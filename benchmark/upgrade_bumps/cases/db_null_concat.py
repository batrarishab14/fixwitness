"""Battery function db_null_concat (duckdb). Written before any run; not tuned."""
import duckdb

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    con = duckdb.connect(); con.register("df", df); return con.sql("select k || s as c from df order by c").df()
