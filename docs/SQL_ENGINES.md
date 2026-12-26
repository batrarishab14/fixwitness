# Which engine checks your SQL, and what it cannot show

fixwitness runs the old and the new query on generated inputs. `SAME` / `PASS` means no difference was found on
those inputs. It is evidence, not a proof. When it cannot decide it says `UNVERIFIED` / `UNSURE`, which is never a pass.

| Your SQL | Runs on | Needs |
|---|---|---|
| Postgres (`--dialect postgres`) | a throwaway local Postgres, both queries as written | `initdb` / `pg_ctl`, `psycopg` |
| Databricks, Spark (`--dialect databricks` or `spark`) | a local Spark session, both queries as written | `pyspark`, Java |
| SQL inside a Python file (Airflow operators, database hooks) | the engine of its dialect | pass `--dialect` when the code does not say |
| dbt models | see `fixwitness dbt-check` | the compiled SQL |
| other dialects (Snowflake, BigQuery, ...) | translated to DuckDB, with limits ([DIALECT_COMPAT.md](DIALECT_COMPAT.md)) | `duckdb`, `sqlglot` |

`check-edit` picks the engine for you. By hand:
`fixwitness verify old.sql new.sql --dialect postgres --postgres-local --schema schema.sql`, or `--spark-local` for
Databricks and Spark.

Give a schema (`--schema`, or `schema.sql` next to the query). Without one, column types are guessed from the SQL,
the answer says so, and more checks end with no verdict.

## Postgres

- One read-only query per file (an unchanged `DROP` / `CREATE ... AS` wrapper is allowed and not run).
- No verdict for queries that read system catalogs or server settings, call functions that depend on the time, the
  session or chance, or use your own functions or extensions.
- Your data, your indexes, your server settings and your Postgres version are not tested. The local server version
  is named in the answer.

## Databricks and Spark

- The engine is open-source Spark on your machine. No workspace is contacted, so Photon, Delta, Unity Catalog, the
  Databricks runtime version and your workspace settings are **not** tested.
- Only a fixed list of functions runs. Anything that depends on row order (`first`, `collect_list`, `row_number`
  over ties, `LIMIT` without a total order) never passes.
- A pass needs the same column names, types and rows with ANSI mode on and off, in UTC and in one time zone with
  daylight saving, and with the input rows reversed.
- No verdict for `MERGE`, Delta syntax, `read_files`, `ai_query`, streaming tables, lambdas, `PIVOT` or array, map and
  struct input columns.
- A check that passes can take tens of seconds; a difference usually shows in a few.

## SQL inside Python files

- Checked: the SQL text handed to a known operator or database call, written out in the file.
- `SAME` only when nothing else in the Python file changed. Any other Python change gives no verdict.
- No verdict for SQL built by joining strings, `.format`, or `%`; SQL returned by your own functions; custom
  operators; query parameters; `sql=[...]` lists; and Jinja other than the usual Airflow date macros.
- A new query with no old query has nothing to compare with.

Real projects often build SQL in helper functions or change Python and SQL in one commit. Expect `UNVERIFIED` there.
