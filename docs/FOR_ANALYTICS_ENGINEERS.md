# fixwitness for analytics engineers (one page)

Status: draft written 30 Nov 2026. Claims about other tools are limited to what two public pages said when fetched; everything else is marked
**not verified**. Nothing here was posted or sent to anyone.

## Who has the problem
Anyone who rewrites a model and must show the numbers did not change: a warehouse migration (e.g. Snowflake to Databricks SQL), a refactor of a
dbt model, a pandas script ported to Polars. The failure that hurts is the silent one: the job runs, counts match, a column is subtly wrong.
(The example in this repo: `datediff` argument order flips every duration's sign while row count 3 vs 3 and total 7 vs 7 match.
Databricks' two-argument `datediff` being `datediff(end, start)` is documented in the example's SQL comment; the vendor docs page could not be
fetched from this environment, so it is **not verified here against Databricks' own documentation**. Source: examples/migration_dialect/sla_databricks.sql.)

## How people check today
- **Row counts and totals.** The simplest check; it is what `examples/migration_dialect/reconcile.py` imitates. It passes the demo bug. That the
  practice is common in migrations: **not verified** (no public source fetched).
- **Compare the old and the new table.** dbt-audit-helper "generates a row-by-row comparison of two queries, as well as summary stats of added,
  removed, identical and modified records", and requires "a unique key (unique and never `null`) in both tables"
  (https://github.com/dbt-labs/dbt-audit-helper, fetched 30 Nov 2026). Datafold's open-source data-diff was described as "Compare datasets fast,
  within or across SQL databases"; its repository "was archived by the owner on May 17, 2024" and says "Datafold is no longer actively supporting or
  developing open source data-diff" (https://github.com/datafold/data-diff, fetched 30 Nov 2026).
- **Other tools** (Datafold's hosted product, SQLMesh table diff, Recce, dbt unit tests): **not verified**. Their documentation hosts were not
  reachable from this environment. Do not describe them in a post until someone reads their docs.

## What fixwitness adds (and where it overlaps)
These tools compare data that already exists in two places. fixwitness does not need the new version to have run on your data: it runs the old
and the new code on generated edge-case inputs (NULLs, repeated keys, case and whitespace variants, boundary values) built from a small sample, and
reports the smallest input where outputs differ. Use a data-diff tool when you have both full tables; fixwitness is meant for the earlier moment
(before the new code has run on production data) and for inputs your sample does not contain. They are complementary, not competing; the
statement that existing tools cannot do this is **not verified** and is not made.

## What the evidence is
- Demo: FAIL on the wrong rewrite (111 valid inputs differ), PASS on the correct one (114 of 114). Re-run 13 Dec 2026 (Python 3.12, duckdb 1.5.6, sqlglot 30.8.0).
- Real packages (116 Fivetran dbt releases): the earlier catch counts could not be reproduced by a command and are no longer quoted; see benchmark/BASELINE.md for the measured SQL sets
  (study/RUN15_COMPARISON.md, benchmark/realrepo/holdout.csv, results.csv on branch `study-results-run33`).
- Not measured: how it compares with the tools above on the same task; any user's time saved; dbt upgrade checks on real production projects (the mechanism exists for DuckDB and reproduced one engine-version difference).

## Limits
Not a proof. Misses bugs whose rows are absent from the sample (the real-package study found this to be the main reason for missed bugs). SQL is translated to
DuckDB with sqlglot, not run on Snowflake or Databricks. No outside users yet.
