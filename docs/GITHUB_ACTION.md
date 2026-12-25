# fixwitness GitHub Action

**Did my migration or upgrade change my numbers?** On every pull request, the Action runs the old version (the
base commit) and the new version of each changed SQL file, dbt model, DataFrame function or script on about a
hundred edge-case inputs built from your sample data, compares the outputs cell by cell, and reports the smallest
input where they differ. The report goes to the job summary, to one pull-request comment that is updated on every
push, and to a `fixwitness-proof` artifact.

The Action is a composite action (`action.yml` at the repository root). It installs fixwitness from its own
checkout, so nothing is downloaded from PyPI for fixwitness itself; only the optional libraries named in `install`
come from PyPI.

## Copy-paste workflow

Save as `.github/workflows/fixwitness.yml`:

```yaml
name: fixwitness
on:
  pull_request:
    paths: ["**.sql", "**.py", "models/**", "macros/**"]   # optional: narrow to where your data code lives

permissions:
  contents: read          # check out the code
  pull-requests: write    # post and update the report comment

jobs:
  fixwitness:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0            # the base commit must be available (the Action also fetches it when missing)
      - uses: batrarishab14/fixwitness@main   # replace main with a release tag or commit SHA once you rely on it
        id: fixwitness
        with:
          install: duckdb,pandas    # only what your code needs
          # args: "--dialect snowflake"
          # sample: data/orders.csv
```

Without `pull-requests: write` the check still runs and the job summary still has the report; only the comment is
skipped, with a warning. Pull requests from forks get a read-only token, so they get the summary but no comment.

To act on the result in a later step:

```yaml
      - if: always() && steps.fixwitness.outputs.verdict == 'REVIEW'
        run: echo "Differs only on edge cases the sample data does not contain"
```

## Inputs

All inputs are optional.

| Input | Default | What it does |
|---|---|---|
| `path` | empty | File or folder to check. Empty: every SQL, dbt, DataFrame or script file the pull request changed. |
| `sample` | empty | Sample input data (CSV, JSON Lines or Parquet). A sample next to the code is found automatically. |
| `command` | empty | Entry command when the change spans several files, e.g. `python3 etl/run.py {input} {output}`. |
| `base` | empty | Git revision holding the old version. Empty: the pull request's base commit, else `HEAD`. |
| `config` | empty | Path to a `fixwitness.toml`. `./fixwitness.toml` is used when nothing else is given. |
| `args` | empty | Extra `fixwitness check` options, split on spaces, e.g. `--dialect snowflake`. |
| `install` | `duckdb` | Extra libraries, comma-separated: any of `duckdb`, `dbt` (dbt-core and dbt-duckdb), `sqlglot`, `pandas`, `polars`, `pyspark`, `pyarrow`. Empty installs nothing extra (SQL then runs on SQLite). |
| `comment` | `true` | `true` posts the report as one pull-request comment, updated on every push. `false` turns it off. |
| `min-confidence` | `0` | Fail the step if the confidence score (0-100) of a single-file check is below this. |
| `python-version` | `3.12` | Python used to run fixwitness (3.11 or newer). |

## Outputs

| Output | Values |
|---|---|
| `verdict` | `PASS`, `REVIEW`, `FAIL` or `INCONCLUSIVE`; empty when nothing was checked. |
| `confidence` | Confidence score 0-100; set only for a single check (for example, `path` names one SQL file). |

What each verdict means, and the step's exit code:

| Verdict | Step result | Meaning |
|---|---|---|
| `PASS` | success | Same output on every compared input. |
| `REVIEW` | success | The output differs only on generated edge cases of a kind your data does not contain today (no NULL in that column, no repeated key ...). Decide whether they can occur. |
| `FAIL` | failure | The change alters output on your sample or on a kind of input your data has. The report shows the smallest input. |
| `INCONCLUSIVE` | failure | Nothing could be concluded, including "not exercisable with this data" (no input reaches what the change touched) and files that could not be checked. |

When the pull request changes no SQL, dbt, DataFrame or script file, the step succeeds, `verdict` is empty, and the
job summary and a notice annotation say that nothing was checked. No comment is posted in that case.

Self-hosted runners need runner v2.327.1 or later, because `actions/setup-python@v7` and
`actions/upload-artifact@v7` run on Node 24.
