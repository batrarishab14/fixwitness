"""Battery function db_string_split (duckdb). Written before any run; not tuned."""
import duckdb

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str"}


def f(df):
    con = duckdb.connect(); con.register("df", df); return con.sql("select split_part(s, '-', 1) as p from df order by p").df()
