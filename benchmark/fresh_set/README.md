# Fresh set (F01-F06): untuned run

Run: `python benchmark/fresh_set/run.py` (SQL via `sqlequiv`, 200 inputs, seed 1337, about 1 minute). Output: `results_untuned.csv`.
Cases and labels were committed before the first run (see git history). Nothing in `src/` was changed. `benchmark/realrepo/holdout.csv` was not read.
Sources were found by web search on 7 Dec 2026 and none overlaps market23 or documented_extra. All 6 are real GitHub issues.

## Result (one run, untuned)
| | Count |
|---|---|
| Bug cases (old/new SQL pair) | 6 |
| Caught | 5 of 6 |
| Controls flagged | 1 of 6 (F05c) |

- **F05c is my labelling error, not a tool false alarm.** The control `not (d >= next_start)` is NULL when `next_start` is NULL, so it drops the row the "fix" keeps. The tool's counterexample (1 row vs 0 rows) is right. Correct reading: 5/6 caught, 0 of 5 valid controls flagged. I left the label as written so the file shows the untuned run.
- **Missed F04** (`get_url_parameter` matches `msg=` for parameter `g`): the text input pool never produces a string containing `g=`, so the two versions never differ. Same family as the earlier empty-string gap: the generator has no way to produce strings that contain the pattern a query searches for. Not fixed here (would make this a dev set).
- Caught: F01 duplicated zero-length ranges (dbt-utils #981), F02 ties in most-common-value (dbt-expectations #258), F03 NULL in a non-key column loses rows in deduplicate (dbt-utils #814), F05 NULL next_schedule_start (dbt_zendesk #131), F06 duplicate rows from one-to-many app names (dbt_apple_store #15).

## Limits (read before quoting)
- n = 6. 5 of 6 has a wide interval (roughly 36% to 99% at 95%); it does not replace the 7 of 13 from documented_extra. Pooled untuned SQL cases: 12 of 19 (63%).
- Same author wrote the SQL renderings and the tool. The sources rarely show the SQL: F04 and F06 SQL are entirely our rendering; F01 and F03 are simplified from the issue's description.
- 5 of 6 come from dbt package issues, so the set is narrow in source.
- Version-diff and schema/config modes were not measured. Three version-diff candidates (pandas #43380 Decimal groupby sum, pandas #44824 rolling cov on a MultiIndex, pandas #58133 groupby.apply return type) need Decimal objects, MultiIndex or custom apply functions that the generator does not produce, so they cannot be run as written. Schema/config cases still rest on hand-built manifests.
- Out of scope, not counted: dbt-utils #875 (Databricks decimal precision), dbt-core #7595 (compile-time sqlparse bug), a Snowflake implicit-cast failure.

## What would give outside-credible evidence (beyond a few proof points)
1. **Cases chosen by someone else**: ask a maintainer or user to nominate bugs before we see them, or pre-register the search query and take every hit (no cherry-picking). Needs owner OK to contact anyone, so not done.
2. **Real fix commits mined mechanically**: take merged "fix" PRs in dbt-utils, dbt-expectations, Fivetran packages; run the tool on the actual before/after SQL from git. Real SQL, no rendering, and hundreds of cases rather than 6.
3. **Mutation testing on real repos**: inject known bugs (flip `>=`, drop a join condition) into public dbt projects and report catch rate against equivalent refactors as controls. Already partly in `benchmark/mutation`.
4. **Frozen holdout with a recorded hash**, run once per release, number published whatever it is.
5. **Independent reproduction**: one outside person runs the benchmark from a clean checkout and posts the numbers.
6. **A confirmed new bug found in someone else's code and accepted by the maintainer** (parked: upstream filing is on hold).

## Current-code run (7 Dec 2026, after PR 77)
`results_untuned.csv` stays the frozen untuned run above (5 of 6; F04 missed). `results_current.csv` is the same cases on current main (duckdb 1.5.6, sqlglot 30.8.0, versions recorded per row): **6/6 caught, 1/6 controls flagged (F05c, the labelling error)**. F04 is now caught because PR 77 made the generator harvest string literals from the queries, a change made after this set was run, so 6/6 is not an untuned number. CI (`scripts/check_benchmark_numbers.py`) compares against `results_current.csv`.
