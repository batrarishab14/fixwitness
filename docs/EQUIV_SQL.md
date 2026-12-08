# `fixwitness sql-equiv`: is the new SQL equivalent to the old SQL?

No sample data and no warehouse. Give it two queries and a schema:

    fixwitness sql-equiv old.sql new.sql --schema schema.sql --old-dialect snowflake --new-dialect bigquery --proof proof.json
    fixwitness sql-equiv --replay proof.json

* Schema: `CREATE TABLE` statements, or JSON `{"orders": {"id": "int", "amount": "decimal(10,2)"}}`.
* Each query is translated from its own dialect to DuckDB with sqlglot, so a migration (Snowflake to BigQuery, Postgres to Spark) is checked locally.
* Inputs are generated from the schema: empty tables, NULLs, ties, duplicated rows, boundary values, and small value pools so joins and groups collide. The same seed gives the same inputs.
* Results are compared with the shared rules in `fixwitness.equiv.types` (numbers by value, NULL = NULL, row order ignored unless `--ordered`).
* Exit code: 0 equivalent on all generated inputs, 1 different (smallest input shown), 2 error (a query unreadable, or invalid on ordinary rows).

Limits (verified by design, not by benchmark): it runs on DuckDB, so a semantic difference that sqlglot does not model (for example other collation rules, time zones, float formatting) is not seen. Integer division (Postgres, SQL Server, SQLite) and the case-insensitive default collation of MySQL and SQL Server for `=`, `<>` and `IN` are modelled (`fixwitness.semantics`); each record lists in `notes` what it modelled and what it did not. "Equivalent" from sampling means no difference on the generated inputs, not a formal proof. Before sampling, an optional proof stage (`fixwitness.sqlprove`, off with `--no-prove`) tries to show the two queries reduce to the same statement under a short list of rewrite rules that are valid on every input under SQL NULL logic; when it succeeds the verdict reads `proved equivalent (stage, rules used)` and no inputs are run, otherwise it falls through to sampling. It never says "different" and never guesses: `NOT IN` vs `NOT EXISTS` (they differ on NULLs), join changes, CTE inlining and arithmetic identities are not modelled, so they are always sampled. Measurements: `benchmark/proof_stage/README.md`. The empty string and NULL are not distinguished in generated text values.

Programmatic use: `fixwitness.equiv.sql_adapter.SqlAdapter` implements the core `Adapter` protocol; `fixwitness.sqlequiv.check_equivalence` returns the replayable record.
