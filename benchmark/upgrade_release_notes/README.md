# Upgrade check: documented release-note changes

`python benchmark/upgrade_release_notes/run.py` runs `fixwitness upgrade` on 14 cases and writes `results.csv`.
Needs network (builds virtualenvs; Python 3.11 via `uv`).

**Who wrote the cases:** the fixwitness author (Claude, for the owner). Each of the 8 "change" cases is one behaviour change named in
the upstream release notes of pandas 2.0, Polars 0.20/1.0 or DuckDB 0.8/0.10; the 6 controls change nothing. No outside party wrote or checked
them. Expectations were written before each run.

| run | file | caught | controls flagged | status |
|---|---|---|---|---|
| 1 | `results_run1_untuned.csv` | 6 of 8 | 0 of 6 | **untuned**. Misses: l01 (our label error: the `value_counts` rename was in Polars 0.20.0, not 1.0) and d02 (tool flaw: `ORDER BY` output was compared unordered) |
| 2 | `results_run2_after_tool_fix_label_errors.csv` | 8 of 8 | 2 of 6 | tuned. The two flags (d04, d05) were our wrong controls: both ordered by a column with NULLs and DuckDB's default NULL order changed, so the tool was right |
| 3 | `results.csv` until 13 Dec | 8 of 8 | 0 of 6 | tuned (controls rewritten without `ORDER BY`); not out-of-sample |
| 4 | `results.csv` (13 Dec 2026, main dbc182b, Python 3.12, duckdb 1.5.6, sqlglot 30.8.0) | 6 of 8 | 0 of 6 | tuned. p03 (`DataFrame.append` removed) and l02 (`cumsum` removed) are now `unverified`: a crash on one side only is reported as a loud change since PR 134. l01 was a harness bug (`pl.String` does not exist in Polars 0.19), fixed; the runner now pins Python 3.11 for Polars too |

The honest number is run 1: 6 of 8, 0 of 6. Not covered: PostgreSQL across two server versions (only one is installed where this was run), Polars/pandas
changes that need data the generator does not make, and any change not in a release note.
