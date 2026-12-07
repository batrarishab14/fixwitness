# The 23 documented cases (study/MARKET_PAIN_2026-12-06.md): catch rate

Run: `python benchmark/market23/run.py` (SQL via `sqlequiv`, 200 inputs, seed 1337). Labels were written in `cases_sql.py` before the runs.
Each bug case has a "c" control (the correct fix of the same pattern, expected `equivalent`) to watch false alarms.
`results_before.csv` is main at 8ca5543 (before this change); `results.csv` is after.

| | Before | After |
|---|---|---|
| Bug variants caught | 13/16 | 16/16 |
| Controls wrongly flagged | 0/12 | 0/12 when committed; **1/12 re-run on duckdb 1.5.6 (M18c), see below** |
| Of the 23 documented cases (one per case id) | 12 | 15 |

Missed before: M05 (boundary month in two branches), M08 (quarter boundary wrong in July), M15 (`DAYOFWEEK` Sunday 0 vs 7).
One shared root cause: the date pool had five dates (no Sunday, no March to November), so any difference that only shows on a
particular weekday, month or boundary day was never exercised. Fix: a pool with a date in every month and on every weekday, plus
dates written in the queries and their neighbours (`harvest_dates`). Regression test: `tests/test_sqlequiv_dates.py`.

## Re-check on duckdb 1.5.6 (7 Dec 2026)
Re-run on current main with duckdb 1.5.6, sqlglot 30.8.0: bug variants caught 16/16, **controls wrongly flagged 1/12 (M18c), not 0/12**.
M18c is `a / b` (Spark) vs `a / nullif(b, 0)` (Snowflake), labelled equivalent. The counterexample is `b = 0.0`: DuckDB 1.5.6 returns `inf` for float
division by zero, so the old query gives `inf` and the new one NULL. `results.csv` was regenerated on duckdb 1.5.6 (it now records the duckdb and sqlglot versions per row and shows 1/12; the earlier file, with 0/12 on an older DuckDB, is in git history).
On sqlglot 30.38.0 (the latest in CI on 7 Dec 2026) with the same duckdb 1.5.6, M18c is `equivalent` and every other verdict is unchanged, so the figure depends on the sqlglot version as well. `pyproject.toml` now bounds DuckDB to `>=1.5,<1.6` and CI runs `scripts/check_benchmark_numbers.py`, which fails if a committed verdict changes.

## The 23, classified (15 caught / 1 not reproducible / 7 out of scope)
Caught (15): M01 promo fan-out, M02 order-items double count, M03 grain, M04 union overlap, M05 boundary month, M06 units 1000x,
M07 implicit ordering, M08 quarter definition, M12 window granularity, M13 NULL ordering (needs `ordered`; sqlglot makes the
Snowflake and Trino null placement explicit), M14 `LAST_VALUE` frame, M15 weekday numbering, M17 `datediff` order (also
Spark to Snowflake), M18 divide by zero vs `div0`, M23 `NOT IN` with NULLs.
Not reproduced (1): M21 Polars sort before rolling: an engine bug already fixed upstream; not tried on the buggy version.
Out of scope (7), nothing in an old/new code pair shows the difference: M09 partner CSV data mismatch, M10 multiplier stored in
a database row, M11 history lost in a schema move (production data), M16 `SEQ4` gaps by warehouse size (runtime), M19 and M20
pandas upgrades with unchanged user code, M22 Spark ANSI session default.

Ceiling on these 23: 16/23 = 70% if M21 could be reproduced, 15/23 = 65% as measured. 75% (18/23) is not reachable without
counting cases that need production data, runtime or library-version changes. Reaching 75% honestly means widening the case set.
Caveats: author-written SQL for each documented case, labels from the source write-ups, same-author, not independent.
