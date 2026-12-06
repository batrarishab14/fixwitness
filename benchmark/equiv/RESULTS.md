# Equivalence benchmark results (SQL)

Protocol: [PROTOCOL.md](PROTOCOL.md) (committed before the run). Raw data: [results_sql.csv](results_sql.csv). Reproduce:
`PYTHONPATH=src python benchmark/equiv/run_equiv_bench.py benchmark/equiv/results_sql.csv` (fixwitness at this commit; duckdb and sqlglot installed).
32 cases written by the tool's author, labels by construction. All numbers below are counted from the CSV.

| Check | Behaviour changes found | False alarms on equivalent rewrites |
|---|---|---|
| **fixwitness** (200 generated inputs) | **16 / 16** | **0 / 16** |
| B1: output equal on one typical sample | 6 / 16 | 2 / 16 |
| B2: row count and numeric sums equal on the same sample | 5 / 16 | 2 / 16 |

Before the 6 Dec amendment (first run, 29 cases): fixwitness 13 / 15 found, 1 / 14 false alarms; B1 6 / 15 and 0 / 14; B2 5 / 15 and 0 / 14.
What changed (see PROTOCOL.md, Amendments): the tool now models integer division and MySQL / SQL Server case-insensitive `=`, `<>` and `IN` (`fixwitness.semantics`), which closes P08 and P09. P06 was relabelled: its "false alarm" was a true NULL-ordering difference between Snowflake and BigQuery. P11-P13 (equivalent ports) were added after the fact, so 16 / 16 is not a blind test: the cases for the two fixed misses are the ones the fix was written for. The baselines' 2 / 16 false alarms are P12 and P13, which they flag because they do not model those semantics.

B1 and B2 are stand-ins written for this benchmark, not third-party tools. No competitor tool was run (see the protocol).

## Every miss and false alarm
None in the 6 Dec run. In the first run (29 cases): P08 integer division and P09 case-insensitive collation were missed because the translation to DuckDB hid the difference (now modelled, with what is not modelled listed in the record's `notes`); P06 was counted as a false alarm but was a true Snowflake vs BigQuery NULL-ordering difference (relabelled).

## Still not seen
Other semantics DuckDB does not share are still invisible: for example trailing-space comparison, GROUP BY / DISTINCT / ORDER BY under a case-insensitive collation, decimal precision, timestamp time zones, and a column declared with a non-default collation.

## Reading this
- The sample baselines miss changes that only show on NULLs, duplicates or ties (for example `NOT IN` vs `NOT EXISTS`, `count(*)` vs `count(col)`, `>` vs `>=`). That is the design of the check, and the cases were chosen by the author to include such changes, so the gap is an upper bound for realistic changes, not a rate.
- 29 hand-written cases cannot support a general hit rate. The two misses show where the approach is blind: semantics that DuckDB does not reproduce.
- pandas cases are not included yet.

# pandas (13 cases, `results_pandas.csv`, run with `run_pandas_bench.py`, pandas 3.0.5)

| Check | Behaviour changes found (7) | False alarms on equivalent rewrites (6) |
|---|---|---|
| **fixwitness** (pandas adapter, 3 generated input tables) | **7 / 7** | **0 / 6** |
| B1: output equal on the first generated input | 1 / 7 | 0 / 6 |
| B2: row count and numeric sums equal on that input | 0 / 7 | 0 / 6 |

- Caveat on the baselines: the "sample" here is the adapter's first generated table, not realistic production rows, so these baseline numbers say little about real samples. In SQL the baseline input had no NULLs by construction; here it may.
- The pandas cases are simple one-function rewrites written after seeing how the SQL cases went. No pandas dry run was done before commit. There are no pandas dialect or version-port cases yet, which is where the SQL misses were.
- Both sets together: fixwitness 20 of 22 behaviour changes found, 1 of 20 equivalent rewrites flagged.
