# Results: `fixwitness.finops` on the frozen FinOps set (untuned, one run, 11 Dec 2026)

Cases and labels: the 24 frozen cases of PR 141, **written by Claude (Sonnet 5.5): same-author, not independent**. 0 of 24 are real incidents.
Code: `src/fixwitness/finops.py` was written by **Gemini** (outside tool, untrusted, never run by Gemini); wiring into `verify_sql`/`verify` and the 14 tests are Gemini's too. Claude (Sonnet 5.5) ran it and made the fixes listed in the PR.
Run: `PYTHONPATH=src python benchmark/finops_frozen/run_finops.py finops_run1_untuned.csv`, Python 3.13, `duckdb==1.5.6`, `sqlglot==30.8.0`.
Input: the frozen `schema_data.sql` rows as a single input (the same data the oracle uses). `FROZEN.sha256` still verifies (0 files changed).

| | Result |
|---|---|
| Should-fire cases caught (exact code) | **12/12** (P06 included: the oracle missed it, the inner-join `rows / min(inputs)` rule sees it) |
| Must-not-fire cases flagged | **0/12** |
| Untuned | yes; nothing in `finops.py` was changed after this run (fixes before it were for DuckDB 1.5.6 compatibility, see PR) |

Oracle re-run on DuckDB 1.5.6 (`oracle_duckdb156.py`, key names `operator_type`/`operator_cardinality`; the frozen `oracle.py` crashes on 1.5.6 with `KeyError: 'type'`):
23/24 agree, same as on DuckDB 2.0.1 (`oracle_run1.txt`); the only disagreement is still P06. One metric differs: N07 fan 1.0 on 2.0.1, 3.0 on 1.5.6 (no flag either way).

Not covered by this run (end-to-end on *generated* inputs): LEFT JOIN fan-out hidden by COUNT(DISTINCT) is not flagged (`rows / larger input` is about 1). The spec case F02 in `benchmark/standalone_spec` is that shape.
