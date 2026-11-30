"""What a row-count-and-totals reconciliation sees: run both queries on the sample, compare counts and sums."""
import sys

import duckdb
import sqlglot

def run(path, dialect):
    con = duckdb.connect()
    con.execute("create table tickets as select * from read_csv_auto('tickets.csv')")
    return con.execute(sqlglot.transpile(open(path).read(), read=dialect, write="duckdb")[0]).fetchall()

old = run("sla_snowflake.sql", "snowflake")
new = run(sys.argv[1] if len(sys.argv) > 1 else "sla_databricks.sql", "databricks")
print("rows:          ", len(old), "vs", len(new), "->", "match" if len(old) == len(new) else "DIFFER")
print("total tickets: ", sum(r[1] for r in old), "vs", sum(r[1] for r in new), "->",
      "match" if sum(r[1] for r in old) == sum(r[1] for r in new) else "DIFFER")
print("old:", old)
print("new:", new)
