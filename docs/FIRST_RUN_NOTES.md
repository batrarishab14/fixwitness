# First-run notes: what a first-time user hits with `fixwitness check` and no flags

Method (30 Nov 2026): three throwaway projects, each in its own git repository, a change made, then `fixwitness check`
with no flags. Run first with the code on `main` (commit 93d1eb7, "before") and then with this branch ("after"). The projects:

| Project | What it is | Change |
|---|---|---|
| `p1` / `p1b` | a pandas function `revenue(orders)` in `etl/`, and a pandas script `jobs/summarize.py`, with CSVs in `data/` and `input/` | `size` to `count`; `sum()` to `sum(min_count=1)` |
| `p2` | a dbt project on DuckDB (`profiles.yml`, `seeds/orders.csv`, `models/revenue.sql`) | `count(*)` to `count(amount)` |
| `p3` | a plain `revenue.sql` and `orders.csv` | `count(*)` to `count(amount)` |

Every output below was produced by running the command in that project; paths are shortened. Two environments: a full one
(pandas, duckdb, sqlglot, dbt-core, dbt-duckdb installed) and a clean virtual environment with only `pip install fixwitness`.

**Already fine on `main` (no change needed):** the pandas function in `p1` with pandas installed found `data/orders.csv` by the
parameter name `orders` and reported the difference (13 s); in a clean environment it said
`the original uses pandas, which is not installed here (pip install pandas)`; `p3` and `p2` found their CSVs and seeds with no flag.

## Stuck points and their fixes

### 1. A script that names its data file in a folder fixwitness did not look in

`jobs/summarize.py` reads `input/sales.csv`. fixwitness looked in `data/`, `samples/`, `fixtures/` and a few more, not `input/`,
and ignored that the script spells the file out.

Before:
```
Report: .fixwitness/report.html
## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `jobs/summarize.py` | script | not checked | no sample input (CSV, JSON Lines or Parquet) found near p1b/jobs; pass one with --sample |

To see what is missing and the command that fixes it: `fixwitness doctor`.
```

Fix: a file the script names (`"input/sales.csv"`, relative to the script, the repository or where you are) is the sample when
exactly one exists; `input/` and `inputs/` are sample folders. The same script, written to read `sys.argv[1]`, before and after:

Before:
```
Report: .fixwitness/report.html
## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `jobs/summarize.py` | script | not checked | no sample input (CSV, JSON Lines or Parquet) found near p1b/jobs; pass one with --sample |

To see what is missing and the command that fixes it: `fixwitness doctor`.
```

After (found `input/sales.csv` by itself, and caught that an empty `amount` now gives an empty total, not 0.0):
```
Report: .fixwitness/report.html
## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `jobs/summarize.py` | script | **FAIL** | If a row has an empty `amount`, `amount` for 'east' changes from 0.0 to empty. |

---
```

### 2. A script that reads a fixed path: the error said nothing about what to change

The same script before it was changed to read `sys.argv`: fixwitness gives a script the sample path as an argument. The old
message was cut off at "Tried:" in the table, with the real error buried 200 characters from the end of a line.

Before (the table row, after passing `--sample input/sales.csv` to get past stuck point 1; `--dry-run` printed the three attempts as tails of tracebacks):
```
| `jobs/summarize.py` | script | not checked | could not work out how to run the original. Tried: |
```
After:
```
Report: .fixwitness/report.html
## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `jobs/summarize.py` | script | not checked | the original did not run on the sample: OSError: Cannot save file into a non-existent directory: 'output' |

`jobs/summarize.py`:

```
fixwitness tried these ways of calling it:
  python3 {script} {input} {output}: OSError: Cannot save file into a non-existent directory: 'output'
  python3 {script} {input}: OSError: Cannot save file into a non-existent directory: 'output'
  python3 {script} < {input}: OSError: Cannot save file into a non-existent directory: 'output'
The script names fixed files ('input/sales.csv', 'output/summary.csv'). fixwitness gives a script the sample as its first argument and expects the result at its second: read sys.argv[1] and write sys.argv[2], or wrap the script in a small file that does and pass it with --run.
Pass the command with --run, e.g. --run 'python3 {script} {input} {output}'
```
```

### 3. SQL ran on SQLite without saying why it might matter

With only `pip install fixwitness`, SQL runs on SQLite, whose SQL differs from DuckDB's and from a warehouse's. The report said
`SQL on sqlite` in a line of small print; the `pip install duckdb` hint existed only in `report.html`.

After (`p3`, clean environment; the line is new in the terminal report):
```
- Note: SQL engine: sqlite (pip install duckdb to check with DuckDB's SQL, which is closer to a warehouse's)
```
### 4. dbt project checked without dbt, with no hint in the terminal

Without `dbt-core` and `dbt-duckdb`, a dbt project is checked with fixwitness's own rendering of `ref()`, `source()` and
`config()` only, so macros and packages are not supported. The result looked the same as a dbt-compiled one; the explanation was only
in `report.html`.

After (`p2`, clean environment):
```
- Note: dbt: dbt-core and dbt-duckdb are not installed, so models are rendered by fixwitness (ref, source and config only); pip install dbt-core dbt-duckdb (or: pip install 'fixwitness[dbt]') to check projects that use macros
- Note: SQL engine: sqlite (pip install duckdb to check with DuckDB's SQL, which is closer to a warehouse's)
```
### 5. The dbt project was named `.`

When the dbt project is the repository root, the table row, the heading and the proof folder were called `. (dbt project)` and
`._dbt_project`. Now the folder's name is used (`p2 (dbt project)`, `.fixwitness/p2_dbt_project/`).

### 6. `fixwitness` with no command printed an argparse error

Before:
```
usage: fixwitness [-h] [--version]
                  {check,init,replay,accept,setup,doctor,ui,demo,categories,mcp} ...
fixwitness: error: the following arguments are required: command_name
[exit 2]
```

After:
```
fixwitness checks that a change to your data code does what it should and nothing else.

  fixwitness check            check every file you changed in this git repository (against HEAD)
  fixwitness check --base main   ... against the branch main
  fixwitness doctor           what is installed and what is missing, with the command to fix it
  fixwitness --help           every command and option
[exit 0]
```

### 7. "Nothing to check" and "not a git repository" gave no next step

Before:
```
fixwitness: nothing to check in this change
[exit 0]
fixwitness: nothing to check: nogit is not inside a git repository; use --before and --after instead
[exit 2]
```
After:
```
fixwitness: nothing to check in this change: no file differs from HEAD. Edit a SQL, dbt, pandas or script file and run it again, or compare with another branch: fixwitness check --base main
[exit 0]
fixwitness: nothing to check: nogit is not inside a git repository; compare two files instead, e.g. fixwitness check --before old.sql --after new.sql (add --sample data.csv for a script)
[exit 2]
```
### 8. A note about reduced cases would have been invisible

The new `--time-budget` reports `ran 120 of 300 cases to stay within 10 minutes`. Notes like this were only written to
`proof.json` and `report.html`. The terminal report now shows the notes that change how a result is read or name a one-line fix
(the budget, SQLite instead of DuckDB, dbt not installed, and the auto-detected dialect), for a PASS as well as a FAIL.

### 9. SQL written for a warehouse failed on every input, with no reason (step 3: dialect)

A model using a Snowflake-only function (`zeroifnull`) fails on DuckDB, and the dead end said nothing about why or what to do.
Two projects, both with `zeroifnull(sum(amount))` and the same `count(*)` to `count(amount)` change:
`p5` (a plain `revenue.sql` and `orders.csv`) and `p4` (a dbt project whose `profiles.yml` says `type: snowflake`).

Before (both `p4` and `p5`):
```
| `revenue.sql` | sql | INCONCLUSIVE | no valid input could be compared (the original failed on all of them) |
```
After. The dialect is found, used and said (`p5`, from the SQL's own words; `p4`, from the profile):
```
| `revenue.sql` | sql | **FAIL** | On the sample as given, `n` for 11 changes from 1 to 0. |
...
- Note: SQL dialect auto-detected: snowflake (the SQL uses ZEROIFNULL, which only snowflake has); translated to duckdb with sqlglot. Pass --dialect NAME to choose another
- Note: SQL dialect auto-detected: snowflake (dbt profile 'shop' in profiles.yml: type snowflake); translated to duckdb with sqlglot. Pass --dialect NAME to choose another
```
Where the dialect is not found or is ambiguous, the report says that too (`SQL dialect not detected: ...`): a profile whose targets use
different adapters, or SQL with words of two dialects. When `--dialect` is given it wins and nothing is detected.
And when the original still fails on every input, the reason now carries the first error and the fix:
```
no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: CatalogException: Catalog Error: Scalar Function with name zeroifnull does not exist!); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot
```

## Not fixed, seen

- `p2` with dbt installed took 52 s the first time (dbt builds both versions; later runs reuse the compile in `~/.cache/fixwitness/dbt`).
  Not changed here.
- The wording of one finding in `p1`: for the case "extra column at the end" the report said `n` for 'east' changes from 1 to 0
  while the row detail under it says 2 to 1 (the sentence describes the shrunk input, the detail the full one). Not changed here.
- `pip install -e ".[dev]"` (in `study/PARALLEL_HANDOFF.md`) warns that the extra `dev` does not exist; the tests need
  `pytest` and the optional libraries only.
