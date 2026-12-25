# How it works

fixwitness answers one question: does the new code give the same output as the old code? It never needs your production data.

1. **Generate inputs.** From a table schema (or a small sample), it builds many small input tables that include the edge cases data code gets wrong: NULLs, empty strings, padded text, repeated keys (join fan-out), number boundaries, dates at month ends. With a sample, most inputs are variations of its first rows.
2. **Run old and new.** Both versions run on every generated input, on DuckDB (or SQLite). For another SQL dialect, sqlglot translates it first (`--dialect`).
3. **Compare.** Outputs are compared cell by cell (row order ignored unless the SQL orders them).
4. **Minimize.** When they differ, the input is shrunk to the smallest tables that still show the difference, so you read two rows, not two thousand.
5. **Record.** The run writes `proof.json` (inputs, seed, outputs) that `fixwitness replay` re-runs later.

Example (`sql-equiv`, no data anywhere): `NOT IN` against `NOT EXISTS`.

```bash
fixwitness sql-equiv old.sql new.sql --schema schema.sql --proof proof.json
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
exit=1
```

A NULL `customer` makes `NOT IN` return nothing but `NOT EXISTS` return the row.

## The planner flag

`--planner` (off by default, experimental) makes `sql-equiv` pick inputs with an input planner instead of the default generator. On the example above, `fixwitness sql-equiv old.sql new.sql --schema schema.sql --planner` printed the identical output and exited 1 (checked with `diff`, 22 Dec 2026). It has not been measured to do better, so leave it off unless asked.

## What it cannot judge

PASS is evidence on generated inputs, not a proof. See the Limits section of the [README](../README.md).
