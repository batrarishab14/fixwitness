# fixwitness as a pre-commit hook

Before each commit, the hook runs `fixwitness check --no-attacks`: every staged change to SQL, dbt, DataFrame
code or a script is run against HEAD on edge-case inputs built from your sample data, and the commit is
stopped if the output changes. pre-commit sets unstaged edits aside while hooks run, so the check sees what
the commit will contain.

## Set it up

```bash
pip install pre-commit "git+https://github.com/batrarishab14/fixwitness"
fixwitness setup pre-commit     # adds the hook to .pre-commit-config.yaml
pre-commit install
```

or add it yourself:

```yaml
repos:
  - repo: https://github.com/batrarishab14/fixwitness
    rev: 9db9a7059183024bb0409431e10ec0752c458af3  # a commit on main; setup fills in the latest
    hooks:
      - id: fixwitness
        # additional_dependencies: [duckdb, sqlglot]   # DuckDB engine, warehouse dialects (--dialect)
```

- **`rev:` must be a commit.** fixwitness has no release tags for the hook yet: the only tag, v0.4.0, is older
  than the hook, so a plain `pre-commit autoupdate` fails with `.pre-commit-hooks.yaml is not a file`.
  `fixwitness setup pre-commit` looks up the latest commit on main and pins it. To move to a newer one:
  `pre-commit autoupdate --bleeding-edge --repo https://github.com/batrarishab14/fixwitness`.
  `rev: main` works too, but pre-commit warns that it is a mutable reference and never updates it.
- **Extras.** The hook runs in pre-commit's own environment, not yours: list optional libraries under
  `additional_dependencies` (`duckdb`, `sqlglot`, `pandas`, `polars`, `pyarrow`). Without them, SQL runs on
  SQLite.
- **Hooks.** `fixwitness` has the default time budget (600 seconds); `fixwitness-fast` stops after 30 seconds
  and runs fewer cases when needed (the report says how many).
- **Which files.** It runs when a staged file ends in `.sql`, `.py`, `.yml`/`.yaml`, `.csv`, `.json`/`.jsonl`,
  `.ndjson`, `.parquet` or a script extension (`.sh`, `.js`, `.rb`, `.pl`, `.r`, `.php`). A commit of only
  `.md` files skips it. Reports go to `.fixwitness/`, which ignores itself in git, so `git add -A` after a
  failed commit leaves them out.
- `fixwitness-fast`, the script extensions and the self-ignoring `.fixwitness/` folder came in December 2026;
  pin a commit from then on to have them.
- To commit anyway: `git commit --no-verify`, or `SKIP=fixwitness git commit`.

## Checked end to end

A throwaway repository like the README quick start (`orders.csv` and `count.sql`), pre-commit 4.7.0,
Python 3.13, the hook from this repository pinned to a commit:

| Staged change | Result | Time |
|---|---|---|
| `count(*)` to `count(amount)` (changes the number) | Failed, exit 1 | 5.6 s, including pre-commit's first install of the hook |
| the same query reformatted, with a table alias | Passed, exit 0 | 1.4 s |
| only a `.md` file | Skipped, exit 0 | 0.2 s |
| `count(amount)` staged, the unstaged file reverted to `count(*)` | Failed, exit 1 (the staged content is checked) | |
| a reformat staged, an unstaged `count(amount)` edit | Passed, exit 0 | |
| a reformat staged, an untracked `scratch.sql` lying around | Passed, exit 0 | |

The same cases gave the same results with `fixwitness-fast`, and with
`additional_dependencies: [duckdb, sqlglot]` (the report then says `SQL on duckdb`).

The blocked commit, after `fixwitness setup pre-commit` in that repository:

```text
$ git commit -m "count only rows with an amount"
fixwitness (does the change give the same results?).......................Failed
- hook id: fixwitness
- exit code: 1

Report: .fixwitness/report.html
## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `count.sql` | sql | **FAIL** | On the sample as given, `n` changes from 3 to 2. |
...
**The fix changes output on 34 valid inputs.**
```
