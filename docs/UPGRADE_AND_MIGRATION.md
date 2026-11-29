# Checking a migration or an upgrade with fixwitness

A migration (pandas to Polars, one SQL dialect to another, a dbt change) should not change a single number.
fixwitness checks that by running the original and the rewritten code on generated variations of your sample data
and comparing the outputs. This guide walks through three cases with commands that were run on this repository's
code (fixwitness 0.6.0).

## Before you start

- Install fixwitness and the libraries your code imports. Scripts are run with the `python3` found on `PATH`, so
  put the environment that has pandas and polars first on `PATH`. Otherwise the rewrite fails with
  `ModuleNotFoundError: No module named 'polars'`, which fixwitness reports as a failure of the fix.
- Keep a small CSV sample of the table your code reads. fixwitness generates its inputs from the first rows of it.

## Checking a pandas to Polars migration

Here `old.py` is the pandas original and `new.py` is the Polars rewrite. The sample `orders.csv` has 20 rows,
some with an empty `customer` and some with an empty `amount`.

```python
# old.py
df = pd.read_csv(sys.argv[1])
out = df.groupby("customer", as_index=False)["amount"].sum()
```

A first rewrite that looks right but keeps the NULL customer group, which pandas' `groupby` drops:

```python
# new.py (first attempt)
df = pl.read_csv(sys.argv[1])
out = df.group_by("customer").agg(pl.col("amount").sum().alias("amount")).sort("customer")
```

```bash
PATH=/tmp/fw/bin:$PATH fixwitness check --before old.py --after new.py --sample orders.csv --no-attacks
```

The start of the real output:

```
## fixwitness: FAIL

**The fix changes output on 3 valid inputs.**

For example: If the file is sample as given, the output has 7 rows instead of 6.
```

Fix the group (`drop_nulls("customer")`). The check then fails on a header-only file: Polars reads the empty
`amount` column as text, and `sum` fails. Pinning the type pandas infers fixes it:

```python
df = pl.read_csv(sys.argv[1], schema_overrides={"amount": pl.Float64})
out = (
    df.drop_nulls("customer")
    .group_by("customer")
    .agg(pl.col("amount").sum().alias("amount"))
    .sort("customer")
)
```

Run the same command again. The start of the output now:

```
## fixwitness: PASS, confidence 70/100 (LOW)

_Not a proof. The inputs are variations of the first rows of your sample. ..._
```

The rewrite passes on these 39 inputs. Its confidence is LOW because the sample has only 10 kinds of change.
Re-run the proof with `fixwitness replay .fixwitness/proof.json`; it prints `REPRODUCED` with the same verdict.

When the two scripts import different DataFrame libraries, fixwitness applies `--profile migration` by itself.
It compares numbers by value, so `1` and `1.0` are the same, and it reports crashes on malformed text as review
findings instead of failures. The report notes this in its "Kinds of input, notes and limits" section (it is
in `report.html`, not in the terminal output). `--profile none` turns it off. A changed value still fails with
either setting.

## Checking a SQL rewrite

Here a `COUNT(*)` is changed to `COUNT(amount)`. The two differ wherever `amount` is empty.

```sql
-- before.sql
SELECT customer, COUNT(*) AS order_count
FROM orders
GROUP BY customer
```

```sql
-- after.sql
SELECT customer, COUNT(amount) AS order_count
FROM orders
GROUP BY customer
```

```bash
fixwitness check --before before.sql --after after.sql --table orders=orders.csv
```

The start of the real output:

```
## fixwitness: FAIL

**The fix changes output on 131 valid inputs.**

For example: If the file is sample as given, `order_count` for 'alice' changes from 4 to 3 (and 2 more cells).
```

The SQL runs on DuckDB when it is installed, otherwise on SQLite. The engine is recorded in the proof.

## Checking a dbt change in a repo

In a git repository, `fixwitness check` checks every file you changed, against HEAD, and `fixwitness check --base main`
compares your branch with `main` instead. The README documents that a dbt project is compiled by dbt on both
versions, and that a dbt package is checked through its `integration_tests/` project. This section is based on
the README: we have not run it on a dbt project.

`--base main` uses the local `main` branch, so update that branch first if it is behind `origin/main`. (In our
clone the local `main` was behind `origin/main`.) We ran `fixwitness check --base main` in a repository that is
not a dbt project. It reported INCONCLUSIVE, because it could not work out how to run the Python files it found,
and listed the rest as not checked. That is what the tool reports when a file cannot be run, not a result for a
dbt model.

## Reading the result

Each run gives one verdict:

- **PASS**: no difference was found on the inputs that were generated. The report also gives a confidence
  score, which is 0 unless the verdict is PASS.
- **FAIL**: the change alters output on at least one valid input, or fails where the original runs. The report
  lists each case with a reproduction. Run `fixwitness replay .fixwitness/proof.json` to repeat it.
- **INCONCLUSIVE**: the check could not say anything. The usual reason is `not exercisable with this data`:
  the change tests a value or uses a column that no sample row contains, so identical output proves nothing.
  Add sample rows that exercise the change, then check again.

Exit codes: `0` for PASS, `1` for FAIL, INCONCLUSIVE, or a score below `--min-confidence`, `2` for a usage error.

A PASS is not a proof. fixwitness is differential testing on the input categories it generates, and the inputs
are variations of the first rows of your sample. A value that appears only further down the sample, or only in
production, can still change. Read the "Needs review" line as well: those are text-format differences that were
reported but did not fail the check.

## What is not covered

- **dbt version upgrades (for example dbt v1 to v2) are not supported by a dedicated mode yet.** fixwitness
  compares two versions of your code on one toolchain. To check an upgrade, you can run the same code on the
  old and new dbt versions in two separate environments and compare the outputs yourself. This has not been
  automated or tested by fixwitness.
- Migrations between libraries are checked on the sample only. The benchmark in
  `benchmark/migration/RESULTS.md` covers 8 tasks and one library pair, written by the author.
- Attack checks are off with `--no-attacks`, as in the examples above. Without it they cover only the built-in payloads.
