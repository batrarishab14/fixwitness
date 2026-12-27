# Check what your AI agent just changed

An AI coding agent rewrites a SQL query "to run faster" and says the result is the same. `check_edit` is
the independent check: it runs the old version (git HEAD) and the edited file on generated inputs heavy in
NULLs, empty strings, duplicates and empty tables, and answers with one of three words.

| Answer | Meaning | What the agent should do |
|---|---|---|
| `SAME` | no difference found. Evidence on generated inputs, **not a formal proof** (unless it says "proved by static rewrite rules") | say so, with the replay line |
| `DIFFERS` | the smallest input where the outputs differ, with both outputs | fix the edit, or tell the user the behaviour changes |
| `UNVERIFIED` | nothing was compared; `Fix:` says what would make it work | never report it as a pass |

## One-minute setup

Not on PyPI yet, so install from GitHub (needs Python 3.11+):

```bash
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"
cd your-repo
fixwitness setup claude --instructions     # Claude Code: writes .mcp.json (+ a note in CLAUDE.md)
fixwitness setup cursor                    # Cursor: writes .cursor/mcp.json
```

Restart the agent so it loads the `fixwitness` MCP server; it then has a `check_edit` tool. Add one line to
`CLAUDE.md` / `AGENTS.md` / `.cursor/rules` so it is used every time:

> After you edit a `.sql` file or a pandas/Polars function, call `check_edit` with its path before you say you are done. `DIFFERS` means your edit changed the output; `UNVERIFIED` means nothing was compared.

Tell fixwitness the table shapes once, in `schema.sql` next to your queries (or `<query>.schema.sql`, or
`-- schema-file: path/to/ddl.sql` at the top of the query):

```sql
create table orders (id integer, customer text, amount double);
create table blocked (customer text);
```

Without a schema, column types are guessed from how the SQL uses them (the answer says so); when they cannot be
guessed the answer is `UNVERIFIED`.

Which engine runs the SQL: `--dialect postgres` runs both queries as written on a throwaway local Postgres (needs
`initdb`/`pg_ctl` and `psycopg`), `--dialect databricks` or `spark` on a local Spark (needs `pyspark` and Java). If that
engine is not installed the answer is `UNVERIFIED`; DuckDB is never used in its place. Any other dialect goes through the
same checks as `fixwitness verify`, so where `verify` gives no verdict, `check_edit` does not say `SAME`. SQL inside a
Python file (Airflow operators, database hooks) is checked too; pass `--dialect` when the class does not say which
database runs it. dbt models with Jinja come back `UNVERIFIED` too: run `dbt compile` and pass the compiled file
(old compiled file as `--before`). What each engine cannot show: [SQL_ENGINES.md](SQL_ENGINES.md).

No agent? Same check by hand: `fixwitness check-edit models/orders.sql` (exit code 0 SAME, 1 DIFFERS, 3 UNVERIFIED).

## Python functions the generator cannot call

Some functions take objects that cannot be generated: a fitted estimator, a table builder, your own class. Your tests
already build them:

```bash
fixwitness check-edit pkg/module.py:function --from-tests            # the test files that name the function
fixwitness check-edit pkg/module.py:function --from-tests tests/x.py # or the ones you name
```

This runs your tests with pytest, records the arguments every call passes, and replays them on the old and the new
code, each in its own copy of the tree. A call that gives another result is reported as `DIFFERS`. The calls never
make it `SAME`: tests may not pass the values an edit treats differently, so agreement on them is reported as
`UNVERIFIED`, with the number of calls and any changed part no call notices. It runs your test code, so use it
only on a repository whose tests you would run yourself.

## Example: the agent's own wrong edit, caught

The request: *"Replace the NOT IN subquery with a form that runs faster on large tables."* The old query
(`examples/agent_edit/old.sql`):

```sql
select id, amount from orders where customer not in (select customer from blocked)
```

A plausible rewrite (`wrong_edit.sql`) passes its own tests:

```sql
select o.id, o.amount from orders o
where o.customer is not null
  and not exists (select 1 from blocked b where b.customer = o.customer)
  and not exists (select 1 from blocked b where b.customer is null)
```

Try it (`schema.sql` is in the same folder):

```bash
cp -r examples/agent_edit /tmp/demo && cd /tmp/demo && git init -q
cp old.sql q.sql && git add q.sql schema.sql && git -c user.email=a@b -c user.name=x commit -qm base
cp wrong_edit.sql q.sql
fixwitness check-edit q.sql
```

```
DIFFERS: q.sql does not behave like HEAD.
Why: 1 rows vs 0 rows
Smallest input, table orders:
  id,customer,amount
  10,,1.0
Smallest input, table blocked:
  customer
Old result: id,amount / 10,1.0     New result: (no rows)
```

When the blocked list is empty, `NOT IN` keeps an order with no customer; the edit drops it. `correct_edit.sql`
in the same folder is a correct rewrite and returns `SAME`. `tests/test_checkedit.py` runs both.

## Limits of the check

Limits: the check only sees the file you give it, runs on generated data (never your warehouse), and a
`SAME` can still miss an input kind the generator does not produce.

## Several files at once: `check_edits`

When an edit touches more than one model, or one model that others read, call `check_edits` (CLI: `fixwitness check-edits`)
instead of `check_edit`. With no path it takes every `.sql`/`.py` file changed against git HEAD, treats each `.sql` file as a
model named by its file name, and compares old and new for every edited model **and every model downstream of an edit**, with
the models combined down to the base tables. Each model gets SAME, DIFFERS (smallest input and both outputs) or UNVERIFIED.

```bash
fixwitness check-edits                 # everything changed against HEAD
fixwitness check-edits models/stg_orders.sql models/mart.sql --base origin/main
```

Needs a `schema.sql` (CREATE TABLE statements) for the base tables; it never guesses a schema for combined models. Limits, printed
with every answer: dbt Jinja is not read (compile first), dbt tests/docs/grants/hooks are not checked, readers outside the repo are
unknown, two models with the same file name in different folders are not told apart, and SAME is evidence on generated inputs, not a
proof.
