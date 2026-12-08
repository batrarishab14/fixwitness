# Upstream-fix benchmark: real before/after SQL from merged commits in dbt packages

Question: on code someone else wrote and fixed, does `sqlequiv` (200 generated inputs, seed 1337, DuckDB) say "different" for a fix and "equivalent" for a refactor?

Run: `PYTHONPATH=src python benchmark/upstream_fixes/run.py` (about 90 seconds). Output: `results_untuned.csv`.
Rebuild the SQL from git: clone dbt-utils, dbt-expectations, dbt-audit-helper read-only into one folder, `UPSTREAM_DIR=<folder> python benchmark/upstream_fixes/build.py` (heads used: `UPSTREAM_HEADS.txt`).
`benchmark/realrepo/holdout.csv` was not read. Nothing in `src/` was changed for this benchmark: **untuned, one run**. Cases and labels were committed before the run (see git history: the commit "cases and labels committed before the first run").

## How the SQL was obtained (this is not hand-written SQL)
For each upstream commit, `dbtshim.py` renders the macro **as it was at the parent commit (old) and at the commit (new)** with Jinja, then both go into the checker. Test macros are compared through their `fail_calc` (default `count(*)`), i.e. the number dbt reports as failures; expression macros are compared as `select <expr> from t`; query macros as the query. `dbtshim.py` is a small stand-in for dbt (about 150 lines), not dbt: it picks the DuckDB/default branch of `adapter.dispatch` and stubs the cross-database helpers (`type_string`, `concat`, `hash`, `safe_cast`...).

## Result (untuned, one run)
| | Count |
|---|---|
| Cases that rendered, ran on both sides, and differ as SQL | 32 (of 41 I tried) |
| Behaviour-changing fixes (label `different`) | 23 |
| Caught | **21 of 23** |
| Refactor/cosmetic controls (label `equivalent`) | 9 |
| Controls flagged | **1 of 9** (R01, see below) |

Excluded before the run, not counted: 4 where old and new render to the same SQL after whitespace is ignored (U10, U15, U23, U32), 5 where the old query is invalid SQL on DuckDB (a crash, not a behaviour change: U11, U24, U25, U30, E01). Exclusion rules do not look at the checker's output.

## The three disagreements, read honestly
- **U20 missed** (dbt-utils 296de1f, `get_url_host` strips `android-app://`): the generated text values never contain the string `android-app://`, so old and new never differ. Same known gap as F04 in the fresh set: the generator does not put the literals found in the query into its inputs.
- **U26 is my labelling error, not a checker error.** I labelled the single-field `generate_surrogate_key` fix `different`. In the DuckDB rendering the two queries are the same up to parentheses (`md5(cast((x) as varchar))` vs `md5(cast(x as varchar))`), so the checker's "equivalent" is right. The original bug is in other databases' `concat` of one argument, which this setup cannot show. I kept the label as committed so the file shows the untuned run.
- **R01 flagged is a true difference, not a false alarm.** Upstream's "refactor mutually_exclusive_ranges" (e2f5a71) is not behaviour-preserving: on `lo,hi = (1,NULL),(10,10),(1,2)` the old test reports 3 failing rows and the new one 2 (checked by running both queries in DuckDB). The refactor dropped the `lag`/previous-upper-bound check. I kept the label from the commit message.

Reading it two ways: as written (label from the commit message): 21/23 caught, 1/9 controls flagged. With U26 relabelled equivalent and R01 relabelled different (both confirmed by running the SQL, neither changes what the checker said): 21/22 caught, 0/10 false alarms. Quote the as-written numbers first.

## Limits (read before quoting)
- **I chose the commits** (from commit lists of the repos, by message and small diff), and wrote the macro arguments, table schemas and labels. Only the SQL itself is upstream's. Same author as the tool, and only commits I could render with the shim: selection bias toward simple macros.
- Sources: 29 of 32 are dbt-utils, dbt-expectations and dbt-audit-helper. One organisation family; mostly small fixes to test macros.
- 8 of the 32 cases come in pairs from the same macro, so the effective number of independent sources is lower.
- "Different" labels mean the commit changes the result of the DuckDB rendering for some input. Several of these fixes were really about other databases; I only kept the ones where the change shows on DuckDB.
- Three labels are judgement calls (U05, U53, E08: change only in displayed columns, labelled equivalent under `fail_calc`).
- n is small. 21 of 23 has a 95% interval of about 72% to 99%. Controls: 9.
- Commit dates in the clones go into 2026; I did not check the history beyond the commit contents.

## Cases
| Case | Label | Verdict | Agrees | Source commit | What changed |
|---|---|---|---|---|---|
| U01 | different | different | yes | [2ecd179](https://github.com/dbt-labs/dbt-utils/commit/2ecd179) | NULL group keys now match |
| U02 | different | different | yes | [d3c1e3c](https://github.com/dbt-labs/dbt-utils/commit/d3c1e3c) | unmatched groups show 0 not NULL |
| U03 | different | different | yes | [432d3ec](https://github.com/dbt-labs/dbt-utils/commit/432d3ec) | both models empty must fail |
| U04 | different | different | yes | [d1b7e87](https://github.com/dbt-labs/dbt-utils/commit/d1b7e87) | NULL group keys match |
| U06 | different | different | yes | [a0a10fd](https://github.com/dbt-labs/dbt-utils/commit/a0a10fd) | both empty -> 0 not NULL |
| U07 | different | different | yes | [a1081ea](https://github.com/dbt-labs/dbt-utils/commit/a1081ea) | rowcount between 2 different tables |
| U12 | equivalent | equivalent | yes | [c15d55e](https://github.com/dbt-labs/dbt-utils/commit/c15d55e) | select 1 instead of * when failures not stored |
| U13 | equivalent | equivalent | yes | [5b36260](https://github.com/dbt-labs/dbt-utils/commit/5b36260) | performance rewrite |
| U16 | equivalent | equivalent | yes | [b834d13](https://github.com/dbt-labs/dbt-utils/commit/b834d13) | qualify star (Exasol) |
| U20 | different | equivalent | **NO** | [296de1f](https://github.com/dbt-labs/dbt-utils/commit/296de1f) | android-app:// prefix stripped |
| U21 | different | different | yes | [b752214](https://github.com/dbt-labs/dbt-utils/commit/b752214) | empty parameter value becomes NULL |
| U22 | different | different | yes | [7871a21](https://github.com/dbt-labs/dbt-utils/commit/7871a21) | week difference compared by day-of-week |
| U26 | different | equivalent | **NO** | [28d55dd](https://github.com/dbt-labs/dbt-utils/commit/28d55dd) | single-field list: no concat |
| U31 | different | different | yes | [4f3d3aa](https://github.com/dbt-labs/dbt-utils/commit/4f3d3aa) | exclude is case insensitive |
| E02 | different | different | yes | [9b567fc](https://github.com/calogica/dbt-expectations/commit/9b567fc) | ignore_row_if boolean logic |
| E03 | different | different | yes | [51e36d3](https://github.com/calogica/dbt-expectations/commit/51e36d3) | 0 as min_value |
| E04 | different | different | yes | [f045ee6](https://github.com/calogica/dbt-expectations/commit/f045ee6) | between logic (or -> and) |
| E05 | different | different | yes | [7e82e7a](https://github.com/calogica/dbt-expectations/commit/7e82e7a) | NULL join side |
| E06 | different | different | yes | [6b0d84e](https://github.com/calogica/dbt-expectations/commit/6b0d84e) | set logic |
| E08 | equivalent | equivalent | yes | [36e0f65](https://github.com/calogica/dbt-expectations/commit/36e0f65) | show group_by columns in output |
| E09 | different | different | yes | [1dd8bd6](https://github.com/calogica/dbt-expectations/commit/1dd8bd6) | integer division |
| U05 | equivalent | equivalent | yes | [15ad99d](https://github.com/dbt-labs/dbt-utils/commit/15ad99d) | coalesce only on displayed count columns; diff_count already null-safe (judgement label) |
| U40 | different | different | yes | [fbe2167](https://github.com/dbt-labs/dbt-utils/commit/fbe2167) | except list matched as substring of its string form |
| A01 | different | different | yes | [49d3479](https://github.com/dbt-labs/dbt-audit-helper/commit/49d3479) | conflicting_values logic: one side NULL |
| A02 | different | different | yes | [d26a841](https://github.com/dbt-labs/dbt-audit-helper/commit/d26a841) | null_in_a/null_in_b exclude rows with missing primary key |
| R01 | equivalent | different | **NO** | [e2f5a71](https://github.com/dbt-labs/dbt-utils/commit/e2f5a71) | refactor mutually_exclusive_ranges |
| R02 | equivalent | equivalent | yes | [4aa1387](https://github.com/calogica/dbt-expectations/commit/4aa1387) | refactor uniqueness tests |
| R06 | equivalent | equivalent | yes | [22cb54c](https://github.com/calogica/dbt-expectations/commit/22cb54c) | refactor get_select grouping |
| U50 | different | different | yes | [be74299](https://github.com/dbt-labs/dbt-utils/commit/be74299) | pruning with limit 1 breaks the per-group check (revert) |
| U51 | different | different | yes | [53f8352](https://github.com/dbt-labs/dbt-utils/commit/53f8352) | ties on lower bound ordered by upper bound |
| U52 | different | different | yes | [5abb160](https://github.com/dbt-labs/dbt-utils/commit/5abb160) | except matched case-insensitively |
| U53 | equivalent | equivalent | yes | [3da9568](https://github.com/dbt-labs/dbt-utils/commit/3da9568) | log whole failing row instead of one column |

## Current-code run (8 Dec 2026, duckdb 1.5.6, sqlglot 30.8.0)
`results_untuned.csv` stays the frozen first run. `results_current.csv` (versions recorded per row) is the same 32 cases on current main: **22/23 caught, 1/9 controls flagged**; the only verdict that moved is **U20, now caught** (string-literal harvesting from PR 77, a change made after the first run, so the 22/23 is not untuned). The label-as-written misses are now U26 and the R01 control (see the relabelling note above). CI compares against `results_current.csv`.
