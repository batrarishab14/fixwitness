"""Public report: duckdb/duckdb#14414 str_split('', '') gives [''] not []. Function written from the issue title only."""
import duckdb
SCHEMA = {"s": "str"}

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql("select s, str_split(s, '') as parts, len(str_split(s, ',')) as n from t order by s").df()
