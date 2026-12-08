# Snowflake and BigQuery: known divergences between a fixwitness run and the warehouse

fixwitness runs warehouse SQL on **DuckDB after translation by sqlglot**. It has no Snowflake or BigQuery account. Every Snowflake or BigQuery result carries a `dialect transfer:` note saying so. **A PASS here never means the change is safe on the warehouse**, and no result transfers to it unless you run the check against the warehouse itself (`--warehouse`).

This page lists what differs and why, with the vendor page that documents the warehouse behaviour. Source of the numbers: `python benchmark/dialect_docs/run.py` (186 cases written from examples on vendor pages, one run, untuned; full table in [benchmark/dialect_docs/RESULTS_untuned.md](../benchmark/dialect_docs/RESULTS_untuned.md)). The cases were written by Claude, the same author as the tool, with a page-fetch tool that summarises each page, so read the numbers as a sample, not a measurement of correctness. sqlglot 30.38.0, duckdb 1.5.6.

**Untuned result (186 cases): 158 match the documented result, 9 are approximate (right value, DATE returned as TIMESTAMP), 10 differ, 9 are unsupported (sqlglot output DuckDB cannot run).** 15 of the 19 non-matching cases now fall under a transfer note; before the notes below were added 6 did. That 6 to 15 change was made after seeing the failures, so it is **tuned** on this set; the other 4 fail loudly (DuckDB has no function of that name) and need no note.

## Divergences (each has a transfer-note rule in `src/fixwitness/transfer.py`)

| Dialect | Construct | Warehouse behaviour (vendor page) | Here (DuckDB via sqlglot) | Silent? |
|---|---|---|---|---|
| Both | `a / 0` | Snowflake: error "Division by zero" ([DIV0](https://docs.snowflake.com/en/sql-reference/functions/div0)). BigQuery: error (from the earlier probe battery, not re-read on a vendor page) | `inf` / NULL | no case that errors is reproduced |
| BigQuery | `MOD(x, 0)`, `DIV(x, 0)` | Error ([math functions](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/mathematical_functions)) | NULL | yes |
| BigQuery | `INSTR(s, sub, position, occurrence)` | `INSTR('banana','an',1,2)` = 4, `('banana','an',-1,1)` = 4; negative position searches from the end ([string functions](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/string_functions)) | occurrence and negative position ignored: 2, 0 | **yes, wrong value** |
| BigQuery | `EXTRACT(WEEK ...)` | Weeks start Sunday, days before the first Sunday are week 0: `EXTRACT(WEEK FROM DATE '2016-01-01')` = 0; `WEEK(SUNDAY)` of 2017-11-05 = 45 ([date functions](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/date_functions)) | ISO week: 53; 44 | **yes, wrong value** |
| BigQuery | decimal literal `1.005` | FLOAT64 (binary): `ROUND(1.005, 2)` is 1.0 | exact DECIMAL: 1.01 | yes (earlier probes, [DIALECT_COMPAT.md](DIALECT_COMPAT.md)) |
| BigQuery | `SUBSTR(s, 0, n)` | position 0 is treated as 1 | different | yes (earlier probe) |
| BigQuery | `SAFE_ADD/SAFE_MULTIPLY/SAFE_SUBTRACT`, `IEEE_DIVIDE`, `CAST(.. AS BYTES)` of non-ASCII text | return documented values | DuckDB has no such function or rejects the cast | no, fails loudly |
| Snowflake | `DATEADD(hour, n, date)` | TIMESTAMP_NTZ ([DATEADD](https://docs.snowflake.com/en/sql-reference/functions/dateadd)) | right value; date-part forms return TIMESTAMP where Snowflake returns DATE | type only |
| Snowflake | `CAST(x AS INT)`, big integer arithmetic | NUMBER(38,0) | 32-bit / BIGINT overflow | no, fails loudly |

Matched in the doc-sourced run (not a guarantee beyond these examples): Snowflake `ROUND` including `HALF_TO_EVEN`, float vs decimal rounding, negative scale ([ROUND](https://docs.snowflake.com/en/sql-reference/functions/round)), `TRUNC` ([TRUNC](https://docs.snowflake.com/en/sql-reference/functions/trunc)), `SPLIT_PART` incl. negative index ([SPLIT_PART](https://docs.snowflake.com/en/sql-reference/functions/split_part)), `SUBSTR` with 0 and negative start ([SUBSTR](https://docs.snowflake.com/en/sql-reference/functions/substr)), `DATEDIFF` boundary counting ([DATEDIFF](https://docs.snowflake.com/en/sql-reference/functions/datediff)), `DATEADD` month-end clamping, `LAST_DAY`, `MOD`, `NULLIFZERO`; BigQuery `ROUND` incl. `ROUND_HALF_EVEN`, `CEIL`, `FLOOR`, `SAFE_DIVIDE`, `DATE_DIFF` week/ISO boundaries, `DATE_TRUNC`, `LAST_DAY`, `FORMAT_DATE`, `PARSE_DATE`, `LPAD`, `LTRIM`, `INITCAP`.

## Not covered at all
Time zones and `TIMESTAMP_NTZ/LTZ/TZ`, `QUALIFY`, semi-structured types (`VARIANT`, `STRUCT`, `JSON`), `MERGE`, UDFs, window-frame edge cases, `LISTAGG`/`STRING_AGG` ordering, regular-expression flavour (RE2 vs PCRE), float last digits, collation, anything that depends on clustering or the vendor's optimiser, and every function not in the 186 cases. Silence from the notes is not verification.

## How to add a divergence
Add a case to `benchmark/dialect_docs/cases.py` from a vendor page example (keep the URL), run `python benchmark/dialect_docs/run.py`, and if the case does not match and is silent, add a rule to `src/fixwitness/transfer.py` citing the case id. `tests/test_transfer.py` fails if a rule cites an id that does not exist or one that matched.
