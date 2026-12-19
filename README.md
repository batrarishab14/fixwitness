# fixwitness

<!-- mcp-name: io.github.batrarishab14/fixwitness -->

**Is my new SQL the same as my old SQL?** fixwitness is an open-source equivalence check for data code. Give it the old and the new
version of a query (or a pandas function). It generates edge-case inputs from the table schema, so it needs no production data and no
warehouse. It runs both versions on them and returns either a **replayable proof record** (no difference on N generated inputs) or the
**smallest input where they differ**. Old and new may be in different SQL dialects, for a migration. Using an AI coding agent? [Have it check its own edits](docs/AGENT_EDIT_CHECK.md) (`check_edit`, Claude Code and Cursor).

## Equivalence check: copy-paste quickstart

Python 3.11+. Run in any folder (about 15 seconds). Output below was recorded from these exact commands on 11 Dec 2026 (Python 3.13, duckdb 1.5.6, sqlglot 30.8.0, the versions pinned in [benchmark/BASELINE.md](benchmark/BASELINE.md)). The smallest input found can change when the generator changes, so your output may differ in the rows shown; the verdict and exit code are what to compare.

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
`EQUIVALENT - no difference on N generated inputs` (the count varies by query; 210 in the run below) and exit code 0. Try it: `fixwitness sql-equiv new.sql left.sql --schema schema.sql`, where `left.sql` holds `select o.id from orders o left join customers c on c.customer = o.customer where c.customer is null` (a `NOT EXISTS` and an anti-join are the same; `NOT IN` is not). Run on 11 Dec 2026 (same versions): `EQUIVALENT - no difference on 210 generated inputs`, exit code 0.
For a migration add `--old-dialect snowflake --new-dialect bigquery`. Exit codes: 0 equivalent, 1 different, 2 error.
Snowflake and BigQuery SQL is run on DuckDB after translation, not on the warehouse; results carry a `dialect transfer:` note listing where that may differ. What was measured and what was not: [docs/DIALECT_COMPAT.md](docs/DIALECT_COMPAT.md).

**What it is not.** `EQUIVALENT` means no difference on the generated inputs; it is not a formal proof. SQL runs on DuckDB after sqlglot
translation, so differences that live in a warehouse's own semantics can be missed (see the benchmark). It does not compare your production tables.

**Benchmark** ([benchmark/equiv/](benchmark/equiv/), protocol frozen before the run, author-written cases, labels by construction): on 32 SQL cases
fixwitness found 16 of 16 behaviour changes and raised 0 false alarms on 16 equivalent rewrites (after the 6 Dec amendment, which fixed the 2 misses seen in the first run of 29 cases: 13 of 15, 1 of 14); a check on one typical sample found 6 of 16 (2 false alarms) and a
row-count-and-totals check found 5 of 16 (2 false alarms). On 13 pandas cases it found 7 of 7 and flagged 0 of 6 equivalent rewrites (simple cases; the same author wrote them). The benchmark was amended after its first run, so 16 of 16 is not a clean holdout number. Untuned numbers on later author-written sets are lower: see [benchmark/rivals/](benchmark/rivals/README.md) (fixwitness on its 65 documented cases: 34 of 35 bug cases caught and 3 of 30 controls flagged, re-run 11 Dec 2026 with duckdb 1.5.6 and sqlglot 30.8.0; 38 of the 65 cases were tuned on, see [benchmark/BASELINE.md](benchmark/BASELINE.md); every case written by Claude). Details and every miss: [benchmark/equiv/RESULTS.md](benchmark/equiv/RESULTS.md).

### `fixwitness equiv`: the changed file against git (one table in, one table out)

`sql-equiv` takes two files and a full schema. `equiv` takes the changed file, finds the old version in git (`--base`, default `HEAD`) and picks the
adapter for the file type (SQL, and pandas as `file.py:function`). The input columns come from `--schema` or a `--sample` CSV.
Commands below were run on 8 Dec 2026 and gave this output:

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

- **MCP:** the `verify_change` tool (arguments `path`, optional `base`, `schema`, `sample_path`, `n`, `ordered`) runs the same check from a coding agent. Verified by calling it over stdio with `fixwitness mcp`.
- **Python (pandas, Polars) `verify`, what it claims:** it runs both versions on generated inputs and reports FAIL_DIVERGENCE with a smallest input, or PASS meaning *no difference found on the generated inputs* (not a proof). It works best on functions that take one DataFrame and whose columns are given (`--schema` or a module `SCHEMA = {...}`) or visible in the code. Anything it had to invent (extra arguments, a second frame, guessed columns) is printed as `limit:` lines; parameters it cannot invent (dicts, callables) need `FIXWITNESS_ARGS = {"param": value}` in the module or the result is UNSURE. On the frozen test sets (Claude-written, same author as the tool) it caught 7 of 14 fresh mutations with 0 of 10 false alarms; see `benchmark/pandas_polars_fresh/results/`.
- **GitHub Action:** `mode: equiv` with `path:` and optional `schema:` runs it in CI (documented in `action.yml`; not run in an Action here).

The rest of this README describes the older fixwitness check for fixes to dbt models, scripts and pipelines (`fixwitness check`), which stays.

## Quick start: check a fix to a script, query or dbt model

Copy and paste, in any folder (Python 3.11+ and git; about 10 seconds):

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install "git+https://github.com/batrarishab14/fixwitness"   # PyPI name will be fixwitness-data (not yet published)
fixwitness demo                                                   # six checks on built-in examples
mkdir try && cd try && git init -q                                # a throwaway project: a query and its sample data
printf 'id,amount\n1,5\n2,\n3,7\n' > orders.csv && echo 'select count(*) as n from orders' > count.sql
git add . && git -c user.name=me -c user.email=me@example.com commit -qm original
echo 'select count(amount) as n from orders' > count.sql           # the "fix": count only rows that have an amount
fixwitness check                                                  # FAIL: n changes from 3 to 2 on the sample itself
```

In your own repository, edit a file and run `fixwitness check`; `fixwitness doctor` says what to install for what you use.

**Try it in your browser:** the [playground](https://batrarishab14.github.io/fixwitness/playground/standalone.html) runs fixwitness's SQL cases on SQLite in your browser: paste a query and its changed version, or pick one of the eight classic silent bugs in the [bug zoo](docs/BUG_ZOO.md).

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
Both outputs above were re-run from the repository on 8 Dec 2026 (the check takes about 50 seconds on 4 cores; the numbers of inputs vary a little between versions).

```bash
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"   # PyPI release not published yet
```

| Use case | Status |
|---|---|
| SQL moved between warehouses (Snowflake to Databricks tested in the example) | works; runs on DuckDB via sqlglot, not on real warehouses |
| pandas to Polars rewrite (`--profile migration`) | works; small author-written benchmark, see below |
| dbt upgrade (`--dbt-upgrade`: same project built with two pinned dbt or DuckDB versions) | works on DuckDB; reproduced one real difference (DuckDB 1.1.3 vs 2.0.1: `date_trunc` returns a DATE on one and a TIMESTAMP on the other); dbt-core 1.8 vs 1.11 gave no difference on the example project; not tested on real production projects |
| Library or engine upgrade, code unchanged (`fixwitness upgrade pandas|polars|duckdb|postgres`) | works; 6 of 8 documented release-note changes caught, 2 more reported as loud (the API was removed, so the code crashes after the upgrade) and 0 of 6 controls flagged; cases written by us from upstream release notes, tuned (see below); PostgreSQL only run with the same version on both sides here |
| A fix or refactor to a dbt model, SQL file or script (`fixwitness check`) | works; measured on real packages, numbers below |

**Numbers:** the measured SQL results, with who wrote the cases and whether the generator was tuned on them, are in [benchmark/BASELINE.md](benchmark/BASELINE.md), re-run by `scripts/check_benchmark_numbers.py`. A study on Fivetran's public dbt packages was run earlier; its headline counts could not be reproduced by a command in this repository and were removed (see the section below).

> **What it is not.** Not a proof: it is differential testing, and a PASS means no difference on the inputs it generated.
> It misses bugs whose rows your sample does not contain (the real-package study found this to be the main reason for missed bugs; its counts are not re-runnable here).
> It does not compare your existing production tables (use a data-diff tool for that); it checks code on generated inputs.
> It does not run on real Snowflake or Databricks (SQL is translated to DuckDB, so a few warehouse functions are emulated imperfectly).
> No outside users yet.

Also: it checks any automated fix (a security patch, a self-healing pipeline repair, an AI agent's edit), can run in CI with a comment
on the pull request, and runs inside a coding agent over MCP. Details below.

## Check one change: `fixwitness verify`

`fixwitness verify OLD NEW` compares two standalone `.sql` files, or two standalone `.py` files, with no dbt project and no git repository. For SQL it infers the table schemas from the queries (or reads `--schema FILE`, `CREATE TABLE` statements) and runs both queries on generated inputs in DuckDB. For Python it compares the old and new function on inputs built from `--schema 'id=int,customer=str,amount=float'`. `fixwitness verify --help` lists every option.

Output below was **recorded** on 11 Dec 2026 (Python 3.13, duckdb 1.5.6, sqlglot 30.8.0, pandas 3.1.2), using the `old.sql`, `new.sql` and `schema.sql` of the quickstart above. Nothing is shortened except blank lines.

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

`repro.sql` needs no fixwitness: it holds the DDL, the failing rows, both queries and an `EXCEPT ALL` diff. (The `duckdb` command-line tool was not installed when this was recorded; the same file was run through DuckDB's Python package and printed `old result: []`, `new result: [(10,)]`.) Without `--schema` the schema is inferred and an extra line says so (recorded: `note: schema INFERRED from the SQL (not from your real tables): customers(customer text); orders(customer text, id integer)`).

Python, with the two files in the folder (`total` is the function in both; `old.py` sums per `id`, `new.py` takes the mean):

```bash
fixwitness verify old.py new.py --schema 'id=int,customer=str,amount=float' --proof pyproof   # exit code 1
```

```text
FAIL: new.py vs None on 68 generated inputs (pandas)
smallest differing input (1 rows): columns ['id', 'customer', 'amount']
  [-2147483648, 'null', 'nan']
difference: value differs in column amount: 0.0 -> nan
```

(`vs None` is how the current version prints a pair of files; it is not a git base.) The same file against itself prints `PASS: old.py vs None on 68 generated inputs (pandas)` and a `proof digest`, exit code 0.

### What each outcome means

This table is the one place the README lists the statuses; the text of `fixwitness verify --help` is kept in sync with it (`VERIFY_HELP_EPILOG` in `src/fixwitness/standalone.py`).

| Status (kind) | Exit code | What it means | What it does not mean | What to do |
|---|---|---|---|---|
| `PASS` (SQL, Python) | 0 | No difference on the generated inputs. | A formal proof for all inputs. A SQL PASS prints `This is evidence on generated inputs, not a formal proof` unless the proof stage proved the two identical. | Ship it, or keep the record (`--proof`). |
| `FAIL_DIVERGENCE` (SQL), `FAIL` (Python) | 1 | OLD and NEW gave different output on at least one generated input. | Which of the two is right for your business. The difference may be the intended change. | Read the smallest input; for SQL run `repro.sql` (`--emit-repro`). |
| `ORDER_DIVERGENCE` (SQL) | 1 | OLD and NEW return the same rows on every generated input, but in a different order on at least one (for example `ORDER BY id` became `ORDER BY id DESC`). The smallest input and a reproducer are written as for a divergence. | That the rows differ. If row order does not matter to you, it is harmless. | Decide whether the order is part of the contract. |
| `NEEDS_SCHEMA` (SQL) | 2 | The schema could not be inferred (for example `select * from orders`) or the SQL could not be read, so nothing ran. | That the SQL is wrong. | Pass `--schema schema.sql` (`CREATE TABLE` statements). |
| `UNSURE` (SQL) | 2 | A dialect gate refused to give a verdict on purpose (for example `QUALIFY`, JSON or array functions, integer division, `ORDER BY` with `LIMIT` and no `NULLS FIRST/LAST`), and nothing ran. Also a query that errors on the generated inputs. | A pass or a fail. | Rewrite the construct, or test on your own engine. |
| `INCONCLUSIVE` or an error (Python) | 2 | The engine gave no PASS or FAIL (any verdict other than `PASS` and `FAIL` exits 2), for example no adapter handles the file (recorded: `INCONCLUSIVE: no registered adapter handles this file` for a `.py` file that does not import pandas, polars or PySpark). | A pass. | Read the message; `--json` prints the full result. |
| Usage error (both) | 2 | A file is missing, or the two files are not both `.sql` or both `.py`. | | Fix the command. |

**`WARN_FINOPS` lines.** When a check ran, the output can carry advisory lines, `CROSS_PRODUCT`, `FAN_OUT` or `DROPPED_PARTITION_FILTER`, that measure the row counts of the joins on the generated inputs. They never change the status or the exit code. Recorded: `fixwitness verify new.sql left.sql --schema schema.sql` (the NOT EXISTS and anti-join pair of the quickstart) prints `PASS` with `WARN_FINOPS FAN_OUT: new query introduces join row amplification (2.5x vs 0.5x in old) ...`, exit code 0.

Recorded outputs for the SQL statuses (11 Dec 2026, same versions):

```text
fixwitness verify [PASS]: EQUIVALENT - no difference on 210 generated inputs
fixwitness verify [NEEDS_SCHEMA]: UNVERIFIED - nothing was run: table(s) orders are read only with SELECT * or without named columns, so their columns cannot be inferred. Pass --schema FILE (CREATE TABLE statements).
fixwitness verify [UNSURE]: UNVERIFIED - nothing was run (dialect gate, no verdict on purpose): QUALIFY: tie and NULL handling differ between warehouses; ORDER BY in a window or with LIMIT without NULLS FIRST/LAST: NULL ordering differs between engines
```

### Limits and what is not supported

- **Not a formal proof by default.** SQL runs 200 generated inputs with seed 1337 (`--max-cases`, `--seed`) unless the proof stage proves the queries identical (`--no-prove` always samples).
- **DuckDB, not your warehouse.** With `--dialect` the SQL is translated by sqlglot and run on DuckDB; the dialect gate returns `UNSURE` for constructs known to differ.
- **Row order is ignored** unless you pass `--ordered`.
- **Limited dbt Jinja.** `verify` turns `ref()`, `source()` and `config()` into the bare table name, so `select id from {{ ref('orders') }}` runs (re-checked 19 Dec 2026: the same file against itself gives `PASS`; adding a column gives `FAIL_DIVERGENCE`). Other Jinja, such as `{% if %}`, macros or `{{ this }}`, returns `NEEDS_SCHEMA` with a parse error (re-checked 19 Dec 2026, exit 2). Use `fixwitness check` for whole dbt projects.
- **Python options.** `--dialect`, `--max-cases`, `--seed`, `--no-prove` and `--emit-repro` are read only on the `.sql` path; `--schema`, `--ordered`, `--proof` and `--json` work on both. The Python check needs the functions to be in a file a pandas, Polars or PySpark adapter recognises.
- **Replay.** `verify` has no `--replay` option. Replay a SQL proof with `fixwitness sql-equiv --replay proof.json` (recorded: `reproduces: different (0 rows vs 1 rows)`, exit 0). Replay a Python record with `fixwitness equiv --replay pyproof/equiv-record.json` (recorded: `reproduced`, exit 0); it takes the file, not the folder.
- **Measured recall.** On the author-written SQL sets in [benchmark/BASELINE.md](benchmark/BASELINE.md) (all cases written by Claude, same family as the tool's author; tuned or untuned is labelled per set there), the checker catches 67 of 68 documented bugs (mixed tuned and untuned, per set in that file) and flagged 0 of 16 equivalent rewrites in `benchmark/equiv`. Nobody outside wrote those cases.

## One command for the whole change

```bash
fixwitness check          # in a git repo: every file you changed, against HEAD (or --base main)
```

Each changed file is checked the way that fits it. The sample data is found by name:

| Changed | Checked as |
|---|---|
| A file in a **dbt project** | The project built and compiled by dbt itself (with `dbt-duckdb`, or your warehouse's adapter with `--warehouse`), so macros and packages work; seeds are the sample tables, with the column types dbt gave them; a dbt package is built through its `integration_tests/` project; the published models downstream of the change (not staging or intermediate ones) are compared, and your dbt tests are used as rules on the inputs |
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

## SQL queries and dbt models

AI agents now repair data pipelines: Snowflake's agent goes from a failed pipeline to a pull request in about 16 minutes, and Databricks Genie ZeroOps tests its fixes on a copy of today's data before a person approves them. Neither describes checking the fix on data that isn't there yet ([research notes](docs/RESEARCH.md)).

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

**On the SQL benchmark** ([`benchmark/sql/`](benchmark/sql/), 17 changes to 6 queries, each wrong change modelling a well-known SQL pitfall):

| Check | Wrong changes caught | Correct changes wrongly rejected |
|---|---|---|
| The query runs | 0/11 | 0/6 |
| Same result on the sample tables (a data diff on today's data) | 0/11 | 0/6 |
| **fixwitness** | **10/11** | **0/6** |
| **fixwitness + expected result for the incident** | **11/11** | **0/6** |

Re-run on 13 Dec 2026 with `python benchmark/run_sql_bench.py` (engine `auto`, which chose DuckDB 1.5.6; Python 3.12; the 11 Dec SQLite-engine run was not repeated): 10/11 and 0/6 for fixwitness, 0/11 for the two plain checks, 11/11 with the expected result (about 68 minutes on a loaded 4-core machine). These are development results: the SQL input classes were refined on this benchmark ([development log](study/DEVLOG_v0.6.md)). The held-out evaluation in [`study/PROTOCOL_v0.6.md`](study/PROTOCOL_v0.6.md) measures them on new tasks.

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

**On the benchmark for these kinds** ([`benchmark/complex/`](benchmark/complex/): a dbt project, a Snowflake query, a pandas function, a pandas → polars migration, a JSON Lines job and a Parquet job; 28 synthetic fixes, each modelling a known pitfall), run in CI on DuckDB with every library installed:

| Check | Wrong fixes caught | Correct fixes wrongly rejected |
|---|---|---|
| The job runs | 0/20 | 0/8 |
| Same output on the sample | 1/20 | 0/8 |
| **fixwitness** | **20/20** | **1/8** |

Re-run on 13 Dec 2026 with `python benchmark/run_complex_bench.py --engine duckdb` (Python 3.12, duckdb 1.5.6, sqlglot 30.8.0): 20/20 and **1/8**, not the 0/8 shown in the earlier CI run. The one correct fix flagged is `C02-snowflake-dialect/case_when.sql`, a REVIEW (counted as a rejection here). The case set was written in the same session as the features it tests, so these are development results.

`round_each`, which rounds each amount before summing, was missed until paired cases were added (two rows of the same group, each with an unusual value such as 0.005 + 0.005); fixwitness used to change one value at a time. The CI logs are on the [`ci-results`](../../tree/ci-results) branch. **Not re-run on 11 Dec 2026**: the run takes about 90 seconds per fix and needs dbt, PySpark and Parquet installed; a partial local run was stopped, so the table above is the recorded CI result, not a number from today. These are development results ([development log](study/DEVLOG_v0.6.md)): every fix above was written by us.

## What it catches

A payments job started failing when the upstream system began sending amounts like `"1,250.00"`. A self-healing agent repaired it by stripping every character that isn't a digit or a dot. The job went green.

```
## fixwitness: FAIL
| Incident resolved | PASS: the original failed on `incident.csv` (ValueError: could not convert string to float: '1,250.00'); the fix processes it |
| Data unchanged    | FAIL: 29 of 35 comparable valid inputs give the same output |
- `numeric-format` input '-12.75' in `amount`: changed
  - row 2, amount_cents: '-1275' -> '1275'
```

The repair turned every refund into a charge. Its output on the sample file is identical, so a check against the sample alone, or a "did the job succeed?" check, passes it. The repair that only accepts thousands separators passes:

```
## fixwitness: PASS, confidence 91/100 (HIGH)
| Incident resolved | PASS: the original failed on `incident.csv` ...; the fix processes it |
| Data unchanged    | PASS: 35 of 35 comparable valid inputs give the same output |
```

The same thing happens with security fixes. Replacing `eval()` with `float()` closes a code-injection hole, but it also turns `1200` into `1200.0` everywhere downstream. fixwitness reports **FAIL** for it, and reports **PASS, 91/100** for the fix that preserves integers.

## Benchmark

There are 20 data jobs: 5 security fixes, 9 self-healing incident repairs and 6 refactors. Together they have 56 fixes: 21 correct and 35 wrong, with each wrong fix modelling a documented failure pattern. See [benchmark/](benchmark/README.md).

| Check | Wrong fixes caught | Correct fixes rejected |
|---|---|---|
| Job runs (what "pipeline is green" checks) | 3/35 (9%) | 0/21 |
| Regression test on the sample data | 6/35 (17%) | 0/21 |
| **fixwitness** | **29/35 (83%)** | **0/21** |
| **fixwitness + expected output for the incident** | **35/35 (100%)** | **0/21** |

Re-run on 11 Dec 2026 with `python benchmark/run_bench.py` (Python 3.13, duckdb 1.5.6, sqlglot 30.8.0, fixwitness 0.6.0): the same four rows (3/35, 6/35, 29/35, 35/35 wrong fixes caught; 0/21 correct fixes rejected in each). The fixwitness generator was developed on these cases, so treat them as tuned.

The wrong fixes are synthetic, not agent output, and the benchmark was written by the tool's author. Read the [threats to validity](benchmark/README.md#threats-to-validity-read-before-citing) before citing these numbers. You can add real agent fixes and re-run it.

### Fixes written by AI assistants (20 November 2026)

The nine incident tasks were given to four chat assistants in one prompt each (`study/PROMPT_incidents.txt`), one run per assistant. Each fix was labelled by code review against the task's own rule: process the incident input correctly **without changing the output for any input the job already handled**. A "wrong" label cites a concrete input where the two programs differ.

| Assistant (model) | Fixes | Wrong by review (on a plausible input) | Rejected by: job runs | fixwitness 0.4.0 | fixwitness 0.5.0 |
|---|---|---|---|---|---|
| ChatGPT (free plan, default model) | 9 | 2 (2) | 0 | 0 | 2 |
| Claude (Haiku 5.5) | 9 | 2 (1) | 0 | 0 | 2 |
| Gemini (model selector: "Hydrogen") | 9 | 2 (1) | 0 | 0 | 2 |
| Microsoft Copilot (default model) | 9 | 1 (0) | 0 | 0 | 1 |
| **All** | **36** | **7 (4)** | **0** | **0** | **7** |

fixwitness 0.5.0 rejected none of the 29 correct fixes.

Every fix repaired the incident. Seven change the output on a file the job already handled:
- **I05, ChatGPT, Claude and Gemini:** these prefer `amount_usd` when a file has both `amount` and `amount_usd`.
- **I07, all four assistants:** each misreads some comma file.
  - ChatGPT's `csv.Sniffer` picks `;` when a text value mixes semicolons and quotes, as in `call back; "urgent"`.
  - The others decide from the first line, so they fail only on contrived headers.

**fixwitness 0.4.0 missed all seven.** Six need a different header, which 0.4.0 never varies. The seventh is triggered by a cell value that its catalogue lacked.

**fixwitness 0.5.0 catches all seven, but read this as development, not proof.** 0.5.0 was built after seeing these misses:
- it adds extra and reordered columns, odd header names, and values that mix delimiters with quotes;
- these are general input classes, written down in [a protocol](study/PROTOCOL_v0.5.md) before the code changed;
- every development run, including one that wrongly rejected two correct fixes, is in [the development log](study/DEVLOG_v0.5.md).

How well 0.5.0 does on fixes it has never seen will be measured on new tasks and fresh assistant runs, with the tool frozen first.

How the answers were captured, the labels and the evidence: [`study/`](study/README.md).

## Tested on real dbt packages

> **Re-run on a written sample (9 Dec 2026):** 43 of the 216 frozen candidates (shards 1, 6, 11 and 16 of 20), run once, untuned, on Postgres 16 with dbt-core 1.11.17 and dbt-postgres 1.11.0. Dependencies are git-sourced: hub packages are vendored from GitHub tags because hub.getdbt.com is blocked in the sandbox. Coverage: 25 verdicts, 17 inconclusive, 1 unreachable. Of the 8 in-scope bug FAILs, a post-run check finds 3 confirmed real changes, 1 likely real, 1 tool artifact and 3 config confounds (the commit changed integration-test config with the code). Of the 6 in-scope refactor checks, 5 PASS and 1 FAIL, the real difference hand-read in run 5. Rule, counts, the post-run table and the commands are in [benchmark/realrepo/rerun_sample/RESULTS.md](benchmark/realrepo/rerun_sample/RESULTS.md). This 9 Dec result is a committed record, not re-run on 11 Dec 2026 (it needs the package clones).

On Fivetran's public dbt packages (candidates frozen before any run, Postgres + dbt-postgres, defaults only), earlier runs (5, 6 and 15, 28 Nov to 2 Dec 2026) reported bug-fix and refactor catch counts. **Those counts are no longer quoted here**: no command in this repository reproduces them (`benchmark/BASELINE.md` lists no such benchmark), and a re-run needs the package clones. The per-run records stay in [benchmark/realrepo/RESULTS.md](benchmark/realrepo/RESULTS.md), [study/RUN15_COMPARISON.md](study/RUN15_COMPARISON.md) and [study/RUN6_COMPARISON.md](study/RUN6_COMPARISON.md). A weekly CI job re-checks 13 of these packages against their hand-verified outcomes ([benchmark/realrepo/regression.csv](benchmark/realrepo/regression.csv)).

### Why most real bug fixes were missed

Hand-diagnosed 10 of the misses from an earlier run, across 4 different Fivetran packages (`dbt_zendesk`, `dbt_quickbooks`,
`dbt_lever`, `dbt_fivetran_log`, `dbt_netsuite`) and 5 different bug shapes (a duplicated join row, a
coalesce/fallback reordering, a boolean-sign flip, a window-function correlation, a null exchange rate). All
10 fail for the identical reason: the package's own official integration-test seed data does not contain the
specific row combination the real bug's fix depends on -- two linked rows, a non-null foreign key, a second
active account or policy, a non-empty numeric field -- in either the buggy or the fixed version. No column
mutation can expose a bug whose precondition has zero matching rows anywhere in the fixture. None of the 10
is a demonstrated gap in fixwitness's own case-generation logic; each is confirmed directly against the real
seed CSVs, not inferred. Full detail, case by case: [`study/MISSED_BUGS.md`](study/MISSED_BUGS.md).

## Found a real bug in a live package, and what became of it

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

## Why this exists

- **Most AI patches aren't clean.** In 1Password's study of 6,080 AI-generated vulnerability patches (Aug 2026):
  - 53.9% left the vulnerability unresolved, introduced a new one, or both;
  - another 20.1% fixed it but changed unrelated behavior;
  - only 26% fully fixed it without changing behavior.
- **The big tools rely on your tests.**
  - Snyk's remediation agent verifies a fix by rescanning and running "the tests that exist in the application."
  - GitHub warns that Copilot Autofix "may suggest fixes that are syntactically valid but change the semantics of the program," and leans on your tests and CI to catch it.
  - Data scripts often have no tests.
- **Self-healing pipelines check for errors, not for changed numbers.** Typical self-healing dbt setups validate a repair with `dbt build` / `dbt test`. Nothing compares the output before and after the repair.
- **Fixing is now the bottleneck.** Anthropic's Project Glasswing update says progress is "limited by how quickly we can verify, disclose, and patch the large numbers of vulnerabilities found by AI."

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
| `--sql-outputs revenue,churn` | A folder of models: the models to compare (default: the final ones; `all` for every model) |
| `--dbt-upgrade OLD NEW` | dbt: build the same project with two pinned package sets (e.g. `'dbt-core==1.8.9,dbt-duckdb==1.8.4'`), each in its own virtual environment, and compare the published models |
| `--dialect snowflake` | SQL/dbt: the warehouse the SQL is written for; translated with sqlglot |
| `--warehouse postgres://USER@HOST/DB` | SQL/dbt: run both versions in your warehouse, each run in a private schema that is dropped afterwards. A dbt project is also compiled there, with your warehouse's own dbt adapter. No password in the URL: the driver's own settings (`PGPASSWORD`, ...) are used |
| `--function NAME` | Python: the DataFrame function to call; name the tables after its parameters |
| `--library polars` | Python: the DataFrame library (default: from the script's imports) |
| `--output json` | Compare outputs as JSON (the default when the input is JSON) |

Columns that change between two runs of the original on the same input, such as IDs or timestamps, are detected and ignored automatically, and listed in the report.

Exit codes: `0` PASS or REVIEW (a difference only on edge cases your data does not contain; `--no-review-unseen` makes it a FAIL), `1` FAIL / INCONCLUSIVE / below `--min-confidence`, `2` usage error.

## As a Claude Skill (zero setup)

Copy [`.claude/skills/fixwitness-check/`](.claude/skills/fixwitness-check/) into your own project's
`.claude/skills/`. Claude Code then reaches for fixwitness on its own, right before finalizing a fix to a
SQL query, a dbt model, or a data pipeline file -- no MCP config, no CI wiring, nothing to remember to run.
It installs fixwitness if it isn't already, runs the right check for what changed, and reports the verdict
(including the honest cases: a suspicious PASS on a claimed bug fix, or an inconclusive result from an
unrelated crash) before you commit.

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
  - `{"path": "etl/load.py", "incident_path": "failed.csv", }` for a repair.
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

**A PASS is not a proof**, and the report says so under every PASS. The inputs are variations of the first rows of your sample. In the
real-package study most misses were bugs whose rows the sample
did not contain (counts not re-runnable here). When a change tests a value no input has, the verdict is INCONCLUSIVE, not PASS.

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
`INCONCLUSIVE` ("not exercisable with this data") instead of a PASS. Checked against the real
`dbt_quickbooks` v0.5.3 fix and seeds (no Accounts Payable, Accounts Receivable or UndepositedFunds row):
flagged for exactly that. On the same package's other 5 silent-PASS bug fixes it flagged 1 (v0.9.1, on
a column that the full run may not confirm) and missed 4 (two of them diagnosed earlier as a broken foreign key in the seeds, two not
diagnosed); it did not flag the one refactor. Measured on the seeds only; the CI run on the full study is pending. It only reports what it can state with certainty, so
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

**Date columns are reported as a change (policy, 13 Dec).** A pandas frame holds a date column as `datetime64` (midnight), the
same column in Polars is a `Date`. A function that returns that column therefore returns a different type after a pandas to
Polars rewrite, and fixwitness reports it as FAIL_DIVERGENCE (the counterexample shows `datetime(...)` against `date(...)`). This
is a real change for any code that reads the column afterwards, so it is not suppressed; if you accept it, convert the column
in the new code (`.cast(pl.Datetime)`) or compare only the values. The case that raised this (O2-C25, Gemini-labelled
"equivalent") is a dev-set label we consider wrong under this policy.

Measured on a small benchmark of 17 pandas to Polars migrations (8 correct, 9 with typical mistakes such as a kept NULL group,
Polars' different default quantile, NULLs sorted first, a population standard deviation); the ground truth was measured on a
3000-row dataset, not asserted ([benchmark/migration/RESULTS.md](benchmark/migration/RESULTS.md)):

| | Wrong migrations caught | Correct migrations wrongly flagged |
|---|---|---|
| Running the sample only | 8 of 9 | 0 of 8 |
| fixwitness, default settings | 8 of 9 FAIL, the ninth (kept NULL group) is a REVIEW | 0 of 8 |
| fixwitness, `--profile migration` | 8 of 9 FAIL, the ninth (kept NULL group) is a REVIEW | 0 of 8 |

Re-run 13 December 2026 on main dbc182b (Python 3.12, pandas 3.1.2, polars 2.2.0 as installed that day), numbers read from `benchmark/migration/results_rerun_13dec.csv`. The
28 November table in `benchmark/migration/RESULTS.md` said 9 of 9 caught for fixwitness and 8 of 8 wrongly flagged for the previous code's default; neither
reproduces on current main (see the note at the top of that file).

Read the limits: the migrations are written by the author, there are 8 tasks and one library pair, and the profile was
tuned after seeing these runs. On this benchmark fixwitness beats the plain sample test by one migration (the one that needs a
NULL key the sample does not contain). It shows the approach can separate good from bad rewrites; it does not show it
generalises. Without the profile, fixwitness flags correct migrations on their parsing and printing differences.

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
environment's `dbt` (`seed`, `run`, `compile`), and each side's published models are then run on the generated inputs by that
environment's own Python, so the DuckDB version of each environment is the one that computes the numbers. The report names
the versions pip actually installed for both sides. Pin `duckdb==...` in a set to compare engine versions with dbt held fixed.
The environment running fixwitness also needs `duckdb` installed (`pip install duckdb`; it loads the generated inputs). Only DuckDB (`dbt-duckdb`) is supported; it can't be combined with `--warehouse`, `--manifest` or `--before/--after`.

Tried for real on [`examples/dbt_upgrade`](examples/dbt_upgrade) (seeds with ints, dates, timestamps, flags and nulls; models
using integer division, `date_trunc`, `string_agg`, window functions, casts, `typeof`), 30 November 2026 (dbt environments on Python 3.12; the same results from a clean Python 3.13 venv with `pip install` of this branch plus `duckdb` and `sqlglot`):

| Compared | Result |
|---|---|
| `dbt-core 1.8.9` + `dbt-duckdb 1.8.4` vs `dbt-core 1.11.17` + `dbt-duckdb 1.11.1` (both resolved `duckdb 2.0.1`) | **PASS**, 300 of 300 inputs identical |
| `duckdb 1.1.3` vs `duckdb 2.0.1` (dbt-core 1.8.9, dbt-duckdb 1.8.4 held fixed) | **FAIL**: `date_trunc('week' / 'month', <date>)` returns a `DATE` in 1.1.3 and a `TIMESTAMP` in 2.0.1 (`orders_flags.wk`, `orders_summary.first_month`) |

What this does and does not show: the only difference reproduced is a *DuckDB engine* change (confirmed directly:
`select typeof(date_trunc('month', date '2024-01-05'))` is `DATE` on 1.1.3 and 1.4.4 and `TIMESTAMP` on 2.0.1). No behaviour
change between dbt-core 1.8.9 and 1.11.17 / dbt-duckdb 1.8.4 and 1.11.1 reproduced on that project; that says nothing about
other features, and I did not search the changelogs beyond what the project exercises. The mechanism's own unit tests
(`DbtUpgradeTest`) replace the installs and builds with fakes and use a harmless injected difference; **a dbt-core upgrade that
changes numbers has not been caught on a real project yet.** The same `PASS` caveats as everywhere apply: it means no
difference was found on the generated inputs.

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
`ERROR` (exit 2, the check could not run, and why). The MCP tool is `check_upgrade`. A query with a top-level `ORDER BY`
is compared in order. There is no proof stage in this mode. Old versions are installed as prebuilt wheels only (needs network); if one has no
wheel for your Python, the error says to add `--python 3.11` (needs `uv`). PostgreSQL needs two installs of the server (the `bin` folders)
and `pip install 'psycopg[binary]'`; each side runs in a throwaway local cluster.

**The translation guard.** Warehouse SQL is read with sqlglot, which can silently drop a clause (the sqlglot #1902 class).
Both sides would then run without it and look equal. `sql-equiv` (and `upgrade duckdb` with a dialect) now compare what went in with
what came out (keywords the parser cannot print back, clause nodes and numbers that vanish in translation, opaque statements), and
answer `unverified`, never `equivalent`, while any is found. The committed SQL benchmark verdicts are unchanged by the guard (`scripts/check_benchmark_numbers.py`). The guard is conservative, so a harmless rewrite can still produce `unverified`.

**Measured** (`benchmark/upgrade_release_notes/`, `python benchmark/upgrade_release_notes/run.py`, re-run 13 December 2026 on Python 3.12, duckdb 1.5.6, sqlglot 30.8.0): 14 cases,
8 documented behaviour changes (pandas 1.5.3 to 2.2.3, Polars 0.19.19 or 0.20.25 to 1.9.0, DuckDB 0.7.1 to 1.1.3) and 6 controls.
The cases were **written by us** (Claude, for the project owner) from changes named in the upstream release notes; nobody outside
wrote them. First run, untuned: 6 of 8 caught, 0 of 6 controls flagged (one miss was our wrong release, one was the tool comparing
`ORDER BY` results as unordered). After fixing the tool and our labels (8 December): 8 of 8, 0 of 6 (**tuned**, not out-of-sample; two of our
"controls" were wrong in run 2 because DuckDB's NULL ordering really changed). **Re-run 13 December: 6 of 8 caught, 0 of 6 controls flagged.**
The other two (`p03_frame_append`, pandas 2.0 removed `DataFrame.append`; `l02_cumsum_removed`, Polars 1.0 removed `cumsum`) now
come out `unverified`, not `fail`, because since PR 134 a crash on one side only is reported as a loud change, not a silent difference. A removed API is
still a real upgrade break, only a loud one. The same re-run found that the Polars harness used `pl.String`, which Polars 0.19 does not have, so
`l01_value_counts_name` crashed on the old side; that is fixed (`Utf8` fallback) and the case is caught again. PostgreSQL: only a same-install control has been run;
no real PostgreSQL version bump has been measured.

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
- **A REVIEW is not a PASS, and it costs some FAIL recall.** A difference that appears only on a generated input of a kind your data does not contain today (no NULL in that column, no repeated key, no case-variant or padded text, no repeated row) is reported as `REVIEW` (exit code 0), with the edge case named and "your data does not contain this case today"; a difference on the sample as given, or on a kind of input the data already shows, stays `FAIL`. In the mutation benchmark ([benchmark/mutation/RESULTS.md](benchmark/mutation/RESULTS.md), 70 injected mistakes on 800 to 5,000 rows, 22 correct rewrites; the rule was chosen on models M01-M06 and reported on M07-M11 untouched) FAIL caught 60 of 68 non-equivalent mistakes (63 before REVIEW existed), 3 more are REVIEW only (so 63 of 68 are FAIL or REVIEW; the plain sample test caught 50, a row-count-and-sums reconciliation 47), and 1 of 22 correct rewrites is a FAIL (10 before); 9 of 22 are REVIEW. The 3 mistakes that dropped from FAIL to REVIEW (a removed tie-break, NULLs filled with 0, a removed de-duplication) differ only where the data has no NULL, tie or duplicate, so REVIEW cannot tell them from a correct rewrite that differs there too: read every REVIEW. REVIEW is off by default for dbt projects (`--review-unseen` turns it on): in the 116-package study real bug fixes such as linkedin@v0.6.1 differ exactly on a repeated key the seeds lack. Not measured: the effect of REVIEW on the dialect benchmark and on JSON or Parquet inputs (those never give REVIEW).
- **On a sample that already holds the trigger rows, running the sample once is as good.** In the dialect benchmark ([benchmark/dialects/RESULTS.md](benchmark/dialects/RESULTS.md), 19 cited Snowflake to Databricks/BigQuery cases, a 20-row sample written by the author) fixwitness caught 15 wrong rewrites and flagged 4 of 19 correct ones; running the sample once caught 16 and flagged 2. Citations come from search summaries, not fetched pages, and no real warehouse was used.
- **A PASS is not a proof** and its score is a heuristic; on the measured SQL sets see [benchmark/BASELINE.md](benchmark/BASELINE.md) (cases written by Claude, tuned or untuned per set).
- **No outside users yet** and no PyPI release: install from GitHub for now.
- **Four attack families** only. SQL injection, deserialization and SSRF are not tested yet.

## Roadmap

- Generate the rows a bug needs from the SQL itself (the largest known cause of misses: the sample has no such rows).
- A PyPI release as `fixwitness-data`, so `pip install fixwitness-data` works (`pip install fixwitness` installs a different, unrelated project).
- Signed proofs and SQL-injection payloads.
- Reading the finding from SARIF.
- A container runner.

## Sources

- [1Password: Why AI-generated patches still require human review (Aug 2026)](https://1password.com/blog/why-ai-generated-patches-still-require-human-review)
- [Snyk remediation agent docs](https://docs.snyk.io/scan-fix-and-prevent/fix/remediation-agent)
- [GitHub: Responsible use of Copilot Autofix](https://docs.github.com/en/enterprise-cloud@latest/code-security/responsible-use/responsible-use-autofix-code-scanning)
- [Paradime: Building self-healing pipelines for dbt projects](https://www.paradime.io/guides/dbt-self-healing-pipelines)
- [Anthropic: Project Glasswing initial update (May 2026)](https://www.anthropic.com/research/glasswing-initial-update)

## License

MIT © 2026 Rishab Batra
