# Refactor audit: 40 public commits that call themselves a refactor or cleanup

Question: when the authors say "refactor / cleanup / simplify", does the existing equivalence check (`sqlequiv`, 200 generated inputs, seed 1337, DuckDB 1.5.6, sqlglot 30.38.0, Python 3.13) find that results silently changed, and can it be applied at all?

**Untuned, one run. We chose the commits, wrote the macro arguments, table schemas and the "cannot run" reasons (same author as the tool).** `COMMITS.md` (the list) and `audit.py` with all cases and reasons were committed before the first run; see git history. Nothing in `src/` was changed. `benchmark/realrepo/holdout.csv` was not read. Read-only clones, public repos, no contact with anyone.

Run: `UPSTREAM_DIR=<folder with the clones> PYTHONPATH=src python benchmark/refactor_audit/audit.py` -> `results_untuned.csv` (the rendered old/new SQL and the counterexample are in the CSV).

## Result (40 commits)
| Outcome | Commits |
|---|---|
| Ran on both sides | **15** |
| ...results silently change (counterexample replayed in plain DuckDB) | **3**: R04, R06, R11 |
| ...equivalent (9: R01 R03 R08 R09 R13 R14 R16 same SQL or no difference on 200 inputs, R02 proved, R20 values equal but type numeric -> int) | **9** |
| ...flagged on the value but pass/fail identical (read the diff: display-only) | **1**: R12 |
| ...inconclusive | **2**: R07 (SQL does not read the table), R15 (old default crashes on text values; default flipped on purpose) |
| Not run: needs a real dbt project / adapter / DDL | **25** |

So: **the check applies to 15 of 40 (37.5%).** Of the 25 it cannot run, 8 are Elementary, 6 project-evaluator models, 3 dbt_artifacts, 3 external-tables (DDL), the rest dbt-date/adapter dispatch/API renames. Reasons per commit are in `audit.py` (`UNSUP`).

Flagged 4 of 15 (3 real, 1 display-only). Of the 9 refactors that really preserve behaviour, 0 were flagged as a result change. Read honestly, n is tiny.

## The 3 commits that silently changed results
| ID | Commit | What changed | Counterexample (replayed in plain DuckDB) | Upstream status |
|---|---|---|---|---|
| R04 | [dbt-utils a17d66f](https://github.com/dbt-labs/dbt-utils/commit/a17d66f) "refactor: Use QUALIFY syntax in deduplicate() for Redshift" (Jul 2023) | Redshift path moves from `natural join` (drops rows with a NULL in any column) to `QUALIFY` (keeps them) | row `(NULL, 2, 5)`: old returns 0 rows, new returns 1 | **DUPLICATE / intended**: this is the fix for [#749](https://github.com/dbt-labs/dbt-utils/issues/749) and [#713](https://github.com/dbt-labs/dbt-utils/issues/713); the default path still has the bug ([#621](https://github.com/dbt-labs/dbt-utils/issues/621), [#814](https://github.com/dbt-labs/dbt-utils/issues/814), [#824](https://github.com/dbt-labs/dbt-utils/issues/824) open, PR [#815](https://github.com/dbt-labs/dbt-utils/pull/815)). The commit text calls it a refactor, so the claim "no behaviour change" is wrong, but nothing new. |
| R06 | [dbt-expectations fb98c7a](https://github.com/calogica/dbt-expectations/commit/fb98c7a) "Refactor ignore_row_if logic (#204)" (Oct 2022) | In `expect_select_column_values_to_be_unique_within_record` the `ignore_row_if` filter had the opposite meaning; the shared helper fixes it | row `(NULL, 1)`, `all_values_are_missing`: old ignores it (0 failures), new reports 1 failure; `any_value_is_missing` is the mirror | **FIXED** (current behaviour is the new one, still at `db3dc81`/metaplane `991651f`). No upstream issue found by search. |
| R11 | [dbt-expectations 4aa1387](https://github.com/calogica/dbt-expectations/commit/4aa1387) "Refactor single & multi-column uniqueness tests" (Feb 2021) | Rewritten `expect_compound_columns_to_be_unique` silently dropped the `ignore_row_if` filter (it used `row_condition`, not the extended condition) | rows `(NULL,10),(NULL,10)`: old 0 failures, new 1 | **FIXED** 20 months later by fb98c7a (R06). Historical. |

None of the three is **NEW**: one duplicate of a known issue, two historical regressions that upstream already repaired. No new upstream report comes out of this audit.

## Equivalents and false alarms
- R12 (dbt-expectations 4b92aa9, `expect_table_row_count_to_equal`): old returns `abs(3 - count(*))`, new returns the number of failing rows. On an empty table 3 vs 1. The test fails or passes the same way in all 200 inputs (second check in the CSV, column `passfail` = equivalent). The failure number shown by dbt changes. I count it as display-only, not a result change.
- R20 (dbt-profiler 30c5bc2): `row_count` changes from `numeric` to `int`. Values are equal on all inputs; the output type changes (stated in the commit message). The checker compares values, so it says equivalent.
- R15 (dbt-expectations 1651fce): default `quote_values` flips from false to true. For integer sets: equivalent. For text sets the old default query does not run (unquoted names). That is an intended default change, listed as inconclusive.
- R16 (dbt-date 4c81a6e): rendered through the Postgres branch (DuckDB has no `convert_timezone`); the new SQL casts the input to timestamp first, and the check finds no difference with and without a source zone (both calls render the same because the wrapper defaults the source zone).

## Limits (read before quoting)
- **We picked the commits** (by message and small diff), the arguments and schemas, and which could not run. Selection bias: dbt packages only, mostly the same few repos.
- The Jinja shim is not dbt. It picks the DuckDB or default branch, so adapter-specific refactors (the real point of many commits) are not exercised. R04 is a case where the shim picked a branch to compare.
- Dates are 2021 to 2023. The three changed-result commits are old; a refactor audit on recent AI-written edits is a different test.
- Harness fixes made after seeing shim errors (not results): macro names starting with `_` renamed so Jinja exports them; dbt-utils loaded as of the commit date; scalar-returning old-style tests compared on their first column; the "reads a table" check made to look at `from/join`. The counterexample replays are independent of these.
- 15 commits, 3 hits: the 95% interval for "a refactor commit silently changes results" is wide (roughly 7% to 45%, Wilson).
