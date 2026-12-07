# FINDING 03: sqlglot 30.38.0 transpiles date_diff / date_add to wrong or invalid SQL for some dialects

Status: ready for review. Nothing filed or sent (filing is on hold).
Repro: `study/findings/repro_sqlglot_datediff_dialects.py` (sqlglot 30.38.0, duckdb 2.0.1, Python 3.13, run 2026-12-07; 30.38.0 is the latest on PyPI at that time).
Found by: round-trip and cross-dialect transpile scan of about 90 DuckDB scalar/window expressions into 12 dialects (`scan_scripts/sqlglot_transpile_dialects.py`).

## 3a. `date_diff(unit, a, b)` to SQLite gives different numbers (executed, proven)
Source: DuckDB (also Snowflake `DATEDIFF(unit,a,b)`). Output run in real SQLite and compared with DuckDB:

| unit | a -> b | DuckDB | SQLite output of sqlglot |
|------|--------|--------|--------------------------|
| week | 2021-01-01 -> 2021-03-01 | 8 | 59 (days, no division by 7; no warning) |
| month | 2020-01-31 -> 2021-01-01 | 12 | 11 (days / 30.0) |
| month | 2020-01-01 -> 2020-12-31 | 11 | 12 |
| year | 2000-12-31 -> 2021-01-01 | 21 | 20 (days / 365.0) |

Week is clearly wrong. Month and year use fixed-length approximations while the source counts calendar boundaries; arguably a known limitation, but nothing warns about it.

## 3b. `date_diff(unit, a, b)` to MySQL drops the unit
`date_diff('month', d1, d2)` becomes `DATEDIFF(d2, d1)`. MySQL `DATEDIFF` returns whole days, so month, year, hour and week come back as day counts. For week sqlglot logs "DATEDIFF unsupported for 'WEEK'" but still emits the wrong SQL; for month, year and hour there is no warning. Not executed (no MySQL available here); based on MySQL documented `DATEDIFF` semantics. Medium-high confidence.

## 3c. DuckDB `date_add(d, INTERVAL 1 MONTH)` produces invalid SQL
| target | output |
|--------|--------|
| BigQuery, MySQL | `DATE_ADD(d, INTERVAL (INTERVAL '1' MONTH) DAY)` (nested INTERVAL) |
| Trino | `DATE_ADD('DAY', CAST(INTERVAL '1' MONTH AS BIGINT), d)` |
| T-SQL | `DATEADD(DAY, INTERVAL '1' MONTH, d)` |
| Snowflake | `DATEADD(DAY, INTERVAL '1 MONTH', d)` |
The `d + INTERVAL 1 MONTH` form transpiles fine; only the function form with an interval argument breaks. Not executed on those engines; the SQL is invalid by inspection.

## 3d. DuckDB or Postgres `split_part(s, ' ', 1)` to T-SQL emits `SELECT` with an empty projection
Only a log warning ("SPLIT_PART can be transpiled to PARSENAME only for '.' delimiter") is given; the generated SQL is silently broken instead of raising.

## Duplicate check
Keyword-only web search (two queries); the sqlglot issue tracker could not be reached from this environment, so duplicates are NOT ruled out. Check https://github.com/tobymao/sqlglot/issues before filing. 3a week and 3b look most likely to be new; 3c and 3d may be known.

## Not bugs (looked at and dropped)
pandas rolling/expanding treat `inf` as missing (deliberate defensive code, discussed in pandas issues); polars rolling_sum loses precision via incremental subtraction (floating-point, known class); `pc.round(2.675, 2)` gives 2.68 (scaled-multiply rounding, same in numpy, pandas, polars); merge_asof/join_asof duplicate-key tie-breaks agree between pandas and polars.

## Later scans on 2026-12-07 (nothing confirmed)
- polars `explode` drops rows with an empty list but keeps null lists; this is the documented `empty_as_null=False` default. DuckDB drops both, pandas keeps both as NaN or None. Documented difference, not a bug.
- polars Categorical and Enum sort, min and max: no differences found on a small probe.
- pyarrow `cast(timestamp[ms] -> timestamp[s], safe=False)` truncates toward zero before 1970: 1969-12-31 23:59:59.999 becomes 1970-01-01 00:00:00, while `cast` to date32 and pandas `floor("s")` give the floored value. Low confidence as a bug (unsafe casts may truncate by design); not reported as a finding. Not duplicate-checked.
