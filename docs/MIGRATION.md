# Migration mode: check a query ported from one engine to another

```
fixwitness migrate old.sql new.sql --schema schema.sql --old-engine postgres --new-engine duckdb --ordered
```

Each query runs **as written on the engine it was written for**, on the same generated inputs (NULLs, zeros, ties, case variants, int64
extremes, rounding ties, month ends ...). The answer is `equivalent`, or `different` with the smallest input, both outputs and a category
(integer vs decimal division, NULL ordering, rounding, error on one engine ...) plus advisory hints from the query text.

| `--old-engine` / `--new-engine` | What happens |
|---|---|
| `duckdb`, `sqlite`, `postgres` | **Executed** natively. Postgres uses a throwaway local server (needs `psycopg` and the PostgreSQL server binaries) or `FIXWITNESS_PG_DSN`. |
| anything else (`snowflake`, `bigquery`, `spark` ...) | **Simulated**: translated by sqlglot, run on DuckDB. The record and the text output say so. Not the vendor engine. |

A new query that errors where the old one runs is reported as a difference (that is a migration finding). A broken old query is an `error`.
`--proof FILE` saves a replayable record; `--replay FILE` re-runs it. Evidence and limits: [benchmark/migration_engines/RESULTS.md](../benchmark/migration_engines/RESULTS.md)
(untuned: 22 of 34 pitfalls caught, 11 of 40 controls flagged; after fixes 30 of 30 and 0 of 33, tuned, same-author cases).
