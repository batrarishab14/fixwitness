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

Known limit (ad-hoc check by Claude, not a frozen case): a LEFT JOIN to a one-to-many table hidden by COUNT(DISTINCT), checked once via `verify_sql` on generated inputs, gave PASS with no FAN_OUT warning, because the LEFT-join rule measures `rows / larger input`, which stays near 1. The inner-join form is flagged (P06, and one unit test).

## Other gates (run 11 Dec, Python 3.13 unless noted, duckdb 1.5.6, sqlglot 30.8.0)
- `scripts/check_benchmark_numbers.py`: **exit 0**, all 8 sets reproduce their committed verdicts (`sqlequiv.py` is untouched).
- Equivalent rewrites with a FinOps warning (`benchmark/equiv`, 16 equivalent cases, `finops_warnings` on generated inputs): **0/16**. Verdicts there are unchanged because `check_equivalence` is untouched.
- `benchmark/standalone_spec` SQL controls C01-C05 through `verify_sql`: PASS, **0/5 flagged** (pandas/Polars controls C06-C10 are not SQL, FinOps does not apply).
- `benchmark/standalone_spec` F01-F03 through `verify_sql` (informational, older PR 133 spec, not tuned): F01 not flagged (one-row scalar cross join, a negative in the frozen set by design), F02 not flagged (LEFT JOIN, the known limit above), F03 flagged `DROPPED_PARTITION_FILTER`. So the older spec's `test_finops_flags` stays skipped (it needs a `check_finops` function with that contract); not marked as passing.
- Full `unittest discover -s tests` on Python 3.11, 3.12, 3.13 with duckdb 1.5.6 and sqlglot 30.8.0, pandas/polars/pyarrow installed: 563 tests, 24 skipped; the only errors (23, all `test_finops_flags` subtests) came from the spec test not yet being skipped in that run; after the skip fix `tests.test_standalone_spec` is OK (skipped=2) on all three. The rest of the suite had no failures.
- Cost: `verify_sql` now profiles up to 80 inputs x 2 queries; one small query pair took about 5 s end to end with warnings (before: not measured). Not optimised here.
