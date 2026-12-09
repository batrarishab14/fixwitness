"""Battery function sg_wide_03 (sqlglot, 5 translations). Written before any run; untuned.

Each row of the output is one fixed translation (the input rows do not change it). A change in the text names the query.
"""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str", "d": "date", "ts": "timestamp"}

QUERIES = [
 [
  "oracle",
  "duckdb",
  "SELECT a.k FROM a, b WHERE a.k = b.k(+)"
 ],
 [
  "spark",
  "duckdb",
  "SELECT date_format(d, 'yyyy-MM') FROM t"
 ],
 [
  "spark",
  "duckdb",
  "SELECT percentile_approx(x, 0.5) FROM t"
 ],
 [
  "duckdb",
  "spark",
  "SELECT list_value(1, 2) FROM t"
 ],
 [
  "duckdb",
  "postgres",
  "SELECT x // 2, x % 3 FROM t"
 ]
]


def f(df):
    import sqlglot
    out = {}
    for i, (read, write, sql) in enumerate(QUERIES):
        try:
            vals = [sqlglot.transpile(sql, read=read, write=write)[0]]
        except Exception as exc:
            vals = ["ERROR " + type(exc).__name__]
        out["c%03d" % i] = vals * len(df)
    return pd.DataFrame(out, index=range(len(df)))
