# Contributing to fixwitness

Thank you for helping. The most valuable contribution is a **real change fixwitness judged wrongly**: a wrong change it
passed, or a correct change it failed. Open an issue with the "missed a bug, or flagged a correct change" form; each one
becomes a test.

## Set up

```bash
git clone https://github.com/batrarishab14/fixwitness && cd fixwitness
pip install -e . pytest "duckdb==1.5.6" "sqlglot==30.8.0" pandas polars pyarrow dbt-core dbt-duckdb
python -m pytest tests
```

Python 3.11 or newer. The core has no dependencies; keep it that way. Tests that need an optional library skip with a
reason when it is missing.

## How the code is organised

| Module | What it does |
|---|---|
| `changes.py` | `fixwitness check` with no file: classifies every changed file and runs one check per item |
| `plan.py` | Turns settings into a plan: the two sides, how to run them, the sample data |
| `cases.py`, `sql.py`, `formats.py` | The generated inputs: CSV, tables, JSON and Parquet |
| `runner.py`, `sqlrun.py`, `pyrun.py`, `pyserve.py` | Running each side on each input |
| `compare.py` | Comparing two outputs |
| `core.py` | The check: cases, runs, comparison, verdict, proof |
| `shrink.py`, `explain.py` | The smallest input for a finding, and the sentence that explains it |
| `report.py`, `htmlreport.py` | Reports and reproductions |
| `dbtmode.py` | dbt projects compiled by dbt |
| `ui.py`, `setup.py`, `mcp_server.py`, `cli.py` | The local web app, `fixwitness setup`, the MCP server, the command line |

## Changes that affect verdicts

A change to which inputs are generated or how outputs are compared changes evidence that other people rely on. Describe
the new inputs as a general rule, add a test that shows a wrong change it catches, and add a test that a correct change
still passes.

## Style

Plain, short sentences in messages and docs.
