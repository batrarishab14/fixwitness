# Changelog

## 0.6.0 (not yet published to PyPI)

- `check-edit`: a condition in a `SELECT` with no `FROM` is now measured; edits that touch it are no longer always
  unverified.
- `check-edit`: `a >= b` written as `b <= a`, or `AND` and `OR` terms in another order, no longer count as a changed
  condition that has to be exercised.
- `sql-equiv` and `check-edit`: "same" now also needs matching set operators (with or without `ALL`), `DISTINCT` and
  `DISTINCT ON`, `GROUP BY` keys, `LIMIT` and `OFFSET`, join kinds, aggregate functions, window partitions, orders and
  frames, and the `ORDER BY` that picks rows for `LIMIT` or `DISTINCT ON`; otherwise the answer is "unverified" and names
  the part. A declared key or a `LEFT JOIN` that cannot change the rows is not counted.
- `check-edit`: no longer answers "same" when which rows count as duplicates changed (`GROUP BY` or `DISTINCT` keys),
  and no longer reports `ROW_NUMBER() OVER ()` numbering as a difference.
- `check-edit`: when it finds no difference, it looks again on long key/value rows and on dates decades apart. This
  second look can only answer "differs".
- `verify` (BigQuery): more edits get an answer without table definitions; a difference in output columns no longer
  crashes the report.
- Python checks: fixed a wrong "same" for functions that take any object, where records with differing keys give
  different results; text and constants both versions name are tried, and a changed line that never ran gives no verdict.
- `verify`: a change of `UNION ALL` to `UNION` (or the same on `INTERSECT` and `EXCEPT`) is never answered "same" when
  no input could show it.
- Python checks: an alias that repeats a name and a column selection before a grouping are no longer answered "cannot
  tell".
- `dbt-check`: a model that reads a seed with undocumented columns gets an answer when a column shares its name with a
  `SELECT` alias.
- `verify --engine sqlserver`: scripts that read the current time run with it fixed; named arguments of `EXEC` are not
  asked for; a byte-order mark is ignored.
- `airflow`: a changed earlier query is no longer covered by a "no difference" answer, a task is reported as renamed only
  when its code is the same, and examples no longer depend on a small made-up `LIMIT` or a skipped first row.
- `verify --engine oracle`: scripts that read the current time run with it fixed.
- `verify --engine mysql`: a `--schema` too wide for utf8mb4 is built in latin1, and tables that point at each other
  can be emptied between runs.
- `verify --engine mysql`: upgrade scripts and schema files with loader-style comments, zero-date defaults or already
  applied statements now run, and the answer says what was left out.
- `verify --engine`: upgrade scripts are run when `--schema` already holds the columns or indexes they add; spacing in a
  definition is no longer a change.
- `airflow`: statements with numbered parameters (`$1`) can run.
- `airflow`: when the SQL is unchanged, changes to the schedule, tasks, task settings and task order are named
  (`SETTINGS_CHANGED`).
- `airflow`: `MSCK` and `EXPORT DATA` scripts are read; `INSERT ... SELECT *` can run; moving repeated statements into
  one helper no longer changes the rows shown.
- `airflow`: catalog queries run against made-up catalog tables; random values and new UUIDs are fixed; more statements
  are compared or listed with the reason; "no SQL was found" says whether some may be unread.
- Python checks and pandas to Polars: more library moves get an answer; results that are always empty no longer count as
  the same.
- `dbt-check`: stops at `--time-limit` (default 600 s) with a partial answer.
- `try`: passes over commits dbt cannot compile, and imports or builds the project's own package when it is not
  installed.
- `version-diff`: a version that crashes, or a function that returns nothing, is UNVERIFIED (exit 3), not PASS.
- `verify` (BigQuery): `|> RENAME` is read, renamed output columns are reported from the SQL alone, and a changed `//`
  comment in a JavaScript function body is no change.
- `equiv` / `check-edit` (pandas, Polars): fixed a wrong "same" when the code adds an accessor or namespace: both
  versions ran the new one. Code that registers over a property now loads.
- Python checks: arguments that are objects of your own classes are built, and a file that does not load as a whole is
  loaded for the function and what it uses.
- Python checks: rewrites that drop a step which only restates the data are no longer answered "cannot tell".
- `verify --engine`: a changed column data type is reported as a difference; the answer names a `--var` value no
  template branch asks for, suggests one for a table-name parameter, shows both errors when neither script runs, and is
  no longer "same" when only one script drops an object that the test database does not hold.
- `verify --dialect tsql` with `--schema` and a SQL Server URL runs on that server.
- `verify`: rewrites with subqueries, wrapped sources, `IS NULL` cases and named-dialect window order now get a verdict.
- Python checks: code that names the integer limits (`sys.maxsize`, `np.iinfo`) is also run on floats past them.
- `upgrade sqlserver QUERY.sql --schema tables.sql --from 110 --to 160`: runs a script under two database compatibility
  levels on one throwaway SQL Server and shows the rows on which the results differ. It never reports success.
- `upgrade mysql`, `postgres` and `sqlserver` also try geometry written as text, long documents for full-text queries
  and times around a written time.
- `verify`: a BigQuery query that spells one column two ways (`itemid`, `ITEMID`) no longer fails every generated input.
- `verify` / `equiv --before`: Python results name the old file instead of `None` or `HEAD`.
- `equiv` / `check-edit`: when both versions return a function, the two are called on sample columns and a difference is reported; `check-edit` no longer prints empty `null` results for returned values.
- `check-edit`: a module that imports by name only literal, pure modules (an optional-dependency helper) is no longer refused, and a numpy `False` returned by your tests' calls is the same answer as `False`.
- PostgreSQL checks (`--postgres-local`, `check-edit --dialect postgres`): fixed false differences from inputs that
  repeat a declared primary or unique key or leave a NOT NULL column empty.
- `check-edit`: a function that picks a hash algorithm with `getattr(hashlib, name)` is no longer treated as impure, so your tests' calls are tried on it.
- `equiv`: a fitted method given fewer columns is tried early, so a slow machine no longer runs out of time first.
- `airflow`: strings appended later are part of their statement; a list built as text is read; statements for other
  databases or with column lists built at run time are listed instead of refused; unrelated results are not paired.
- `airflow`: table names passed as parameters, `insert_rows` upserts and strings that start with `SET` are read; a table written by one version that the other file names but is not seen to write is not called a difference.
- `airflow`: the current time is fixed while statements run, made-up values take the column's type, and added or removed statements show the rows they write or return.
- `airflow`: `hook.insert_rows` with a written-out table and columns is read as the INSERT it runs, so switching it for the same SQL is not a new statement.
- `airflow`: no longer reports "no difference" when rows differ but change between runs, such as rows with the current time; statements only added or only removed are listed instead of compared.
- `airflow`: stand-ins for functions used in FROM or called with named arguments, numbers named in a condition are tried as input values, and a changed call to a function that is not in the file is listed as changed statements instead of "no difference".
- `airflow`: values filled in while the file runs and `:name` parameters are given made-up ones; tables with no named column get rows; an `UPDATE` no longer fails while column types are learned.
- `fixwitness airflow OLD.py NEW.py`: reads the SQL of an edited Airflow file without running it and shows the input rows on which the changed statements differ on a local Postgres.
- `airflow`: a difference that depends on whether a guessed timestamp column stores a time zone is not claimed.
- `airflow`: rows with different spacing and letter case are tried when the SQL trims or changes case, and two versions
  that name different run-time placeholders are listed rather than called different.
- `airflow`: more statements are answered: SQL written for another database and inserts that cannot run are
  reported as such, and referenced keys and counter columns are learned.
- `airflow`: columns handed to PostGIS functions get shapes, MySQL casts and conditions filled in at run time are listed
  instead of refused, and a changed column name is shown even when no rows are returned. Adding a schema to a table name is
  not reported as a difference.
- pandas to Polars: a date column is no longer reported as changed, column-name arguments get column names, and two harmless edits are no longer answered "cannot tell". A check that could spend a minute reading a whole library now finishes in seconds.
- `upgrade mysql` and `upgrade postgres --from --to` compare numbers with every printed digit, notice a changed row
  order when the ordering column is not selected, compare only rows both servers accept, and try rows for hash
  comparisons, summed fractions, patterns held in a column, end anchors and back-references.
- `equiv` / `check-edit` (pandas): when column types were guessed and the only difference is the old code rejecting a
  guessed type, the answer is now unverified, not different.
- `equiv` (pandas): fixed a false FAIL for functions whose `SCHEMA` declares the columns. The input with rows and no
  columns is now tried only when no columns are declared.
- `verify`: the same fix for plain SQL. A column the query itself uses as text is not retried, in `dbt-check` too.
- `dbt-check`: fixed a wrong "same" when an edit adds a cast to text on a column whose type is not stated. If the two
  versions do not match with that column loaded as an integer, the answer is now unverified and says why.
- `--from-tests` and the test fallback also try edge values (empty, one element, a missing value) on the calls the tests
  make; a difference counts only when both versions answer that call.
- `check-edit`: when a Python function's inputs cannot be generated, the project's tests as they were at `--base` are
  run to supply them (`--no-tests` turns this off). The message now says when the tests did not start.
- `--from-tests`: calls holding a weak reference, or an object of a class with `__getattr__`, can now be recorded.
- `equiv` / `check-edit`: fixed wrong "same" answers. Results of functions that take plain values are now compared in
  full (pandas, Polars and NumPy values, deeply nested objects, `__slots__`), changes a call makes to its arguments are
  compared, and a result that cannot be read (a generator, two differently written functions) is unverified.
- A categorical column or value now compares by its categories and their order, and pandas caches are ignored.
- `equiv` / `verify`: an argument named `freq` or `frequency` gets a frequency string, and a `Hashable` argument a
  column name, so more functions can be called.
- `dbt-check`: a project with a local package (such as `local: ../`) could be answered "same" for a real change,
  because the base reused the installed link to the edited code. Such packages are now installed for the base itself.
- `dbt-check`: reusing installed packages for the base also copies their lock file, so dbt no longer stops with
  "found only N package(s) installed".
- `fixwitness try` takes a function's inputs from the project's tests when they cannot be generated, and installs
  again on the next run after a failed install.
- New `fixwitness try`: a first answer on a project with no settings. It finds a change it can check, sets up the
  declared dependencies (and a throwaway DuckDB profile for dbt), stops after 5 minutes, and says why when it cannot.
- Python checks: no "differs" only because an object set its attributes in another order, or because a NumPy boolean or
  integer replaced a plain one. A difference in a returned value no longer crashes `check-edit`.
- `dbt-check` copies the installed packages to the base when both versions declare the same ones.
- `dbt-check`: when `dbt deps` cannot download the hub packages, they are fetched with git instead, including packages
  whose repository moved; a committed `package-lock.yml` is left as it was. Two runs can fetch the same package at once.
- `dbt-check`: a changed test that counts the same failures but returns other values in the same columns (what
  `--store-failures` saves) is reported as different.
- `equiv`: a column the old code asks for is also learned from `Column not found` and Polars `ColumnNotFoundError`.
- SQL checks: a changed condition that cannot be measured (for example inside a correlated subquery) now gives an
  unverified verdict instead of "same".
- pandas to Polars: an old file that does not import pandas by name is still run on pandas, and a plain text or number parameter is not given a table.
- `equiv` / `verify`: two numbers that differ only in the last digits no longer pair the wrong rows and report a difference.
- A pandas function that edits its argument in place, moved to Polars, and returns the frame is no longer reported as different for that alone: the returned values are compared and the edit is noted.
- A pandas function moved to Polars can now take lists of records, arrays, single values and points in time, `verify` accepts `FILE.py:FUNCTION`, two false differences are gone (-0.0 against 0.0, and group keys that pandas holds in the index), a Polars type error on guessed column types is now inconclusive, and frames returned from plain values are compared by their data.
- `equiv` / `check` (pandas, Polars): "no difference" now needs inputs that could have shown one. Richer random tables are
  tried, then each changed part is broken on purpose; if no input notices, the answer is inconclusive and names the part.
  Some harmless rewrites that were answered PASS are now inconclusive for that reason.
- SQL checks: the same holds when an edit also adds or removes a `SELECT` or `CASE`.
- SQL checks: no "same" for an `AND`/`OR` regrouping, a changed `CASE` result or a changed `HAVING` term that no
  generated row exercises.
- A change inside one branch of an `OR` (or under `NOT`) is called the same only when some generated row reaches that
  branch and the changed condition decides the result both ways. Such a change could be called the same before.
- Python checks: `--from-tests` sees through decorators that do not use `functools.wraps` and compares objects that hold
  nothing; the old copy of the tree now gets the working tree's built extension modules when the edit leaves their
  sources alone.
- `equiv` / `check-edit`: a function of `returns` or `prices` now gets inputs without a schema: a series with one row per
  day, and on every second input a table of two.
- A newly passed argument is now one of the parts broken on purpose.
- `check-edit --from-tests`: `zip`, `map` and similar results are compared by their items, random generators by their
  state, and deeply nested values no longer count as uncomparable.
- `check-edit --from-tests` no longer answers "same". Test calls can show a difference, but an edit for values the
  tests never pass looks exactly like no edit, so agreement is now unverified; the answer names any changed part that no
  call notices. Two-level indexes can be compared, a tracked but deleted test file no longer crashes the run, and an unverified
  Python answer mentions the flag.
- `equiv` / `check` (pandas, Polars): "no difference" now needs inputs that could have shown one. Richer random tables are
  tried, then each changed part is broken on purpose; if no input notices, the answer is inconclusive and names the part.
  Some harmless rewrites that were answered PASS are now inconclusive for that reason.
- The check for untested conditions now runs inside nested queries (a `WITH` on a subquery, as in models inlined by
  `dbt-check`). It was skipped there, so a change that no generated row exercised could be called the same.
- `dbt-check` / `dbt-impact` are faster on edits that change results: models are checked side by side in their own
  processes (`FIXWITNESS_WORKERS=1` turns this off), the same loaded rows serve the old and the new query, and the
  check for untested conditions stops as soon as its answer is settled. Answers are unchanged.
- `dbt-check` / `dbt-impact`: when every changed model gives the same result with the same columns and types, the models
  downstream take that answer without being run.
- `dbt-check`: a model whose macro, not only its own file, branches on `flags.WHICH` is also read as `dbt run` builds it.
- `dbt-check --build-upstream`: builds the models that the changed ones read before compiling, for macros that read a
  table's columns.
- `upgrade mysql` and `upgrade postgres` no longer exit 0 when they find no difference: the result is `UNVERIFIED`
  ("could not confirm", exit 2).
- `upgrade mysql` and `upgrade postgres --from --to` also try rows built for JSON paths, regular expressions across
  lines, bucket borders, related line segments, full-text search words and large powers of ten.
- The database volume is removed with its throwaway container.
- `upgrade mysql` compares a query that reads only `information_schema`, instead of saying table definitions are missing.
- `upgrade mysql` no longer prints PASS when it finds no difference: it prints NO DIFFERENCE FOUND and says that this
  does not show the upgrade is safe.
- `fixwitness upgrade postgres QUERY.sql --schema S --from 11 --to 17`: the same query on two `postgres` images, on the
  same generated rows. On new cases it misses about 4 in 10 documented behaviour changes, so a PASS is weak evidence.
- `fixwitness upgrade mysql QUERY.sql --schema S`: the same query on MySQL 5.7 and 8.4 (or any two `mysql` images), on
  the same generated rows: a failure, different rows or a different row order is reported.
- `verify --engine sqlserver|mysql|oracle|db2`: both SQL scripts run as written on a real database that fixwitness starts in a throwaway Docker container; result sets, tables left behind and column types are compared.
- `verify --engine --engine-url`: scripts could write to other databases on that server (for example
  `other.table`). They now run under a new login limited to the test database; Db2 no longer takes a URL.
- `dbt --postgres-url`: the project's SQL runs read-only and one statement at a time, so it cannot commit changes.
- `verify --engine mysql`: a change inside a `/*! */` comment is no longer ignored (it could be reported as PASS).
  `#` comments, escaped quotes and `DELIMITER` are read as the mysql client reads them, new ids are the same on every
  run, and a `--schema` file that names its own database, lists a child table before its parent or gives text columns a
  default now loads. A table that `--schema` declares but the server refuses is no longer replaced by a guess.
- `verify --engine sqlserver|mysql`: scripts that switch database are not run, and `--schema` statements that would
  leave the test database are skipped.
- `verify --engine`: rows respect the keys, unique, foreign key and check constraints of `--schema` (such schemas used to get no answer); tables behind a view in `--schema` are filled; values are chosen that pass `BETWEEN` and shifted columns; more SQL*Plus lines are left out.
- `verify --engine`: a changed default, constraint, index, view or routine is no longer called the same when the rows match; views, routines and altered columns from one run no longer break the next; scripts that create their own tables need no `--schema`; Oracle scripts with SQL*Plus lines and mixed SQL and PL/SQL run; on MySQL the current time is held fixed for both scripts.
- `verify`: when table definitions are missing and the two queries name different output columns, that is reported as a difference, and a change of only spacing or comments as no difference (both read from the SQL).
- First try on a dbt project: words in a Jinja comment are no longer read as table names, and `dbt-check` with no
  `profiles.yml` prints the lines to save for a DuckDB project.
- `dbt-check` / `dbt-impact`: a query that differs only in comments, spacing or an optional `outer` or `inner` join keyword is the same without running it.
- `dbt-check` / `dbt-impact --unit-tests`: the dbt unit tests now work for models whose macros read the warehouse's columns (`overrides: macros:`), incremental and ephemeral models, new or changed parents, and edits that only add or remove columns; given rows carry their types. When dbt cannot run such a test, none is written and the reason is given. On 60 real commits not used for the fixes, the test passes on the old model and goes red on the new one for 34 of 45 different models on DuckDB and 38 of 52 on Postgres.
- `dbt-check`: a model that branches on the dbt command (`flags.WHICH`) is now read as `dbt run` builds it, not as
  `dbt compile` shows it, so it is no longer reported different for code a run never executes, and a change inside the
  run branch is no longer missed. Where that SQL cannot be rendered the model is unverified, and no unit test is written
  for such a model. Unit tests also fit 32-bit float columns, and Postgres column types of parent models computed by the check.
- dbt unit tests are now written for more models whose template is steered by a macro that reads the warehouse (a
  column list looped over, an `{% if %}` on whether a table exists, `dbt_utils.star` inside a block): `dbt-check` notes
  what those macros returned while it compiled, on both sides, and overrides them with it.
- A check stopped at its time limit now stops using CPU and memory, and checks of very wide models no longer run out of memory.
- `fixwitness check`: every changed file, checked the way that fits it (dbt, SQL, pandas, Polars, PySpark, scripts).
- `fixwitness verify`, `sql-equiv` and `equiv`: old against new, with the smallest input where they differ.
- `fixwitness dbt-check`: same, different or unverified for every changed and downstream model, with a dbt unit test
  for each difference. When an edit is inside `is_incremental()`, both incremental queries are compared too: a
  difference is reported; no difference stays unverified.
- `fixwitness upgrade pandas|polars|duckdb|postgres`: the same code under an old and a new version.
- `check-edit` and `check-edits` for AI coding agents, an MCP server, a GitHub Action and a pre-commit hook.
- Snowflake and BigQuery SQL through sqlglot, with notes on where the result may not transfer.
- Replayable proof records.
- Postgres projects: the check that changed query parts can be told apart now runs on schema-qualified table names, and a
  model that hits its time limit no longer affects the answers for the models after it.
- `check-edit --from-tests`: old and new compared on the arguments your own tests pass to the function.
- Postgres SQL checked on a local Postgres, Databricks/Spark SQL on a local Spark, SQL written inside Python files.
- A check can no longer compare an already imported package's copy in place of the repository's file.
- `fixwitness demo` shows one silent change from an AI-style SQL edit, with its dbt unit test. The six built-in
  script examples are `fixwitness demo --all`.
- dbt's cross-database macros are rendered in the project's own dialect (Snowflake, BigQuery, Postgres, Redshift,
  Databricks), and two queries that both fail because of their own text now come back unverified, not the same.
- `dbt-check` and `dbt-impact` now read `unique` and `not_null` tests on dbt sources, not only on seeds, and generate
  more inputs (keys, repeated patterns and delimiters, half values). Projects with source tests can take longer.
- `sql-equiv` and the checks built on it: text columns that both queries cast to a date, time or number now get values
  that cast, and rows that only empty tables produce no longer count as evidence for "same".
- `dbt-check` and `dbt-impact` no longer call a model different when only one version's compile found its table in the
  database (a macro such as `union_data` then writes `select ... limit 0`): it and its readers are unverified.
- The PyPI distribution name is `fixwitness-data`. `pip install fixwitness` installs a different, unrelated project.
- Postgres SQL runs on a real local Postgres and Databricks/Spark SQL on a local Spark (`--postgres-local`,
  `--spark-local`), and SQL written inside Python files (Airflow operators, database hooks) is checked:
  [docs/SQL_ENGINES.md](docs/SQL_ENGINES.md).
- `upgrade mysql` and `upgrade postgres --from --to` also try GeoJSON documents, XML with CDATA sections and
  entities, characters added to newer Unicode versions and characters whose `unaccent` rules changed.
- `dbt-check`, `dbt-impact` and `check-edits` without sqlglot now say which package to install instead of failing with
  a stack trace.
- `upgrade mysql` and `upgrade postgres --from --to` also derive input values from column types and the literals in
  the script: geometry, byte strings, intervals, dates past 2038 and accent, case and repeated forms of text.
- `airflow`: a changed date window is shown with rows that differ; a changed time zone, unseparated value or table
  definition is no longer answered "no difference"; task ids repeated across DAGs are compared per DAG.
- `airflow`: a query the new file may build at run time is no longer listed as removed or added; SQL written in a
  message line is not read as run; a changed command with a run-time part and added parameters are named.
- `airflow`: a table emptied in a loop is no longer listed as not emptied, a start date rewritten without its midnight
  is not listed as changed, and added or removed tasks are named beside the row comparison.
- `airflow`: statements moved into another module, and a query whose condition is held in a variable, are no longer
  reported as no longer run or as removed and added.
- `airflow`: a statement written in only one of the two files is no longer called removed or added, changed SQL text
  that was not read is said to be unread, and the `--json` lists are now `only_in_old` and `only_in_new`.
- `try` answers on more projects within its time budget.
- Checks of one query or model run on idle cores and finish sooner (`FIXWITNESS_THREADS=1` turns this off).

## 0.4.0 (23 November 2026)

First public release.
