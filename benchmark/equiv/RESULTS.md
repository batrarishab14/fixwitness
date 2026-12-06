# Equivalence benchmark results (SQL)

Protocol: [PROTOCOL.md](PROTOCOL.md) (committed before the run). Raw data: [results_sql.csv](results_sql.csv). Reproduce:
`PYTHONPATH=src python benchmark/equiv/run_equiv_bench.py benchmark/equiv/results_sql.csv` (fixwitness at this commit; duckdb and sqlglot installed).
29 cases written by the tool's author, labels by construction. All numbers below are counted from the CSV.

| Check | Behaviour changes found (15) | False alarms on equivalent rewrites (14) |
|---|---|---|
| **fixwitness** (200 generated inputs) | **13 / 15** | **1 / 14** |
| B1: output equal on one typical sample | 6 / 15 | 0 / 14 |
| B2: row count and numeric sums equal on the same sample | 5 / 15 | 0 / 14 |

B1 and B2 are stand-ins written for this benchmark, not third-party tools. No competitor tool was run (see the protocol).

## Every miss and false alarm
- **P08-int-division-bug (miss).** Postgres `id / 2` (integer division) ported to BigQuery (`/` is float). The text is identical, and both sides are translated to DuckDB, so the difference in the engines' semantics never reaches the run. fixwitness cannot see a difference the translation hides.
- **P09-case-insensitive-collation-bug (miss).** MySQL's default case-insensitive string comparison vs BigQuery's case-sensitive one. Same reason.
- **P06-qualify-to-subquery-ok (false alarm).** A case-design flaw: both queries use `row_number()` over a partition with tied order keys, so which row wins is arbitrary and the two sides legitimately differ on ties. The label "equivalent" was wrong for that reason; it is left as written and counted.

## By kind (fixwitness)
rewrite 9/9 judged equivalent; subtle 10/10 found; port-ok 4/5 judged equivalent (P06 above); port-bug 3/5 found (P08, P09 missed).

## Reading this
- The sample baselines miss changes that only show on NULLs, duplicates or ties (for example `NOT IN` vs `NOT EXISTS`, `count(*)` vs `count(col)`, `>` vs `>=`). That is the design of the check, and the cases were chosen by the author to include such changes, so the gap is an upper bound for realistic changes, not a rate.
- 29 hand-written cases cannot support a general hit rate. The two misses show where the approach is blind: semantics that DuckDB does not reproduce.
- pandas cases are not included yet.
