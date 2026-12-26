# Changelog

## 0.6.0 (not yet published to PyPI)

- `fixwitness check`: every changed file, checked the way that fits it (dbt, SQL, pandas, Polars, PySpark, scripts).
- `fixwitness verify`, `sql-equiv` and `equiv`: old against new, with the smallest input where they differ.
- `fixwitness dbt-check`: same, different or unverified for every changed and downstream model, with a dbt unit test
  for each difference.
- `fixwitness upgrade pandas|polars|duckdb|postgres`: the same code under an old and a new version.
- `check-edit` and `check-edits` for AI coding agents, an MCP server, a GitHub Action and a pre-commit hook.
- Snowflake and BigQuery SQL through sqlglot, with notes on where the result may not transfer.
- Replayable proof records.
- `check-edit --from-tests`: old and new compared on the arguments your own tests pass to the function.
- Postgres SQL checked on a local Postgres, Databricks/Spark SQL on a local Spark, SQL written inside Python files.
- A check can no longer compare an already imported package's copy in place of the repository's file.
- dbt's cross-database macros are rendered in the project's own dialect (Snowflake, BigQuery, Postgres, Redshift,
  Databricks), and two queries that both fail because of their own text now come back unverified, not the same.
- The PyPI distribution name is `fixwitness-data`. `pip install fixwitness` installs a different, unrelated project.
- Postgres SQL runs on a real local Postgres and Databricks/Spark SQL on a local Spark (`--postgres-local`,
  `--spark-local`), and SQL written inside Python files (Airflow operators, database hooks) is checked:
  [docs/SQL_ENGINES.md](docs/SQL_ENGINES.md).

## 0.4.0 (23 November 2026)

First public release.
