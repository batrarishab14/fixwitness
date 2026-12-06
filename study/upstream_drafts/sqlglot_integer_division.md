# DRAFT, not filed. Check existing issues first (related: tobymao/sqlglot PR 8532). AI-assisted; owner reviewed before filing.

**Title:** Transpiling integer division from postgres/tsql/sqlite to duckdb returns a non-integer result

**Versions:** sqlglot 30.38.0, duckdb 2.0.1, Python 3.13.

**Repro**
```python
import sqlglot, duckdb
sql = sqlglot.transpile("select 7/2", read="postgres", write="duckdb")[0]
print(sql)                          # SELECT 7 / 2
print(duckdb.sql(sql).fetchall())   # [(3.5,)]   PostgreSQL returns 3
```
Same for `read="tsql"` (SQL Server returns 3) and `read="sqlite"` (SQLite returns 3, and the output is `7 / NULLIF(2, 0)`, 3.5 in DuckDB).
With typed columns the output is unchanged:
```python
from sqlglot.optimizer.annotate_types import annotate_types
e = sqlglot.parse_one("select a/b from t", read="postgres")
annotate_types(e, schema={"t": {"a": "int", "b": "int"}}, dialect="postgres").sql("duckdb")  # SELECT a / b FROM t
```
**Expected:** integer division for integer operands in the DuckDB output (for example `a // b`, or the equivalent that truncates toward zero), since the source dialect has `TYPED_DIVISION = True`.
**Actual:** `/`, which DuckDB evaluates as float division.
