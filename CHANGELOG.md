# Changelog

## 0.6.0 (not yet published to PyPI)

- Python checks: `--from-tests` sees through decorators that do not use `functools.wraps` and compares objects that hold
  nothing; the old copy of the tree now gets the working tree's built extension modules when the edit leaves their
  sources alone.
- `equiv` / `check-edit`: a function of `returns` or `prices` now gets inputs without a schema: a series with one row per
  day, and on every second input a table of two.
- A newly passed argument is now one of the parts broken on purpose, and `--from-tests` does not answer "same" when a
  statement only moved.
- `check-edit --from-tests`: `zip`, `map` and similar results are compared by their items, random generators by their
  state, and deeply nested values no longer count as uncomparable.
- `check-edit --from-tests`: "same" now needs test calls that could have shown a difference. Each changed part is
  broken on purpose and the recorded calls are replayed; if none notices, the answer is unverified and names the part.
  Two-level indexes can be compared, a tracked but deleted test file no longer crashes the run, and an unverified
  Python answer mentions the flag.
- `equiv` / `check` (pandas, Polars): "no difference" now needs inputs that could have shown one. Richer random tables are
  tried, then each changed part is broken on purpose; if no input notices, the answer is inconclusive and names the part.
  Some harmless rewrites that were answered PASS are now inconclusive for that reason.
- `dbt-check` / `dbt-impact`: a query that differs only in comments, spacing or an optional `outer` or `inner` join keyword is the same without running it.
- `dbt-check` / `dbt-impact --unit-tests`: the dbt unit tests now work for models whose macros read the warehouse's columns (`overrides: macros:`), incremental and ephemeral models, new or changed parents, and edits that only add or remove columns; given rows carry their types. When dbt cannot run such a test, none is written and the reason is given. On 60 real commits not used for the fixes, the test passes on the old model and goes red on the new one for 34 of 45 different models on DuckDB and 38 of 52 on Postgres.
- `dbt-check`: a model that branches on the dbt command (`flags.WHICH`) is now read as `dbt run` builds it, not as
  `dbt compile` shows it, so it is no longer reported different for code a run never executes, and a change inside the
  run branch is no longer missed. Where that SQL cannot be rendered the model is unverified, and no unit test is written
  for such a model. Unit tests also fit 32-bit float columns, and Postgres column types of parent models computed by the check.
- dbt unit tests are now written for more models whose template is steered by a macro that reads the warehouse (a
  column list looped over, an `{% if %}` on whether a table exists, `dbt_utils.star` inside a block): `dbt-check` notes
  what those macros returned while it compiled, on both sides, and overrides them with it.
- A check stopped at its time limit now stops using CPU and memory, and checks of very wide models no longer run out of memory.
- `fixwitness check`: every changed file, checked the way that fits it (dbt, SQL, pandas, Polars, PySpark, scripts).
- `fixwitness verify`, `sql-equiv` and `equiv`: old against new, with the smallest input where they differ.
- `fixwitness dbt-check`: same, different or unverified for every changed and downstream model, with a dbt unit test
  for each difference. When an edit is inside `is_incremental()`, both incremental queries are compared too: a
  difference is reported; no difference stays unverified.
- `fixwitness upgrade pandas|polars|duckdb|postgres`: the same code under an old and a new version.
- `check-edit` and `check-edits` for AI coding agents, an MCP server, a GitHub Action and a pre-commit hook.
- Snowflake and BigQuery SQL through sqlglot, with notes on where the result may not transfer.
- Replayable proof records.
- Postgres projects: the check that changed query parts can be told apart now runs on schema-qualified table names, and a
  model that hits its time limit no longer affects the answers for the models after it.
- `check-edit --from-tests`: old and new compared on the arguments your own tests pass to the function.
- Postgres SQL checked on a local Postgres, Databricks/Spark SQL on a local Spark, SQL written inside Python files.
- A check can no longer compare an already imported package's copy in place of the repository's file.
- `fixwitness demo` shows one silent change from an AI-style SQL edit, with its dbt unit test. The six built-in
  script examples are `fixwitness demo --all`.
- dbt's cross-database macros are rendered in the project's own dialect (Snowflake, BigQuery, Postgres, Redshift,
  Databricks), and two queries that both fail because of their own text now come back unverified, not the same.
- `dbt-check` and `dbt-impact` now read `unique` and `not_null` tests on dbt sources, not only on seeds, and generate
  more inputs (keys, repeated patterns and delimiters, half values). Projects with source tests can take longer.
- `sql-equiv` and the checks built on it: text columns that both queries cast to a date, time or number now get values
  that cast, and rows that only empty tables produce no longer count as evidence for "same".
- `dbt-check` and `dbt-impact` no longer call a model different when only one version's compile found its table in the
  database (a macro such as `union_data` then writes `select ... limit 0`): it and its readers are unverified.
- The PyPI distribution name is `fixwitness-data`. `pip install fixwitness` installs a different, unrelated project.
- Postgres SQL runs on a real local Postgres and Databricks/Spark SQL on a local Spark (`--postgres-local`,
  `--spark-local`), and SQL written inside Python files (Airflow operators, database hooks) is checked:
  [docs/SQL_ENGINES.md](docs/SQL_ENGINES.md).

## 0.4.0 (23 November 2026)

First public release.
