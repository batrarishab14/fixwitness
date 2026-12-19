# Gemini lineage set AQ (dbt stg -> int -> mart), untuned

Cases written by Gemini (10: 5 wrong, 5 correct), not by us. Source DDL in `schemas.py` was written by us.
Original paste: `ORIGINAL` (sha256 a2e0d5c5...fc9). Frozen files: `FROZEN.sha256` (sha256 of that file cf36ff27...6cf36).

Environment: main be72f47, Python 3.13, duckdb 1.5.6, sqlglot 30.41.0.

1. Label check (`label_check.py`, 400 random datasets per case with NULLs, duplicates, boundary dates/literals, DuckDB):
   5/5 wrong edits change `mart` (AQ-03 only in 10/400 datasets), 5/5 correct edits never change `mart`. No case dropped or relabelled.
2. fixwitness `dbt_impact` (`run_lineage.py`, one run, no tuning, manifests built from the cases, no dbt run):
   - without schema: wrong caught at mart 5/5, correct falsely flagged 0/5
   - with schema DDL: wrong caught at mart 5/5, correct falsely flagged 0/5
   Log: `run_lineage_run1.log`, rows: `results_untuned_run1.csv`.

Caveats: small (10 cases), Gemini-written but selected and run by us, manifests are synthetic (not from real `dbt compile`), schemas inferred when not given.
