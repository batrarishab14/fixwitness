"""sqlglot 30.38.0: DuckDB/Snowflake date_diff(unit, a, b) transpiled to SQLite and MySQL
gives different numbers (or drops the unit) from the source dialect.
Run: python repro_sqlglot_datediff_dialects.py   (needs sqlglot, duckdb)"""
import sqlite3, warnings, logging
import duckdb, sqlglot
logging.disable(logging.CRITICAL)
print("sqlglot", sqlglot.__version__, "duckdb", duckdb.__version__)
cases = [("week", "2021-01-01", "2021-03-01"), ("month", "2020-01-31", "2021-01-01"),
         ("month", "2020-01-01", "2020-12-31"), ("year", "2000-12-31", "2021-01-01"),
         ("hour", "2021-01-01 00:00:00", "2021-01-02 00:00:00")]
for unit, a, b in cases:
    typ = "TIMESTAMP" if unit == "hour" else "DATE"
    src = f"SELECT date_diff('{unit}', CAST('{a}' AS {typ}), CAST('{b}' AS {typ}))"
    want = duckdb.execute(src).fetchone()[0]
    sq = sqlglot.transpile(src, read="duckdb", write="sqlite")[0]
    got = sqlite3.connect(":memory:").execute(sq).fetchone()[0]
    my = sqlglot.transpile(src, read="duckdb", write="mysql")[0]
    print(f"{unit:5} {a} -> {b}: duckdb={want}  sqlite={got}{'  MISMATCH' if got != want else ''}")
    print(f"      sqlite sql: {sq}\n      mysql  sql: {my}   (MySQL DATEDIFF returns days)")
