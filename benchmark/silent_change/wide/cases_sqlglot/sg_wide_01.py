"""Battery function sg_wide_01 (sqlglot, 20 translations). Written before any run; untuned.

Each row of the output is one fixed translation (the input rows do not change it). A change in the text names the query.
"""
import pandas as pd

SCHEMA = {"k": "str", "x": "float", "y": "int", "s": "str", "d": "date", "ts": "timestamp"}

QUERIES = [
 [
  "postgres",
  "duckdb",
  "SELECT x::INT, y FROM t WHERE k LIKE 'a%'"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT date_trunc('month', d) FROM t"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT DISTINCT ON (k) k, x FROM t ORDER BY k, y DESC"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT x FROM t LIMIT 5 OFFSET 2"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT string_agg(s, ',' ORDER BY y) FROM t GROUP BY k"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT a.k FROM a JOIN b USING (k) WHERE b.y IS NOT NULL"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT x || y FROM t"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT CAST('2024-01-01' AS TIMESTAMPTZ)"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT EXTRACT(EPOCH FROM ts) FROM t"
 ],
 [
  "postgres",
  "duckdb",
  "SELECT x FROM t WHERE y = ANY(ARRAY[1,2])"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT IFF(x > 0, 'p', 'n') FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT DATEADD(day, 3, d) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT TRY_TO_NUMBER(s) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT NVL(x, 0) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT DATEDIFF(day, d1, d2) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT TO_VARCHAR(x) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT ARRAY_AGG(s) WITHIN GROUP (ORDER BY y) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT DIV0(x, y) FROM t"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT x FROM t QUALIFY ROW_NUMBER() OVER (PARTITION BY k ORDER BY y) = 1"
 ],
 [
  "snowflake",
  "bigquery",
  "SELECT TRUNC(x, 2) FROM t"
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
