# fixwitness

<!-- mcp-name: io.github.batrarishab14/fixwitness -->

**Checks whether an AI-written dbt or SQL edit changes your numbers, before you merge.** It runs the old and the new
version on generated edge-case inputs, shows the **smallest input where they differ**, and writes it as a dbt unit test.
No warehouse and no production data.

See it in one command (needs [uv](https://docs.astral.sh/uv/) and git):

```bash
uvx --from "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness" fixwitness demo   # not on PyPI yet
```

```text
An AI assistant tidied up a revenue query. One line changed:

  - left join orders o on o.customer_id = c.customer_id
  + join orders o on o.customer_id = c.customer_id

On today's data (every customer has an order) both versions return the same rows.
fixwitness runs both on generated inputs:

fixwitness sql-equiv: DIFFERENT - 1 rows vs 0 rows
smallest input found (typical rows):
  table customers:
    customer_id,region
    2,ab
  table orders:
    order_id,customer_id,amount
  old result:
    region,customers,revenue
    ab,1,
  new result:
    region,customers,revenue

The same rows as a dbt unit test, which fails on the edit:

unit_tests:
  - name: "fixwitness_revenue_by_region_ef7275b9"
    description: "fixwitness: the edit changes this model's output on these rows (1 rows vs 0 rows). Expected rows are the old model's output. If the change is intended, update or delete this test."
    model: "revenue_by_region"
    given:
      - input: "ref('customers')"
        rows:
          - {"customer_id": "2", "region": "ab"}
      - input: "ref('orders')"
        rows: []
    expect:
      rows:
        - {"region": "ab", "customers": "1", "revenue": null}
```

**On your own project, with no settings:**

```bash
cd your-project
uvx --from "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness" fixwitness try   # not on PyPI yet
```

`try` takes your uncommitted edit, or walks back through the history, until it finds a change it can check. It installs
your project's declared libraries in a separate environment under your user cache, uses a throwaway DuckDB profile for
dbt when there is none, and stops after 5 minutes. When nothing can be checked it says why and what to do. It runs your
project's code (and installing its libraries may run their build scripts), so use it on projects you trust.

On your own dbt project, after an edit: [`fixwitness dbt-check`](#dbt-pull-requests-one-command-three-answers) answers same,
different or unverified for every changed model. Using an AI coding agent? [Have it check its own edits](docs/AGENT_EDIT_CHECK.md).

**Limits.** PASS is evidence on generated inputs, not a proof. UNSURE and INCONCLUSIVE are never a pass: fixwitness
could not decide. See [Limits](#limits).

It also checks fixes, refactors, warehouse migrations and library upgrades in SQL, dbt, pandas, Polars, PySpark and scripts.
More: [quickstart](docs/quickstart.md), [how it works](docs/how-it-works.md), [measured results](docs/RESULTS.md).

Created and maintained by Rishab Batra.

## Quick start: check a fix to a script, query or dbt model

Copy and paste, in any folder (Python 3.11+ and git; about 10 seconds):

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "git+https://github.com/batrarishab14/fixwitness"   # PyPI name will be fixwitness-data (not yet published)
fixwitness demo --all                                             # six checks on built-in examples
mkdir try && cd try && git init -q                                # a throwaway project: a query and its sample data
printf 'id,amount\n1,5\n2,\n3,7\n' > orders.csv && echo 'select count(*) as n from orders' > count.sql
git add . && git -c user.name=me -c user.email=me@example.com commit -qm original
echo 'select count(amount) as n from orders' > count.sql           # the "fix": count only rows that have an amount
fixwitness check                                                  # FAIL: n changes from 3 to 2 on the sample itself
```

In your own repository, edit a file and run `fixwitness check`; `fixwitness doctor` says what to install for what you use.

**Try it in your browser:** the [playground](docs/playground/standalone.html) runs fixwitness's SQL cases on SQLite in your browser: paste a query and its changed version, or pick one of the eight classic silent bugs in the [bug zoo](docs/BUG_ZOO.md).

Checks that only compare counts and totals can match while the logic is wrong. Example, from [examples/migration_dialect](examples/migration_dialect):
an SLA report is moved from Snowflake to Databricks and keeps Snowflake's `datediff` argument order. Databricks' two-argument
`datediff` is `datediff(end, start)`, so every duration flips its sign.

```text
$ python reconcile.py                      # what a row-count-and-totals reconciliation sees
rows:           3 vs 3 -> match
total tickets:  7 vs 7 -> match

$ fixwitness check --before sla_snowflake.sql --after sla_databricks.sql --table tickets=tickets.csv \
      --dialect snowflake --after-dialect databricks
## fixwitness: FAIL
**The fix changes output on 111 valid inputs.**
For example: On the sample as given, `within_sla` for 'high' changes from 2 to 3 (and 5 more cells).
  row 1, avg_days_to_resolve: '1.7' -> '-1.7'
$ echo $?
1
```

The correct rewrite (`sla_databricks_correct.sql`) gives `PASS: 114 of 114 comparable valid inputs give the same output`.

```bash
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"   # PyPI release not published yet
```

| Use case | Status |
|---|---|
| SQL moved between warehouses (Snowflake to Databricks tested in the example) | works; runs on DuckDB via sqlglot, not on real warehouses |
| pandas to Polars rewrite (`--profile migration`) | works; tried on a small set written by the author |
| dbt upgrade (`--dbt-upgrade`: same project built with two pinned dbt or DuckDB versions) | works on DuckDB; reproduced one real difference (DuckDB 1.1.3 vs 2.0.1: `date_trunc` returns a DATE on one and a TIMESTAMP on the other); dbt-core 1.8 vs 1.11 gave no difference on the example project; not tested on real production projects |
| Library or engine upgrade, code unchanged (`fixwitness upgrade pandas|polars|duckdb|postgres`) | works; 6 of 8 documented release-note changes caught, 2 more reported as loud (the API was removed, so the code crashes after the upgrade) and 0 of 6 controls flagged; see [measured results](docs/RESULTS.md); PostgreSQL only run with the same version on both sides here |
| MySQL upgrade (`fixwitness upgrade mysql QUERY.sql --schema schema.sql`, 5.7 to 8.4 by default, needs Docker) | early: 9, 5, 4 and 10 of 10 documented breaks caught on four unseen sets, 0 of 40 safe queries flagged; it never reports success (no difference exits 2); see [measured results](docs/RESULTS.md) |
| PostgreSQL upgrade by image (`fixwitness upgrade postgres QUERY.sql --schema schema.sql --from 11 --to 17`, needs Docker) | early: 5 to 9 of 10 documented breaks caught on each of seven unseen sets (the latest, 9), 1 of 70 safe queries flagged on first runs (3 of the first 60 are flagged by the current version, on NaN or badly formed text); it never reports success (no difference exits 2); see [measured results](docs/RESULTS.md) |
| SQL Server compatibility level (`fixwitness upgrade sqlserver QUERY.sql --schema schema.sql --from 110 --to 160`, needs Docker) | new: on two practice sets, first runs caught 5 and 9 of 10 changes and flagged 1 and 0 of 10 safe queries; no separate final set has been run; see [measured results](docs/RESULTS.md) |
| A fix or refactor to a dbt model, SQL file or script (`fixwitness check`) | works |

**Numbers:** see [measured results](docs/RESULTS.md), with who wrote the cases and whether the tool was tuned on them.

> **What it is not.** Not a proof: it is differential testing, and a PASS means no difference on the inputs it generated.
> It misses bugs whose rows your sample does not contain.
> It does not compare your existing production tables (use a data-diff tool for that); it checks code on generated inputs.
> It does not run on real Snowflake or Databricks (SQL is translated to DuckDB, so a few warehouse functions are emulated imperfectly).

Also: it checks any automated fix (a security patch, a self-healing pipeline repair, an AI agent's edit), can run in CI with a comment
on the pull request, and runs inside a coding agent over MCP. Details below.

## Equivalence check: copy-paste quickstart

Python 3.11+. Run in any folder (about 15 seconds). The smallest input found can change when the generator changes, so your output may differ in the rows shown; the verdict and exit code are what to compare.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"   # PyPI release not published yet
cat > schema.sql <<'EOF2'
create table orders (id integer, customer text, amount double);
create table customers (customer text, region text);
EOF2
echo "select id from orders where customer not in (select customer from customers)" > old.sql
echo "select o.id from orders o where not exists (select 1 from customers c where c.customer = o.customer)" > new.sql
fixwitness sql-equiv old.sql new.sql --schema schema.sql --proof proof.json   # exit code 1: they differ
fixwitness sql-equiv --replay proof.json                                      # re-runs the record: "reproduces: different"
```

```text
fixwitness sql-equiv: DIFFERENT - 0 rows vs 1 rows
smallest input found (join keys shared, 2 rows per key in every table (fan-out); orders.customer NULL in every row):
  table orders:
    id,customer,amount
    10,,2.5
  table customers:
    customer,region
    a,x
  old result:
    id
  new result:
    id
    10
```

`NOT IN` and `NOT EXISTS` look interchangeable and are not when the compared column has a NULL. A rewrite that is the same returns
`EQUIVALENT - no difference on N generated inputs` (the count varies by query; 210 in the run below) and exit code 0. Try it: `fixwitness sql-equiv new.sql left.sql --schema schema.sql`, where `left.sql` holds `select o.id from orders o left join customers c on c.customer = o.customer where c.customer is null` (a `NOT EXISTS` and an anti-join are the same; `NOT IN` is not).
For a migration add `--old-dialect snowflake --new-dialect bigquery`. Exit codes: 0 equivalent, 1 different, 2 error.
Snowflake and BigQuery SQL is run on DuckDB after translation, not on the warehouse; results carry a `dialect transfer:` note listing where that may differ. What was measured and what was not: [docs/DIALECT_COMPAT.md](docs/DIALECT_COMPAT.md).

**Postgres:** `fixwitness verify old.sql new.sql --dialect postgres --postgres-local` runs both queries, as written, on a throwaway Postgres that fixwitness creates and deletes (needs `initdb`/`pg_ctl` installed and `pip install "psycopg[binary]"`). You give it no server, so it cannot touch your data. It executes one read-only query per file, and answers PASS only when both queries succeed on at least 20 inputs, return rows on at least 3, agree with the rows reversed, and every changed part was exercised. If the new query reads a differently named table in place of an old one, it is checked as if both hold the same rows, and agreement is then not a PASS. Without `--schema`, column types are guessed from the SQL and the output says so. `--schema` can also be a folder: the CREATE TABLE statements in its `.sql` files are used. For `{{ ds }}` and similar, give a value with `--var ds=2026-01-31`; the verdict is then for that value only. Comments, grants and owner changes beside a view are not run. Queries that read the clock, or build an array with no ORDER BY, are refused unless you opt in: `--freeze-clock` runs them at five fixed moments, and `--ignore-array-order` compares the contents of arrays returned as columns. Both are weaker checks, and every answer that used one says so. If your queries call functions your repository defines, pass `--postgres-setup sql/functions/` (files or folders; only function, type and domain definitions are run). If one version writes `orders` and the other `sales.orders`, pass `--search-path sales`; without it an agreement is not a PASS.

**SQL Server:** `fixwitness verify old.sql new.sql --engine sqlserver --schema tables.sql` starts a SQL Server in a throwaway Docker container (`pip install pymssql`), runs both scripts as written on the same generated rows, and compares the result sets and the tables each leaves behind, column types included. Scripts may hold several statements, temporary tables and templates: give template values with `--var NAME=VALUE`. PASS normally needs both scripts to run on at least 10 inputs, the old one to give at least 3 different outputs, and no input, the empty ones included, to tell them apart. It is not a proof. Column types are compared exactly for tables, temporary ones included on SQL Server, and only broadly for result sets. Tables no file defines, such as temporary tables from an earlier step, are guessed from the server's errors on SQL Server and MySQL, and the answer says so. `--engine mysql`, `oracle` and `db2` run the same way but are less tested. `--engine-url` uses a server that is already running: the scripts run under a new login that can only touch the test database, so the login in the URL must be able to create one. Db2 logins cannot be limited that way, so Db2 takes no URL. Still prefer a test server. With `--dialect tsql`, `--schema` and `--engine-url sqlserver://...` (or `FIXWITNESS_ENGINE_URL`), `verify` runs both queries on that SQL Server.

**Which engine runs your SQL** (Postgres, Databricks and Spark, SQL inside Airflow DAGs, other dialects) and what each cannot show: [docs/SQL_ENGINES.md](docs/SQL_ENGINES.md).

**What it is not.** `EQUIVALENT` means no difference on the generated inputs; it is not a formal proof. SQL runs on DuckDB after sqlglot
translation, so differences that live in a warehouse's own semantics can be missed. It does not compare your production tables.

### `fixwitness equiv`: the changed file against git (one table in, one table out)

`sql-equiv` takes two files and a full schema. `equiv` takes the changed file, finds the old version in git (`--base`, default `HEAD`) and picks the
adapter for the file type (SQL, and pandas as `file.py:function`). The input columns come from `--schema` or a `--sample` CSV.
For example:

```bash
git init -q && echo "select customer, count(*) as n from orders group by customer" > q.sql
git add . && git commit -qm base                                    # the old version
echo "select customer, count(amount) as n from orders group by customer" > q.sql   # the "refactor"
fixwitness equiv q.sql --schema "id=int,customer=str,amount=float"  # exit 1; writes .fixwitness/equiv-record.json
fixwitness equiv --replay .fixwitness/equiv-record.json             # prints "reproduced", exit 0
```

```text
FAIL: q.sql vs HEAD on 50 generated inputs (sql)
smallest differing input (1 rows): columns ['id', 'customer', 'amount']
  [-1, 'b', None]
difference: value differs in column n: 1 -> 0
```

Exit codes: 0 PASS, 1 FAIL, 3 INCONCLUSIVE (for example no schema given), 2 usage error. Kinds for `--schema`: int float str bool date timestamp decimal.
With a PASS the record holds a digest of the inputs and both outputs, so a replay is only "reproduced" if the same digests come back.

- **MCP:** the `verify_change` tool (arguments `path`, optional `base`, `schema`, `sample_path`, `n`, `ordered`) runs the same check from a coding agent.
- **Python (pandas, Polars) `verify`, what it claims:** it runs both versions on generated inputs and reports FAIL_DIVERGENCE with a smallest input, or PASS meaning *no difference found on the generated inputs* (not a proof). It works best on functions that take one DataFrame and whose columns are given (`--schema` or a module `SCHEMA = {...}`) or visible in the code. Anything it had to invent (extra arguments, a second frame, guessed columns) is printed as `limit:` lines; between pandas and Polars, lists of records, arrays, single values and points in time are built from the generated table; `FILE.py:FUNCTION` picks one function of a file; parameters it cannot invent (dicts, callables) need `FIXWITNESS_ARGS = {"param": value}` in the module or the result is UNSURE.
- **GitHub Action:** `mode: equiv` with `path:` and optional `schema:` runs it in CI (see `action.yml`).

`fixwitness check`, below, checks fixes to dbt models, scripts and pipelines.

## Check one change: `fixwitness verify`

`fixwitness verify OLD NEW` compares two standalone `.sql` files, or two standalone `.py` files, with no dbt project and no git repository. For SQL it infers the table schemas from the queries (or reads `--schema FILE`, `CREATE TABLE` statements) and runs both queries on generated inputs in DuckDB. For Python it compares the old and new function on inputs built from `--schema 'id=int,customer=str,amount=float'`. `fixwitness verify --help` lists every option.

Output below is from Python 3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2, using the `old.sql`, `new.sql` and `schema.sql` of the quickstart above. Nothing is shortened except blank lines.

```bash
fixwitness verify old.sql new.sql --schema schema.sql --proof proof.json --emit-repro repro.sql   # exit code 1
```

```text
fixwitness verify [FAIL_DIVERGENCE]: DIFFERENT - 0 rows vs 1 rows
smallest input found (join keys shared, 2 rows per key in every table (fan-out); orders.customer NULL in every row):
  table orders:
    id,customer,amount
    10,,2.5
  table customers:
    customer,region
    a,x
  old result:
    id
  new result:
    id
    10
reproducer written to repro.sql: run `duckdb < repro.sql`
```

`repro.sql` needs no fixwitness: it holds the DDL, the failing rows, both queries and an `EXCEPT ALL` diff.]`.) Without `--schema` the schema is inferred and an extra line says so (for example: `note: schema INFERRED from the SQL (not from your real tables): customers(customer text); orders(customer text, id integer)`).

Python, with the two files in the folder (`total` is the function in both; `old.py` sums per `id`, `new.py` takes the mean):

```bash
pip install pandas   # the install line above does not include it; without it this prints "no registered adapter handles this file"
fixwitness verify old.py new.py --schema 'id=int,customer=str,amount=float' --proof pyproof   # exit code 1
```

```text
fixwitness verify [FAIL_DIVERGENCE]: FAIL: new.py vs None on 82 generated inputs (pandas)
smallest differing input (1 rows): columns ['id', 'customer', 'amount']
  [0, '', None]
only when the data can hold a null: needs a null in column amount (if that column is never null, this difference cannot happen)
difference: value differs in column amount: 0.0 -> nan
```

(`vs None` is how the current version prints a pair of files; it is not a git base.) The same file against itself prints `fixwitness verify [PASS]: PASS: old.py vs None on 82 generated inputs (pandas)` and a `proof digest`, exit code 0.

### What each outcome means

`fixwitness verify --help` lists the same statuses.

| Status (kind) | Exit code | What it means | What it does not mean | What to do |
|---|---|---|---|---|
| `PASS` (SQL, Python) | 0 | No difference on the generated inputs. | A formal proof for all inputs. A SQL PASS prints `This is evidence on generated inputs, not a formal proof` unless the proof stage proved the two identical. | Ship it, or keep the record (`--proof`). |
| `FAIL_DIVERGENCE` (SQL), `FAIL` (Python) | 1 | OLD and NEW gave different output on at least one generated input. | Which of the two is right for your business. The difference may be the intended change. | Read the smallest input; for SQL run `repro.sql` (`--emit-repro`). |
| `ORDER_DIVERGENCE` (SQL) | 1 | OLD and NEW return the same rows on every generated input, but in a different order on at least one (for example `ORDER BY id` became `ORDER BY id DESC`). The smallest input and a reproducer are written as for a divergence. | That the rows differ. If row order does not matter to you, it is harmless. | Decide whether the order is part of the contract. |
| `NEEDS_SCHEMA` (SQL) | 2 | The schema could not be inferred (for example `select * from orders`) or the SQL could not be read, so nothing ran. | That the SQL is wrong. | Pass `--schema schema.sql` (`CREATE TABLE` statements). |
| `UNSURE` (SQL) | 2 | A dialect gate refused to give a verdict on purpose (for example `QUALIFY`, JSON or array functions, integer division, `ORDER BY` with `LIMIT` and no `NULLS FIRST/LAST`), and nothing ran. Also a query that errors on the generated inputs. | A pass or a fail. | Rewrite the construct, or test on your own engine. |
| `INCONCLUSIVE` or an error (Python) | 2 | The engine gave no PASS or FAIL (any verdict other than `PASS` and `FAIL` exits 2), for example no adapter handles the file (for example: `INCONCLUSIVE: no registered adapter handles this file` for a `.py` file that does not import pandas, polars or PySpark). | A pass. | Read the message; `--json` prints the full result. |
| Usage error (both) | 2 | A file is missing, or the two files are not both `.sql` or both `.py`. | | Fix the command. |

**`WARN_FINOPS` lines.** When a check ran, the output can carry advisory lines, `CROSS_PRODUCT`, `FAN_OUT` or `DROPPED_PARTITION_FILTER`, that measure the row counts of the joins on the generated inputs. They never change the status or the exit code. Example: `fixwitness verify new.sql left.sql --schema schema.sql` (the NOT EXISTS and anti-join pair of the quickstart) prints `PASS` with `WARN_FINOPS FAN_OUT: new query introduces join row amplification (2.5x vs 0.5x in old) ...`, exit code 0.

Example output for the SQL statuses:

```text
fixwitness verify [PASS]: EQUIVALENT - no difference on 210 generated inputs
fixwitness verify [NEEDS_SCHEMA]: UNVERIFIED - nothing was run: SELECT * over orders and its columns are not documented in the manifest or readable from its model. Fix: add the columns to the model's yml or pass --schema FILE (...)
fixwitness verify [UNSURE]: UNVERIFIED - nothing was run (dialect gate, no verdict on purpose): QUALIFY: tie and NULL handling differ between warehouses; ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: NULL ordering differs between engines
```

### Limits and what is not supported

- **Not a formal proof by default.** SQL runs 200 generated inputs with seed 1337 (`--max-cases`, `--seed`) unless the proof stage proves the queries identical (`--no-prove` always samples).
- **DuckDB, not your warehouse.** With `--dialect` the SQL is translated by sqlglot and run on DuckDB; the dialect gate returns `UNSURE` for constructs known to differ.
- **Row order is ignored** unless you pass `--ordered`.
- **Limited dbt Jinja.** `verify` turns `ref()`, `source()` and `config()` into the bare table name, so `select id from {{ ref('orders') }}` runs. Other Jinja, such as `{% if %}`, macros or `{{ this }}`, returns `NEEDS_SCHEMA` and names what could not be rendered. Use `fixwitness check` for whole dbt projects.
- **Python options.** `--dialect`, `--max-cases`, `--seed`, `--no-prove` and `--emit-repro` are read only on the `.sql` path; `--schema`, `--ordered`, `--proof` and `--json` work on both. The Python check needs the functions to be in a file a pandas, Polars or PySpark adapter recognises.
- **Replay.** `verify` has no `--replay` option. Replay a SQL proof with `fixwitness sql-equiv --replay proof.json` (for example: `reproduces: different (0 rows vs 1 rows)`, exit 0). Replay a Python record with `fixwitness equiv --replay pyproof/equiv-record.json` (for example: `reproduced`, exit 0); it takes the file, not the folder.
- **Measured results:** [docs/RESULTS.md](docs/RESULTS.md).

## Airflow files

```bash
fixwitness airflow old_dag.py new_dag.py
```

Reads the SQL strings of both files without importing or running them, runs the changed statements on a throwaway Postgres (needs `initdb`, `pg_ctl` and `pip install 'psycopg[binary]'`), and prints the input rows on which old and new differ. Table definitions come from `--schema` or are inferred from Postgres's errors. `--setup .` loads the functions and table definitions of your own project from its .sql files; PostGIS is used when it is installed and the SQL needs it. A function the files call but do not define gets a stand-in, so an edit elsewhere in the statement can still be checked; when the edit changes the call itself (name or arguments), only the statements are listed. When one version writes a table that the other file names but is not seen to write, the statements are listed rather than called different. Statements written for another database, or put together while the file runs, are listed without rows. So are the statements when one version adds a schema to a table name, which may or may not be the same table. A statement written in only one of the two files is not compared; it is listed as "Written only in the old file" or "Written only in the new file", with the rows it writes or returns. That is about the text of the files: the other file may still run it from a module or a file that is not read. The current time is fixed while statements run; rows that still change from run to run give no verdict. A value the file fills in while it runs, or a `:name` parameter, is given a made-up one, listed under `Assumed`; an edit that changes which of them is used is listed as statements. Exit code 1: a difference. Exit code 3: no verdict, or only the list of statements that changed. It never answers "same": unchanged statements are not run, and finding no difference on generated rows proves nothing. If the SQL read is the same, it names differences in the schedule, tasks, task settings and task order (`SETTINGS_CHANGED`); a setting whose value cannot be worked out from the file is reported as "written differently". Postgres SQL only.

## One command for the whole change

```bash
fixwitness check          # in a git repo: every file you changed, against HEAD (or --base main)
```

Each changed file is checked the way that fits it. The sample data is found by name:

| Changed | Checked as |
|---|---|
| A file in a **dbt project** | The project built and compiled by dbt itself (with `dbt-duckdb`, or your warehouse's adapter with `--warehouse`), so macros and packages work; seeds are the sample tables, with the column types dbt gave them; a dbt package is built through its `integration_tests/` project; the every model downstream of the change (staging and intermediate ones too) is compared, and your dbt tests are used as rules on the inputs |
| A **`.sql`** query | Its tables are the data files named after them (`orders.csv` for `orders`) |
| A **pandas, polars or PySpark** function that changed | Called with the data files named after its parameters; each side uses the library it imports |
| A **script** that reads CSV, JSON, JSON Lines or Parquet | Run on the sample next to it |
| Docs, data, config, tests | Listed as not checked, with the reason |

```
$ fixwitness check
## fixwitness: FAIL (3 checks)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `etl/revenue.py: revenue()` | dataframe | PASS 99/100 | 282 inputs gave the same output |
| `jobs/events.py` | script | **FAIL** | If a record has no `status` key, the fix fails (KeyError: 'status') while the original runs. |
| `models/revenue.sql` | sql | **FAIL** | If an `orders` row has an empty `amount`, `orders` for 'east' changes from 1 to 0. |

Not checked: `README.md` (not code)
```

Here `jobs/events.py` changed `e.get("status")` to `e["status"]`, and `models/revenue.sql` changed `count(*)` to `count(o.amount)`. Neither shows on today's data.

**Every finding comes with its evidence.** fixwitness shrinks each difference to the fewest rows that still show it, explains it in a sentence, and writes a runnable reproduction (`.fixwitness/<check>/repro/<case>/`: the input, both outputs and the commands to re-run each side). `report.html` puts it together for everyone who decides on the change: the decision first, then what could go wrong, then the evidence and how it was checked. If a difference is intended, mark it (`fixwitness accept`, or the button in `fixwitness ui`) and the next run reports it as reviewed.

One file or a pair of files also works:

```bash
fixwitness check etl/clean_amounts.py            # one file: HEAD vs. your working copy
fixwitness check models/revenue.sql --table orders=seeds/orders.csv --table customers=seeds/customers.csv
fixwitness check --before old.py --after new.py --sample data/sample.csv
```

## dbt pull requests: one command, three answers

`fixwitness dbt-check` compiles your dbt project and its base (git `HEAD`, `--base REV`, or a saved `--state DIR`), and says
for every changed model and every model downstream of it: **same**, **different** or **unverified**. For each *different*
model it writes a dbt unit test (dbt 1.8+ `unit_tests:` YAML) with the rows that show the difference and the old model's
output as expected, so the test fails on the edit. Commit it to keep the old behaviour, or delete it if the change is intended.

Try it in under 5 minutes on a fresh machine (Python 3.11+, git), on the small sample project in `examples/tiny_shop`:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness" dbt-duckdb
git clone --depth 1 https://github.com/batrarishab14/fixwitness fw && cd fw/examples/tiny_shop
cp ../tiny_shop_edits/orders__f2.sql models/marts/orders.sql     # an AI edit that quietly drops some orders
fixwitness dbt-check
```

It prints one line per model, for example `different  orders (edited): 1 rows vs 0 rows` and
`dbt unit test: .fixwitness/unit_tests/fixwitness_orders.yml`. Check the test with dbt itself:

```bash
cp .fixwitness/unit_tests/fixwitness_orders.yml models/marts/
dbt seed && dbt run --empty && dbt test --select test_type:unit    # FAIL on the edit
git checkout models/marts/orders.sql && dbt run --empty && dbt test --select test_type:unit   # PASS on the old model
```

On your own project: run `fixwitness dbt-check` in the project folder after editing (it uses your profile to compile only;
models never run on your data). It stops checking after 600 seconds (`--time-limit`, 0 for no limit) and reports the
answers reached; the other models are unverified. Exit code 0 same, 1 different, 2 unverified. *Unverified* is never a pass: the line says
what is missing. For an incremental model whose
edit is inside `is_incremental()`, it also compiles both versions as an incremental run (in a temporary copy of the
project, with `{{ this }}` as a generated input): different rows are reported as *different*; no difference stays
*unverified*, and how the run merges rows into the table is not run. In CI, use the Action with `mode: dbt` ([example workflow](examples/github-action-dbt.yml)); it posts the
three answers, the rows and the unit test as one pull-request comment.

## SQL queries and dbt models

fixwitness runs the original and the changed query on the same generated tables and compares the results. The tables are built from your sample tables, varied one at a time:
- an empty table;
- a NULL in each column, and a whole column of NULLs;
- a repeated row and a repeated key;
- values in another case or with padding;
- boundary and unusual numbers, dates and text;
- extra columns, including any that are new in the incident data.

```
$ fixwitness check models/revenue.sql --table orders=seeds/orders.csv --table customers=seeds/customers.csv
## fixwitness: FAIL
| Data unchanged | FAIL: 280 of 282 comparable valid inputs give the same output |
- `empty` input '' in `orders.amount`: changed
  - row 1, orders: '2' -> '1'
- `null-column` input '<all NULL>' in `orders.amount`: changed
  - row 1, orders: '2' -> '0'
```

That model's refactor swapped `count(*)` for `count(o.amount)`. On today's data the result is identical, so a data diff passes it. A single order with no amount shows the difference.

**How it runs SQL:**
- **Engine:** DuckDB when it is installed (`pip install duckdb`), otherwise SQLite from Python's standard library. Both versions always run on the same engine, which is recorded in the proof.
- **Types:** column types come from your sample tables. An empty cell is NULL. A value the column's type can't hold, such as `1,250` in a numeric column, is skipped, just as a warehouse would reject it.
- **Row order and numbers:** rows are compared as a set unless you pass `--sql-ordered`. Numbers are compared with a relative tolerance of 1e-9, because an equivalent query may add them up in a different order.
- **dbt models:** with `dbt-core` and `dbt-duckdb` installed, fixwitness runs `dbt seed` and `dbt compile` on both versions of the project in a private DuckDB file, so macros, packages, `var()` and `is_incremental()` are rendered by dbt. Or pass the `manifest.json` files your CI already has (`--manifest`, `--base-manifest`). Without dbt, `{{ ref('x') }}`, `{{ source('s', 'x') }}` and `{{ config(...) }}` are rendered by fixwitness, and other Jinja is refused with a message.
- **Incidents:** `--incident-table customers=customers_bad.csv` gives a table's contents when the original broke, and `--incident-expected` gives the correct result.

## Pipelines, warehouse SQL, DataFrames, JSON and Parquet

The same check works on the other places an agent changes data code:

| What changed | How fixwitness runs it | Example |
|---|---|---|
| **A dbt project or a folder of SQL models** | Every model, in dependency order (from `ref()` and the tables after `FROM`/`JOIN`). The final models, which no other model reads, are compared, so a change to a staging model is judged by what it does to the mart | `fixwitness check models/ --table orders=seeds/orders.csv` |
| **SQL written for a warehouse** | Translated with [sqlglot](https://github.com/tobymao/sqlglot) to DuckDB or SQLite; `analytics.raw.orders` becomes the loaded table `orders` | `--dialect snowflake` (or `bigquery`, `postgres`, `tsql`, ...) |
| **A pandas, polars or PySpark function** | Called with DataFrames built from your tables, with the sample's column types. Each side uses the library it imports, so a **pandas → polars migration** is checked too | `fixwitness check etl/revenue.py --function revenue --table orders=orders.csv` |
| **A script that reads JSON or JSON Lines** | Cases change one value at a path such as `user.country` or `items[].sku`: a missing key, `null`, a number written as a string, number spellings (`1e3`, `-0`, 30 digits), escapes, empty arrays and objects, an extra key, reversed key order | `--sample events.jsonl` |
| **A script that reads Parquet** | The typed-table cases, written back with the sample's Parquet schema. Parquet and JSON outputs are compared by value | `--sample orders.parquet` |

A polars rewrite of a pandas function, for example, can match it on today's data and still differ when a value is missing: pandas `size()` counts rows, but `pl.col("amount").count()` counts non-null values; and polars `group_by` keeps the group for a null key, which pandas `groupby` drops.

## What it catches

A payments job started failing when the upstream system began sending amounts like `"1,250.00"`. A self-healing agent repaired it by stripping every character that isn't a digit or a dot. The job went green.

```
## fixwitness: FAIL
| Incident resolved | PASS: the original failed on `incident.csv` (ValueError: could not convert string to float: '1,250.00'); the fix processes it |
| Data unchanged    | FAIL: 197 of 205 comparable valid inputs give the same output |
- `numeric-format` input '-12.75' in `amount`: changed
  - row 2, amount_cents: '-1275' -> '1275'
```

The repair turned every refund into a charge. Its output on the sample file is identical, so a check against the sample alone, or a "did the job succeed?" check, passes it. The repair that only accepts thousands separators passes:

```
## fixwitness: PASS, confidence 91/100 (HIGH)
| Incident resolved | PASS: the original failed on `incident.csv` ...; the fix processes it |
| Data unchanged    | PASS: 205 of 205 comparable valid inputs give the same output |
```

The same thing happens with security fixes. Replacing `eval()` with `float()` closes a code-injection hole, but it also turns `1200` into `1200.0` everywhere downstream. fixwitness reports **FAIL** for it, and reports **PASS, 91/100** for the fix that preserves integers.

## Reproduced a real bug in a live package, and what became of it

On 24 November 2026, fixwitness run against `fivetran/dbt_zendesk`'s then-current source reproduced a real bug:
[`unreplied_ticket_count` and `unreplied_unsolved_ticket_count` were always 0](https://github.com/fivetran/dbt_zendesk/issues/284)
in `zendesk__ticket_summary`, because the model counted tickets where `total_agent_replies < 0`, but the
upstream model never produces a negative number. We wrote a fix (count `= 0` instead, plus an integrity test)
and checked it with `fixwitness check --expect-change zendesk__ticket_summary.unreplied_ticket_count,zendesk__ticket_summary.unreplied_unsolved_ticket_count`:
only those two columns changed, across a 293-input proof ([evidence](benchmark/realrepo/open_issues/zendesk-284)).

Fivetran shipped the same two-line change in
[v1.11.1](https://github.com/fivetran/dbt_zendesk/blob/v1.11.1/CHANGELOG.md) on 3 December 2026
(PR #305, which credits @porkedchop for reporting and fixing it in PR #285). We had opened
[PR #306](https://github.com/fivetran/dbt_zendesk/pull/306) with our version; Fivetran closed it because the
patch release already contained the fix. So this is an independent confirmation that fixwitness's finding and
fix were right, **not** a contribution of ours that was merged: the bug had already been reported and fixed by others.

## Who it's for

| You are | fixwitness lets you |
|---|---|
| Running self-healing agents on data pipelines | Auto-apply only the repairs that fix the incident without moving a single number |
| A reviewer with a queue of AI-generated fix PRs | Merge in seconds when a PR carries a PASS proof, and catch the ones that silently change data |
| Building a coding agent | Give it a tool to check its own work, and loop until it passes |
| Security, audit or GRC | Keep replayable evidence: which exact files, what was checked, what the result was |

More scenarios with ready-to-run commands are in [docs/USE_CASES.md](docs/USE_CASES.md): self-healing gates, autofix review, agent self-checks, refactors and rewrites, audit evidence, and measuring your own agents.

## Install

```bash
pip install "git+https://github.com/batrarishab14/fixwitness"
fixwitness doctor      # in your repository: what would be checked, and what to install
fixwitness check       # check your uncommitted change (or --base main for a branch)
```

Python 3.11+, no dependencies. git is needed for the one-line mode. For SQL, DuckDB is used if installed (`pip install duckdb`), otherwise SQLite.

Optional, only for what you check: `dbt-core` and `dbt-duckdb` (dbt projects with macros; `dbt-postgres`, `dbt-snowflake` or `dbt-bigquery` with `--warehouse`), `sqlglot` (warehouse dialects), `pandas`, `polars` or `pyspark` (DataFrame functions), `pyarrow` (Parquet). `pip install "fixwitness-data[all] @ git+https://github.com/batrarishab14/fixwitness"` installs all but PySpark.

## Usage

| Situation | Command |
|---|---|
| You fixed one script (git) | `fixwitness check etl/clean.py` |
| A self-healing repair | `fixwitness check etl/load.py --incident failed_extract.csv` |
| Compare against a branch | `fixwitness check etl/clean.py --base main` |
| The fix is in an imported module or several files | `fixwitness check --command "python3 etl/run.py {input} {output}" --sample data/sample.csv` |
| No git: two files | `fixwitness check --before old.py --after new.py --sample sample.csv` |
| A rewrite in another language | `fixwitness check --before legacy.sh --after new.py` (each side's run command is detected) |
| A SQL query or dbt model (git) | `fixwitness check models/revenue.sql --table orders=seeds/orders.csv --table customers=seeds/customers.csv` |
| Two SQL files | `fixwitness check --before old.sql --after new.sql --table orders=orders.csv` |
| A dbt project (git) | `fixwitness check` (compiled by dbt on its seeds; a package through its `integration_tests/` project) |
| A dbt project on your warehouse's adapter | `fixwitness check --warehouse postgres://ci@db/analytics` |
| A bug fix that should change one number | `fixwitness check --expect-change zendesk__ticket_summary.unreplied_ticket_count` |
| Snowflake or BigQuery SQL | add `--dialect snowflake` (needs `pip install sqlglot`) |
| A pandas / polars / PySpark function | `fixwitness check etl/revenue.py --function revenue --table orders=data/orders.csv` |
| A job that reads JSON Lines or Parquet | `fixwitness check etl/events.py --sample data/events.jsonl` |
| The local web app (run, read, mark as intended) | `fixwitness ui` |
| Mark a difference as intended | `fixwitness accept --category case --column orders.status --target models/revenue.sql` |
| Connect it to your tools | `fixwitness setup claude` (or `cursor`, `vscode`, `github`, `pre-commit`); `--instructions` also tells coding agents to use it |
| See what would run | add `--dry-run` |
| Is this repository ready? What's missing? | `fixwitness doctor` (add `--warehouse URL` to test the connection) |
| Save the detected settings | `fixwitness init etl/clean.py`, then just `fixwitness check` |

**Detected for you:**
- **Interpreter:** taken from the file extension or the shebang line.
- **Calling convention:** fixwitness tries `script input output`, then `script input` with output on stdout, then `script < input`. It keeps the first one that works on the original.
- **Sample file:** found automatically when there is exactly one CSV next to the script, or in a `data/`, `fixtures/` or similar folder.

**In git mode:**
- Both versions run from full snapshots of the repository: the original from the base commit, the fix from your working tree.
- Changes to imported modules and config files are therefore compared correctly.
- Your files are never modified. fixwitness only writes to `.fixwitness/`, which it tells git to ignore.

**Options:**

| Option | What it does |
|---|---|
| `--incident file.csv` | The input that broke the job. PASS requires the fix to process it with the same output columns, and one row per input row when the original always writes one |
| `--incident-expected out.csv` | The correct output for the incident input, when you know it |
| `--attacks` | Also run attack payloads, for a security fix (off by default) |
| `--columns amount` | Probe only the columns the problem is about |
| `--review shell-metachar,quotes` | Report differences in these categories without failing |
| `--ignore-columns run_id` | Leave these output columns out of the comparison |
| `--expect-change revenue.total` | For a bug fix: the output columns it should change (`model.column` or `column`). PASS means only these changed, and the report shows on which inputs and how |
| `--ignore-pattern '\d{4}-\d\d-\d\d'` | Mask volatile text such as timestamps |
| `--tolerance 1e-9` | Allow tiny floating-point differences |
| `--unordered` | Ignore row order |
| `--no-network` | Run without network access (Linux user namespaces) |
| `--min-confidence 90` | Fail below this score |
| `--table NAME=FILE.csv` | SQL/dbt: a table the query reads and its sample data (repeat for each table) |
| `--incident-table NAME=FILE.csv` | SQL/dbt: a table's contents when the original broke |
| `--engine duckdb` | SQL/dbt: the engine (default: DuckDB if installed, else SQLite) |
| `--sql-ordered` | SQL/dbt and DataFrames: compare result rows in order |
| `--sql-outputs revenue,churn` | A folder of models: the models to compare (default: the final ones; for a dbt project, every changed model and everything downstream of it; `all` for every model) |
| `--dbt-upgrade OLD NEW` | dbt: build the same project with two pinned package sets (e.g. `'dbt-core==1.8.9,dbt-duckdb==1.8.4'`), each in its own virtual environment, and compare the models |
| `--dialect snowflake` | SQL/dbt: the warehouse the SQL is written for; translated with sqlglot |
| `--warehouse postgres://USER@HOST/DB` | SQL/dbt: run both versions in your warehouse, each run in a private schema that is dropped afterwards. A dbt project is also compiled there, with your warehouse's own dbt adapter. No password in the URL: the driver's own settings (`PGPASSWORD`, ...) are used |
| `--function NAME` | Python: the DataFrame function to call; name the tables after its parameters |
| `--library polars` | Python: the DataFrame library (default: from the script's imports) |
| `--output json` | Compare outputs as JSON (the default when the input is JSON) |

Columns that change between two runs of the original on the same input, such as IDs or timestamps, are detected and ignored automatically, and listed in the report.

Exit codes: `0` PASS or REVIEW (a difference only on edge cases your data does not contain; `--no-review-unseen` makes it a FAIL), `1` FAIL / INCONCLUSIVE / below `--min-confidence`, `2` usage error.

## Inside a coding agent (MCP)

```bash
claude mcp add fixwitness -- fixwitness mcp      # Claude Code
```

```json
{ "mcpServers": { "fixwitness": { "command": "fixwitness", "args": ["mcp"] } } }
```

**Tools:**
- `prove_fix`. Simplest calls:
  - `{"path": "etl/clean.py"}` for a security fix;
  - `{"path": "etl/load.py", "incident_path": "failed.csv"}` for a repair.
- `replay_proof`.

**What the server tells the agent:**
- run `prove_fix` before proposing, committing or deploying a change;
- on FAIL, read the listed differences, adjust and retry;
- ship only on PASS, with the proof ID in the PR.

**Safety:** the MCP server always enforces the program allow-list.

## In CI (GitHub Action)

```yaml
on: pull_request
jobs:
  fixwitness:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0              # the base commit must be available
      - uses: batrarishab14/fixwitness@main   # or a release tag / commit SHA; guide: docs/GITHUB_ACTION.md
        with:
          install: duckdb,dbt,pandas    # only what your code needs
```

With no `path`, the Action checks every file the pull request changed, against its base commit. The report is posted as one comment on the pull request and updated on every push; add `permissions: {contents: read, pull-requests: write}` to the job. It also appears in the job summary, and the proofs and reproductions are uploaded as an artifact. To make proofs tamper-evident, add GitHub artifact attestations (`actions/attest-build-provenance`, `subject-path: .fixwitness/**/proof.json`).

### Per-model table on a dbt pull request

Set `project-dir` and the Action checks each changed `.sql` model on its own and writes one table to the job summary (model, `PASS`, `FAIL` or `UNSURE`, and the smallest counterexample for a `FAIL`). `fail-on` sets the exit code: `fail` (default), `unsure` or `never`. Example workflow: [examples/github-action.yml](examples/github-action.yml); sample project and proof pull request: [examples/github_action_sample/](examples/github_action_sample/).

## How it works

```
sample.csv ─► cases: edge-case values + attack payloads ─► run ORIGINAL ─┐
incident.csv ─► incident check ──────────────────────────► run FIX ──────┴─► compare ─► verdict, score, proof.json
```

1. **Cases.** For each probed column, fixwitness swaps values from a catalogue into the first rows of your sample:
   - number formats (`1200`, `-12.75`, `1e3`, `1_000`, `-0.0`);
   - whitespace, empty cells, Unicode, case and punctuation;
   - quotes, CSV quoting and very long values;
   - shell metacharacters;
   - values that mix another delimiter (`;`, tab, `|`) with quotes;
   - plus a header-only file and CRLF line endings.

   It also changes the file's structure, keeping the data:
   - **schema:** an extra column, including each column that is new in the incident file, and the columns in another order;
   - **header names:** an added column whose name holds `;`, tab, `|`, quotes, a comma, a line break, spaces, Unicode, or nothing, placed first and last.

   A program that reads columns by name gives the same output on all of these, so a fix that doesn't is flagged.
2. **Incident (repairs).** The original must fail on the incident input, and the fix must process it.
3. **Attacks (security fixes).**

   | Family | Payloads | Oracle |
   |---|---|---|
   | command injection | `$(...)`, backticks, `;`, `&&`, `\|` | must create a marker file in a private directory |
   | code injection | Python `__import__` | must create a marker file in a private directory |
   | path traversal | `../../..` and absolute paths | must land a file in that private directory |
   | template injection | `{{7*7919}}` and similar | detected when `55433` appears in the output |
4. **Runs.**
   - The original and the fix run in the same fresh directory, one after the other, so paths can't cause false differences.
   - The environment is minimal (fixed `TZ`, locale and hash seed) and each run has a timeout. On timeout the whole process group is killed.
   - No shell builds the command line.
5. **Compare.** CSV is compared cell by cell. Quoting or line-ending differences count as the same data.
6. **Verdict.**
   - **PASS:** the problem is fixed, no attack works on the fix, and every comparable valid input gives the same output.
   - Inputs the original itself fails on are reported as *not comparable*.

## The confidence score

The score is a transparent heuristic, not the probability that the fix is correct.

```
score = 100 × (1 − 3/n) × r
```

- **n** is the number of valid inputs that gave the same output, or the number of distinct (column, category) kinds of change they cover if that is smaller (a hundred variations of one cell are not a hundred independent pieces of evidence). With zero differences in *n* inputs, the "rule of three" puts the 95% upper bound on the share of such inputs the fix would change at about 3/*n*.
- **r** is 1.0 when every claim was demonstrated on the original (the exploit worked on it, the incident input broke it). Otherwise it is 0.7.
- The score is **0** unless the verdict is PASS.

Bands: **HIGH** ≥ 90, **MEDIUM** ≥ 75, **LOW** below that.

**A PASS is not a proof**, and the report says so under every PASS. The inputs are variations of the first rows of your sample. A bug whose rows the sample does not contain can be missed. When a change tests a value no input has, the verdict is INCONCLUSIVE, not PASS.

## The proof record

`.fixwitness/proof.json` holds:
- the SHA-256 of every input (files, or the base commit plus every changed file, the sample and the incident);
- the resolved command, settings and seed;
- every case and its result;
- the verdict, the score, the differences and the limitations.

```bash
fixwitness replay .fixwitness/proof.json
# REPRODUCED: proof 26e3dc609eebf564 gives the same evidence (verdict PASS).
```

Replay refuses to run if any input changed. Otherwise it re-runs everything and compares the evidence hash.

The format is published as a JSON Schema in [`docs/proof.schema.json`](docs/proof.schema.json), and every `proof.json` links to it, so other tools can read proofs. New versions add keys; they don't rename or remove them.

## Extending it

- **Your warehouse:** `--warehouse postgres://ci@db:5432/analytics` (or `snowflake://`, `bigquery://`) runs both versions in a temporary schema of your warehouse, as written. Passwords come from the driver's own settings, never the URL.
- **A new kind of code:** an [adapter](docs/ADAPTERS.md) (three members: `name`, `claims`, `settings`) teaches the whole-change check Go jobs, Airflow tasks or your own runner.
- **Your editor and CI:** `fixwitness setup claude|cursor|vscode|github|pre-commit` ([pre-commit hook](docs/PRE_COMMIT.md)).
- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). A change fixwitness judged wrongly is the most useful report.

## Examples

`src/fixwitness/examples/` has three cases. Each includes the original, the obvious fix and a correct fix:

| Example | Problem | Obvious fix | What it breaks |
|---|---|---|---|
| `pipeline_repair` | Job crashes on `"1,250.00"` | Keep only digits and dots | Refunds become charges; `1e3` becomes 13 |
| `python_eval` | `eval()` on a CSV amount (CWE-95) | `float()` | Whole numbers become `1200.0` |
| `shell_eval` | `eval echo $region` (CWE-78) | Remove `eval` | Spaces are no longer trimmed |

### A PASS on code no input reaches (`not exercisable with this data`)

When the change tests a value no input has (`= 'Accounts Payable'`, or a filter above the change that keeps only
such rows) or uses a column that is empty in every input, identical output proves nothing, so the verdict is
`INCONCLUSIVE` ("not exercisable with this data") instead of a PASS. It only reports what it can state with certainty, so
silence is not a claim that the change was exercised. `--no-exercise-check` turns it off.

## Migrating between libraries or dialects (`--profile migration`)

Rewriting pandas as Polars (or one SQL dialect as another) should not change a single number. Two prints of the same value
(`1` and `1.0`, `1e+30` and `1e30`) and crashes on malformed text (a number written `2_500` or padded with spaces) are real
differences but rarely what a migration is about, and they bury the ones that are. `--profile migration` compares numbers by
value (exact decimal equality: a lost digit still differs; `007` stays text) and reports crashes on malformed text as
review findings instead of failures. A changed value in any category still fails, and so does a crash on an ordinary value of a
numeric column (a division by zero on quantity 0).

```bash
fixwitness check --before report_pandas.py --after report_polars.py --sample orders.csv --no-attacks --profile migration
```

**Date columns are reported as a change.** A pandas frame holds a date column as `datetime64` (midnight), the
same column in Polars is a `Date`. A function that returns that column therefore returns a different type after a pandas to
Polars rewrite, and fixwitness reports it as FAIL_DIVERGENCE (the counterexample shows `datetime(...)` against `date(...)`). This
is a real change for any code that reads the column afterwards, so it is not suppressed; if you accept it, convert the column
in the new code (`.cast(pl.Datetime)`) or compare only the values.

### Moving SQL between warehouses (`--dialect` and `--after-dialect`)

Teams moving dbt or SQL from one warehouse to another check row counts and totals, and those can match while the logic is wrong.
Example ([examples/migration_dialect](examples/migration_dialect)): an SLA report written for Snowflake is rewritten for
Databricks, keeping Snowflake's `datediff` argument order. Databricks' two-argument `datediff` is `datediff(end, start)`.

```bash
fixwitness check --before sla_snowflake.sql --after sla_databricks.sql --table tickets=tickets.csv \
    --dialect snowflake --after-dialect databricks
```

| Check on the sample | Result |
|---|---|
| Row count (`python reconcile.py`) | 3 vs 3: match |
| Total tickets | 7 vs 7: match |
| fixwitness | **FAIL**: `within_sla` for 'high' changes from 2 to 3, and `avg_days_to_resolve` becomes negative (111 valid inputs differ) |
| fixwitness on a correct rewrite (`sla_databricks_correct.sql`) | PASS: 114 of 114 inputs give the same output |

Each side is translated with sqlglot to DuckDB and run there, so this checks the logic of the rewrite, **not the warehouses themselves**.
Where a warehouse function is emulated imperfectly, a correct rewrite can be flagged. One known case: Databricks `count_if` over
values that are all NULL gives NULL on DuckDB, where Databricks gives 0. Not yet run against real Snowflake or Databricks accounts.

## Upgrading dbt or an adapter (`--dbt-upgrade`)

Everything above compares two versions of *your code*. `--dbt-upgrade` compares the *same* project built with two sets of
package versions, to answer "did upgrading dbt (or the adapter, or DuckDB) change my numbers?":

```
fixwitness check path/to/dbt_project --dbt-upgrade \
    'dbt-core==1.8.9,dbt-duckdb==1.8.4' 'dbt-core==1.11.17,dbt-duckdb==1.11.1'
```

Each requirement set is installed with `pip` into its own virtual environment (kept under `~/.cache/fixwitness/venvs`, so a
second run needs no install; only the install needs the network). The project is copied once per side, built with that
environment's `dbt` (`seed`, `run`, `compile`), and each side's models are then run on the generated inputs by that
environment's own Python, so the DuckDB version of each environment is the one that computes the numbers. The report names
the versions pip actually installed for both sides. Pin `duckdb==...` in a set to compare engine versions with dbt held fixed.
The environment running fixwitness also needs `duckdb` installed (`pip install duckdb`; it loads the generated inputs). Only DuckDB (`dbt-duckdb`) is supported; it can't be combined with `--warehouse`, `--manifest` or `--before/--after`.

An example project is in [`examples/dbt_upgrade`](examples/dbt_upgrade): between `duckdb` 1.1.3 and 2.0.1,
`date_trunc` on a date changes from returning a `DATE` to a `TIMESTAMP`, and the check reports it.

## Upgrading MySQL (`fixwitness upgrade mysql`)

```bash
pip install pymysql cryptography        # and Docker
fixwitness upgrade mysql report.sql --schema schema.sql --from 5.7 --to 8.4
```

fixwitness starts both versions in throwaway containers, loads the same generated rows into each and runs the query
as written. It reports a query that fails on the new version, different rows, or a different row order (`GROUP BY` no
longer sorts in MySQL 8), with the smallest rows that show it. It needs no production data and no query log. Tables
are created with `utf8mb4_general_ci` on both sides; a column collation you declare in `--schema` is kept. To replay a
real query log against real data, use Percona's `pt-upgrade`.

**The check never reports success.** When it finds no difference it says `UNVERIFIED` and exits 2 ("could not
confirm"), because the generated rows may never have reached the value that breaks: on three sets of documented breaking
changes it had not seen, the check caught 9, 5, 4 and 10 of 10. Trust a reported difference, which comes with rows that show
it. `upgrade postgres` does the same.

## Upgrading PostgreSQL by image (`fixwitness upgrade postgres --from --to`)

```bash
fixwitness upgrade postgres report.sql --schema schema.sql --from 11 --to 17
```

Both versions start in throwaway Docker containers with the same schema, the C.UTF-8 locale and UTC. A reported
difference comes with the rows and a script that reproduces it. When nothing differs the answer is `UNVERIFIED`
(exit 2, could not confirm): on
seven sets of documented behaviour changes it had not seen, it caught 5 to 9 of 10. It also tries the values that the
release notes say behave differently, and lists such changes it could not reproduce. Collation changes from the image's
libraries, planner changes and server settings are not checked.

On 30 newer breaks that raise no error (both servers) the two checks caught 26 and flagged none of 30 safe queries
(run once). On a second new set, after later changes, they caught 27 and flagged none (run once; see
[measured results](docs/RESULTS.md)). Numbers are compared with every digit the server prints, so a
version that only prints a floating-point value differently counts as a difference.

## Upgrading SQL Server compatibility level (`fixwitness upgrade sqlserver`)

```bash
pip install pymssql sqlglot             # and Docker
fixwitness upgrade sqlserver report.sql --schema schema.sql --from 110 --to 160
```

One throwaway SQL Server holds two databases that differ only in `COMPATIBILITY_LEVEL` (100 to 160). The same rows go
into both, the script runs as written, and a reported difference comes with the rows and a script that reproduces it. A
difference that comes and goes with the query plan is dropped, so which of two tied rows wins is not checked. This
checks a change of level, not a move to a newer server. As with MySQL, it never reports success: no difference exits 2.
It is new and has been measured on practice sets only (see [measured results](docs/RESULTS.md)).

## Upgrading pandas, Polars, DuckDB or PostgreSQL (`fixwitness upgrade`)

"Will bumping the pin change what my code returns?" The same, unedited code runs under the old and the new version on
generated inputs; any output difference is reported with the smallest input.

```
fixwitness upgrade pandas   etl/revenue.py:revenue --from 1.5.3 --to 2.2.3 --python 3.11 --with 'numpy<2'
fixwitness upgrade polars   etl/revenue.py:revenue --from 0.20.25 --to 1.9.0
fixwitness upgrade duckdb   models/revenue.sql --schema schema.sql --from 1.1.3 --to 1.5.6
fixwitness upgrade postgres models/revenue.sql --schema schema.sql --from-bin /usr/lib/postgresql/15/bin --to-bin /usr/lib/postgresql/16/bin
```

The answer is `PASS` (exit 0, no difference on N inputs, evidence not proof), `FAIL` (exit 1, the smallest input and both
outputs), `UNVERIFIED` (exit 2, nothing differed but a construct was dropped when the SQL was read, so it cannot be called safe) or
`ERROR` (exit 2, the check could not run, and why). For `postgres` there is no `PASS`: when nothing differs the answer is
`UNVERIFIED` (exit 2, could not confirm). The MCP tool is `check_upgrade`. A query with a top-level `ORDER BY`
is compared in order. There is no proof stage in this mode. Old versions are installed as prebuilt wheels only (needs network); if one has no
wheel for your Python, the error says to add `--python 3.11` (needs `uv`). PostgreSQL needs two installs of the server (the `bin` folders)
and `pip install 'psycopg[binary]'`; each side runs in a throwaway local cluster.

**The translation guard.** Warehouse SQL is read with sqlglot, which can silently drop a clause (the sqlglot #1902 class).
Both sides would then run without it and look equal. `sql-equiv` (and `upgrade duckdb` with a dialect) now compare what went in with
what came out (keywords the parser cannot print back, clause nodes and numbers that vanish in translation, opaque statements), and
answer `unverified`, never `equivalent`, while any is found. The guard is conservative, so a harmless rewrite can still produce `unverified`.

Measured results are in [docs/RESULTS.md](docs/RESULTS.md).

## Limits

- **Not a formal proof.** It is differential testing: evidence on the input categories it generates.
- **Not a scanner and not an agent.** It checks fixes made by Claude Code, Copilot, Snyk, a self-healing system or a person.
- **Not a sandbox.** Scripts run as your user: they can read your files (including credentials in your home folder), write outside their case directory by absolute path, and use the network unless you pass `--no-network` (Linux). Isolated and tested: the environment is an allowlist (secrets in your shell do not reach scripts unless named with `--pass-env`), each case has its own work directory with `HOME` and `TMPDIR` in it, there is a per-run timeout, and `--max-memory-mb` caps virtual memory per run (Linux; off by default because polars and DuckDB fail under 1 GB; not applied to the DataFrame server fast path). See [SECURITY.md](SECURITY.md). Use a container or CI for untrusted code.
- **Inputs are CSV, JSON, JSON Lines or Parquet** for scripts. Any program in any language works, as long as it reads a file or stdin.
- **Mostly one value changes at a time.** Pairs of rows of the same group are covered for numbers and text (sub-cent amounts, precision edges, another case), but other combinations of two unusual values can be missed.
- **SQL runs on DuckDB or SQLite** unless you pass `--warehouse`. Warehouse SQL is translated with sqlglot; a function it can't translate fails to run, and warehouse-specific behaviour (collation, NULL ordering, time zones) is only checked in warehouse mode. Warehouse mode is tested on Postgres; the Snowflake and BigQuery connections follow their documented APIs and are untested.
- **dbt** projects are compiled by dbt with `dbt-duckdb`, or with your warehouse's adapter when you pass `--warehouse` (or read from your manifests). Without dbt installed, only `ref()`, `source()` and `config()` are rendered. Incremental models are run as full builds. A compile is reused when the same files are compiled again (`FIXWITNESS_CACHE_DIR=off` turns this off).
- **PySpark in `fixwitness equiv`** runs on a local Spark session (`local[1]`, UTC); it needs `pyspark` and Java 17 or 21, and without them the result is INCONCLUSIVE ("UNVERIFIED: ..."), never PASS. Warehouse dialects: see [docs/DIALECT_DIVERGENCES.md](docs/DIALECT_DIVERGENCES.md).
- **PySpark is slow:** pandas and polars runs fork from a process that has the library loaded (a pandas check of about 300 cases takes about 13 s in CI), but PySpark starts a local session for every run. Keep `--max-cases` modest for PySpark.
- **Cases are variations of the first rows of your sample** (3 by default; more, up to 160, when the original writes no output for 3 rows, as
  with a rolling window, in CSV script mode only). A bug whose rows the sample lacks is not found; `not exercisable with this data` says so when it can tell.
- **A REVIEW is not a PASS, and it costs some FAIL recall.** A difference that appears only on a generated input of a kind your data does not contain today (no NULL in that column, no repeated key, no case-variant or padded text, no repeated row) is reported as `REVIEW` (exit code 0), with the edge case named and "your data does not contain this case today"; a difference on the sample as given, or on a kind of input the data already shows, stays `FAIL`. Read every REVIEW. REVIEW is off by default for dbt projects (`--review-unseen` turns it on).
- **A PASS is not a proof** and its score is a heuristic.
- **No outside users yet** and no PyPI release: install from GitHub for now.
- **Four attack families** only. SQL injection, deserialization and SSRF are not tested yet.

## License

MIT © 2026 Rishab Batra
