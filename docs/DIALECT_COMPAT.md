# Snowflake and BigQuery: what a fixwitness verdict does and does not transfer

fixwitness has no Snowflake or BigQuery account. SQL written for them (`--dialect snowflake`, `--dialect bigquery`, `--old-dialect` / `--new-dialect` in `sql-equiv`) is translated by sqlglot to DuckDB and run there. A verdict therefore tells you how the two queries behave **on DuckDB after translation**. This page says where that is expected to match the warehouse and where it is not.

**See also:** [DIALECT_DIVERGENCES.md](DIALECT_DIVERGENCES.md), a second battery written from examples on the vendor pages themselves (186 cases) with the list of known divergences and links.

**Evidence and its limits.** `python benchmark/transfer/run.py` runs 92 small probes (45 Snowflake, 47 BigQuery) through sqlglot 30.38.0 and DuckDB 2.0.1 and compares each with the result the vendor documentation gives. The documented results are the author's reading of the vendor docs from memory: the vendor pages were not fetched and nothing was run on a real warehouse. The probes were written by the same author as the tool, and 92 probes sample the function space, they do not cover it. "Verified" below means "matched the documented result in a probe", not "run on the warehouse". Full table: [benchmark/transfer/RESULTS.md](../benchmark/transfer/RESULTS.md).

## Result: 92 probes

| Class | Probes |
|---|---|
| Matches the documented result | 80 |
| Approximate: right value, different type (DATE comes back as TIMESTAMP) | 3 |
| Differs from the documented result | 7 |
| Unsupported: DuckDB errors where the warehouse returns a value | 2 |

## By area

| Area | Probes | Match | Not match | Reading |
|---|---|---|---|---|
| NULL ordering (default, ASC and DESC) | 4 | 4 | 0 | Verified on the probes: sqlglot makes the warehouse default explicit. |
| Case sensitivity (`=`, `<`, `ILIKE`, DISTINCT) | 6 | 6 | 0 | Verified on the probes. Both warehouses compare case-sensitively by default; a column with a non-default collation is not modelled. |
| NULL handling (`NVL`, `IFNULL`, `COUNT`, `IS NOT DISTINCT FROM`) | 4 | 4 | 0 | Verified on the probes. |
| String functions | 22 | 21 | 1 | Mostly verified. BigQuery `SUBSTR(s, 0, n)` differs (BigQuery treats 0 as 1). |
| Rounding and casts | 8 | 7 | 1 | `ROUND` and `CAST(x AS INT)` match (half away from zero). BigQuery `ROUND(1.005, 2)` differs: FLOAT64 there, exact DECIMAL here. |
| Integer division, `DIV`, `MOD`, `SAFE_DIVIDE`, `DIV0` | 10 | 8 | 2 | `/` and the helper functions match. Division by zero is an error on both warehouses and `inf` here. |
| Date and time | 20 | 17 | 0 (3 approximate) | Week starts, `DATEDIFF` boundaries, month-end clamping and `DAYOFWEEK` match the documented results. Date addition returns a TIMESTAMP here. An earlier pack found `DAYOFWEEK` and `DATEDIFF` week cases that sqlglot translates differently for Databricks and BigQuery; see [benchmark/dialects/RESULTS.md](../benchmark/dialects/RESULTS.md). |
| Overflow and integer width | 10 | 7 | 1 (2 unsupported) | Snowflake integers are NUMBER(38,0): values above 2^63 or `CAST(x AS INT)` above 2^31 fail on DuckDB. BigQuery INT64 `SUM` overflow is not reproduced (DuckDB widens). BigQuery `+` and `*` overflow errors match. |
| Arrays | 4 | 3 | 1 | `OFFSET`/`ORDINAL` match; an out-of-range `OFFSET` is an error on BigQuery and NULL here. |
| Numeric type of literals | 4 | 3 | 1 | BigQuery `0.1 + 0.2 = 0.3` is false (FLOAT64) and true here (DECIMAL). Snowflake NUMBER literals match. |

## Not measured

Window-frame edge cases, `QUALIFY`, semi-structured types (`VARIANT`, `STRUCT`, `JSON`), `MERGE`, UDFs, time zones and `TIMESTAMP_NTZ/LTZ/TZ`, `LISTAGG`/`STRING_AGG` ordering, regular-expression flavour (RE2 vs PCRE), floating-point last-digit differences, and anything that depends on table clustering or the warehouse's own optimiser. Treat a verdict on SQL using these as unverified.

## What the tool does about it

- A note starting `dialect transfer:` is added to every check whose dialect is `snowflake` or `bigquery`. It says the verdict comes from DuckDB, not the warehouse, and lists each construct found in the SQL that a probe showed to differ (division, decimal literals, `SUBSTR`, integer `SUM`, array `OFFSET`, `CAST AS INT`, large integer arithmetic, date addition), citing the probe ids. It appears in the `fixwitness check` notes, in `sql-equiv` text output and in the proof file's `notes`.
- The rules are in `src/fixwitness/transfer.py`. A rule fires on the syntax tree of the SQL; it does not know if the data would trigger the difference. Silence is not verification: the notes only cover the differences the probes found.
- Dialect selection already existed (`--dialect`, `--old-dialect`, `--new-dialect`, auto-detection); nothing new was needed for that.

## Reproduce

```
pip install -e . duckdb sqlglot
python benchmark/transfer/run.py   # seconds; rewrites RESULTS.md and results.json
```
