# Finding 03: DuckDB `var_pop` / `stddev_pop` return 0.0 for a single NaN or infinite value

Status: **ready to file after owner review** (nothing has been filed or sent).
Confidence: behaviour high (reproduced on 4 versions), novelty medium (duplicate search was keyword-only on the web, GitHub search not available from this session), severity low.

## What happens
`var_pop` and `stddev_pop` over exactly one value that is NaN, inf or -inf return `0.0`. The same functions over two NaNs return NaN, and `covar_pop(nan, 1)` returns NaN, so DuckDB is inconsistent with itself. numpy, pandas, polars and Spark return NaN for the single-value case. PostgreSQL, which DuckDB follows for aggregates, fixed the same bug in 2020 ("Fix behavior of float aggregates for single Inf or NaN inputs"), and the pgsql-hackers thread agrees NaN is correct.

## Reproduction
`python study/findings/repro_duckdb_var_pop_single_nonfinite.py`

| engine | var_pop of [nan] | var_pop of [inf] |
|---|---|---|
| duckdb 1.1.3, 1.3.2, 1.4.4, 2.0.1 | 0.0 | 0.0 |
| numpy / pandas / polars 2.2.0 | nan | nan |
| Spark 4.3.0 | nan | (not tested separately; found via a group with NaN) |

## Why it matters
A pipeline that moves between engines (this tool's use case) silently gets 0.0 variance for a group whose only value is non-finite, and NaN elsewhere.

## Duplicate search
Web keyword search only, no DuckDB-specific hit. Search GitHub issues for "var_pop NaN", "stddev_pop infinity" before filing.
