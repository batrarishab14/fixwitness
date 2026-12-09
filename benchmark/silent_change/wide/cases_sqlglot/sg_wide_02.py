"""Battery function sg_wide_02 (sqlglot, 20 translations). Written before any run; untuned.

Each row of the output is one fixed translation (the input rows do not change it). A change in the text names the query.
"""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str", "d": "date", "ts": "timestamp"}

QUERIES = [
 [
  "bigquery",
  "duckdb",
  "SELECT SAFE_DIVIDE(x, y) FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT DATE_DIFF(d1, d2, DAY) FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT FORMAT_DATE('%Y-%m', d) FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT IFNULL(s, 'z') FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT STRING_AGG(s, ',') FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT COUNTIF(x > 0) FROM t"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT ARRAY_LENGTH([1, 2, 3])"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT UNNEST([1, 2]) AS v"
 ],
 [
  "bigquery",
  "duckdb",
  "SELECT TIMESTAMP_TRUNC(ts, HOUR) FROM t"
 ],
 [
  "mysql",
  "duckdb",
  "SELECT GROUP_CONCAT(s SEPARATOR ',') FROM t"
 ],
 [
  "mysql",
  "duckdb",
  "SELECT IF(x > 0, 1, 0) FROM t"
 ],
 [
  "mysql",
  "duckdb",
  "SELECT DATE_ADD(d, INTERVAL 1 DAY) FROM t"
 ],
 [
  "mysql",
  "duckdb",
  "SELECT LIMIT_TEST FROM t LIMIT 2, 3"
 ],
 [
  "sqlite",
  "duckdb",
  "SELECT ifnull(x, 0) FROM t"
 ],
 [
  "sqlite",
  "duckdb",
  "SELECT group_concat(s, ',') FROM t"
 ],
 [
  "sqlite",
  "duckdb",
  "SELECT x FROM t WHERE k GLOB 'a*'"
 ],
 [
  "tsql",
  "duckdb",
  "SELECT TOP 5 x FROM t ORDER BY y"
 ],
 [
  "tsql",
  "duckdb",
  "SELECT ISNULL(x, 0) FROM t"
 ],
 [
  "tsql",
  "duckdb",
  "SELECT DATEADD(day, 1, d) FROM t"
 ],
 [
  "oracle",
  "duckdb",
  "SELECT NVL(x, 0) FROM t WHERE ROWNUM <= 5"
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
