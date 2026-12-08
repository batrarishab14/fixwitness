"""Battery function db_int_division (duckdb). Written before any run; not tuned."""
import duckdb

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    con = duckdb.connect(); con.register("df", df); return con.sql("select y / 2 as a, y % 2 as b, -y / 2 as c from df").df()
