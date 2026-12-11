# Outside .sql audit, final run on main 2df31c96 (2026-12-11 12:15 UTC)

Tool: fixwitness verify (main incl. PR 139 dialect rule a); py3.13, duckdb 1.5.6, sqlglot 30.40.0. `--seed 0 --emit-repro`, repo dialect fixed by rule.
Inference PR 144 was NOT merged (open draft), so this measures the dialect fix alone.
Cases written by outside maintainers. Runnable = PASS or FAIL_DIVERGENCE. Both runs are single runs.

| set | label | PASS | FAIL_DIVERGENCE | NEEDS_SCHEMA | UNSURE | runnable |
|---|---|---|---|---|---|---|
| set 1 (50; 24 plain, 26 templated) | TUNED (re-run of a set already seen; gate changed after it) | 0 | 0 | 49 | 1 | 0/50 |
| fresh (50 plain; 46 bigquery-etl) | UNTUNED (frozen, hashed, run once) | 0 | 0 | 36 | 14 | 0/50 |

Fresh UNSURE (14): dialect gate 10 (JSON 5, array 4, window/LIMIT ORDER BY without NULLS 3, QUALIFY 2; some cases have several), engine rejected the inferred input 3, other 1.
Fresh NEEDS_SCHEMA (36): unqualified column over several tables 12, struct field / alias 11, no table read (UDF/script) 6, derived-table column 2, other column resolution 5.
Parsing note: the first tally treated one case with trailing stderr as ERROR; it is NEEDS_SCHEMA (parsed with raw_decode); outputs unchanged.
