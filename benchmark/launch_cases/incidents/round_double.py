"""Public report: duckdb/duckdb#29761 'double rounding between 1.5.6 and 2.0.1'. Plain pipeline step (price rounding), written from the title only."""
import duckdb
SCHEMA = {"id": "int", "price": "float"}

def f(df):
    con = duckdb.connect(); con.register("t", df)
    return con.sql("select id, round(price, 2) as p2 from t").df()
