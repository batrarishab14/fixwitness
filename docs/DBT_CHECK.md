# Check a dbt change: `fixwitness dbt`

`fixwitness dbt` (long name `dbt-check`) compiles your project and its base with your own dbt, and answers per model:
**different** (with the rows and a dbt unit test), **same** (no difference on the generated inputs) or **unverified**
(with the reason; not a pass).

```
pip install '.[dbt,dialects]'          # from a checkout; fixwitness is not on PyPI
fixwitness dbt                         # this folder against git HEAD
fixwitness dbt --base origin/main      # against a branch
fixwitness dbt --state prod-target     # against a saved target/ folder
```

## Column types
After the compile, `dbt docs generate` reads the column names and types of your sources and seeds (no rows), so the
generated inputs fit your real columns and the unit tests run. The relations have to exist in the target you compile
against; where they do not, types are inferred from the SQL and the output says so. `--catalog FILE` uses your own
`catalog.json`, `--no-column-types` skips this.

## Your dbt tests
`unique`, `not_null` and `dbt_utils.unique_combination_of_columns` tests on sources and seeds are read as facts about your data: a
difference that only shows on rows they forbid does not fail the check, and the answer names the test it relied on.

## Postgres projects
Generated inputs run on DuckDB by default, and fixwitness gives no answer where Postgres differs. Point it at a
**throwaway** Postgres and both sides run there as written (`pip install '.[dbt,dialects,postgres]'`, plus
`dbt-postgres` for the compile):

```
fixwitness dbt --postgres-url postgres://postgres@localhost:5432/postgres     # password from PGPASSWORD
```

Generated rows go into temporary tables that are rolled back. In the GitHub Action, set `postgres-url`.

## When a model gets no answer the first way
By default each changed model is checked with its upstream models inlined, down to your sources. Where that gives no
answer (too deep, a column type that cannot be inferred, unsure), the model is checked on its own, as dbt compiled it,
against the tables it reads. The answer says so. A **different** found this way is on rows of those tables, which your
upstream models may never produce. `--no-direct` turns this off.

## In a coding agent
The MCP server's `check_edit` sends a Jinja model of a dbt project through this same check. Set
`FIXWITNESS_POSTGRES_URL` for Postgres projects.

## Macros that read a table while compiling

Some packages ask the database for a table's columns while compiling (`adapter.get_columns_in_relation`). If that
table is not built, the macro renders each column as `cast(null as ...)` and the check has nothing to compare.

`fixwitness dbt-check --build-upstream` first runs `dbt run` on the models that the changed models read, then
compiles. This writes to your profile's target, so use a development or throwaway one. It is off by default.
