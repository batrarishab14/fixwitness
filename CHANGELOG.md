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
- dbt's cross-database macros are rendered in the project's own dialect (Snowflake, BigQuery, Postgres, Redshift,
  Databricks), and two queries that both fail because of their own text now come back unverified, not the same.
- `dbt-check` and `dbt-impact` now read `unique` and `not_null` tests on dbt sources, not only on seeds, and generate
  more inputs (keys, repeated patterns and delimiters, half values). Projects with source tests can take longer.
- The PyPI distribution name is `fixwitness-data`. `pip install fixwitness` installs a different, unrelated project.

## 0.4.0 (23 November 2026)

First public release.
