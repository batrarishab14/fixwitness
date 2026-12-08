# fixwitness 0.6.0 (alpha)

fixwitness checks whether new data code (SQL, dbt model, pandas or Polars function) behaves like the old code. It generates edge-case inputs from a schema, runs both versions, and returns either a replayable proof record or the smallest input where they differ. Install: `pip install fixwitness-data` (the command is `fixwitness`).

**What is measured, and on whose cases.** All benchmark cases and labels were written by the author (with AI assistance), so these are not independent results.
- Tuned (the generator was changed after seeing misses on these sets): 32 SQL cases, 16 of 16 behaviour changes found, 0 of 16 false alarms.
- Untuned, one run on a later author-written set: 33 of 35 bugs caught, 2 of 30 false alarms (`benchmark/rivals/`); 21 of 23 fixes from real merged dbt-utils / dbt-expectations / audit-helper commits, 1 of 9 controls flagged (`benchmark/upstream_fixes/`).
- Measured only on DuckDB after sqlglot translation. Snowflake and BigQuery were not run on the warehouses.

**What it is not.** `EQUIVALENT` means no difference on the generated inputs. It is not a formal proof, and it does not compare your production data.

Built with AI assistance; reviewed and published by the repository owner. Alpha: expect rough edges. Issues welcome.
