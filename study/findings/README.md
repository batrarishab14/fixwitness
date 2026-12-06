# Findings from live differential scans (2026-12-06)

| # | Finding | Library | Confidence | Status |
|---|---------|---------|-----------|--------|
| 01 | `count_substring`/`count_substring_regex` miscount empty and anchor matches on non-ASCII; surfaces as pandas 3 `str.count` | pyarrow 18 to 26 | high | ready to file |
| 02 | Polars time zone conversions ignore DST from year 2100 on (chrono-tz table ends 2099) | polars 2.2.0 | high (behaviour), medium (novelty) | review, then file |

## Scans that found nothing (versions: pandas 3.1.2, polars 2.2.0, duckdb 2.0.1, sqlglot 30.38.0, pyarrow 26.0.1)
Scripts in `scan_scripts/`. Counts are from the runs on 2026-12-06.
- sqlglot `optimize`, `simplify` and parse/generate round trip, executed in duckdb on NULL-heavy tables with random joins, subqueries, CTEs, GROUP BY/HAVING (about 45,000 comparisons): 0 differences.
- duckdb optimizer on vs off, same query generator (2,817 queries): 0 differences.
- polars lazy (no optimizations vs default vs streaming) on random filter/sort/unique/join/window pipelines (about 24,000 plus 800 runs): 0 differences once `unique(keep="any")` was excluded (its row choice is unspecified by design).
- String functions vs Python as oracle: pandas arrow/object/python-backed `str` (about 60 methods), polars and duckdb (about 55). Only differences were already reported upstream (ß/İ casing, `isdigit` on ½, `\w`/`\d` ASCII-only regex, duckdb `trim` default, empty-pattern `replace`) or documented behaviour.
- Cross-engine convention differences (rounding half-even vs away, integer division, NaN join keys, cumsum skipna) are documented, not bugs.

### Round 2 (2026-12-06, same versions): nothing new
- Decimal add/sub/mul/round, duckdb vs Python `decimal` and polars (3,000 random values, 5 operations): only differences were polars keeping the left operand's scale on multiply and a 28-digit precision limit in my oracle, both by design.
- Parquet timestamp round trips (pandas, polars; ms/us; years 1 to 9999): only difference was ms units truncating microseconds, by design.
- Dates (duckdb vs polars vs Python, 4,000 dates spanning years 5 to 9990): ISO weekday/week/year, ordinal day, quarter, epoch days, truncation, add months with end-of-month clamping, datediff/date_sub months, strftime: 0 real differences. Polars `offset_by` raises for the whole column if any result leaves year 1 to 9999, which is an error, not a wrong value.
- Window functions, duckdb vs sqlite (up to 6,000 generated queries, 18 functions, 6 frame types, NULL-heavy data): 0 differences once NULL ordering is explicit. With default ordering they differ (sqlite NULLs first, duckdb last), which is documented.
- polars vs duckdb joins on NaN/NULL keys, 2,000 random pairs: 0 differences. pandas with arrow-backed nulls matches null keys to each other (documented pandas behaviour), so row counts differ from SQL.

Not covered: sqlglot transpilation to engines other than DuckDB and SQLite, PySpark (not installed here), timezone conversions beyond finding 02.
