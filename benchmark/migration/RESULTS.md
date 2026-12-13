# Migration benchmark: pandas -> Polars (results, 28 Nov 2026)

Run by CI (`migration-bench` workflow) on commit 7f71d51, merged as 64ff597. Raw rows: `results.csv`; the full log is on the
`migration-results` branch. Earlier run on the previous code: `results_run1_two_settings.csv`.

> **Re-run 13 Dec 2026 on main dbc182b** (Python 3.12; pandas 3.1.2, polars 2.2.0; `python benchmark/migration/run_migration_bench.py`; raw rows `results_rerun_13dec.csv`;
> same author-written cases, untuned since the 28 Nov profile work). Wrong migrations caught as FAIL: sample test 8 of 9, fixwitness default 8 of 9, `--profile migration` 8 of 9.
> The ninth, `T1 keeps_null_group`, comes out REVIEW in every setting (the 20-row sample has no NULL customer), so it is flagged but not failed.
> Correct migrations wrongly flagged as FAIL: 0 of 8 in every setting (the `tuned` settings also give REVIEW on T3 and T7). The 9 of 9 and the 4 of 8 / 2 of 8 rows below are the 28 Nov record and no longer reproduce.

## What was measured
8 small pandas tasks (CSV in, CSV out), each migrated to Polars one correct way and one or two wrong ways, 17 migrations in all.
Each wrong migration models a documented pandas/Polars difference: NULL group kept, `pl.len()` for `count()`, Polars' default quantile
(nearest, not linear), NULLs sorted first, population standard deviation, `//` for `/`, a lost `fillna`, `keep='last'`, a lost `strip`.
**Ground truth is measured, not asserted:** a migration is "really different" only if its output differs from the original on a
3000-row dataset with NULL keys and amounts, ties and padded or mixed-case text; the correct migrations must be identical there.
The Polars side pins column types and the values pandas reads as missing, as a careful migration does.
fixwitness gets only a 20-row sample (1 NULL amount, no NULL customer). Neither it nor the sample test sees an expected output.

## Results (9 really-different migrations, 8 correct ones)
| Way of accepting a migration | Wrong ones caught | Correct ones wrongly flagged |
|---|---|---|
| Sample test (the output on the 20 rows equals the original's) | 8 of 9 | 0 of 8 |
| fixwitness, previous code (default) | 9 of 9 | 8 of 8 |
| fixwitness, this code, default settings | 9 of 9 | 4 of 8 |
| ... text-format edge cases reported, not failed (`--review ...`) | 9 of 9 | 2 of 8 |
| ... plus padded numbers and decimal pairs | 9 of 9 | 2 of 8 |
| **`--profile migration`** | **9 of 9** | **0 of 8** |

Why correct migrations were flagged: a pinned Polars schema crashes on a padded number (` 42 `) or a decimal in an integer column where
pandas accepts it; pandas prints `1.0` and `1e+30` where Polars prints `1` and `1e30`. Those differences are real but not what a data team
migrating cares about. The profile compares numbers by value (exact decimal equality: a lost digit still differs, `007` stays text) and
reports crashes on malformed text as findings, not failures. A changed value in any category still fails.

An unpinned `pl.read_csv` is itself a migration hazard fixwitness found in the first run: a header-only file crashes it, and `+7`, `2_500`
and `NA` parse differently from pandas.

## Limits (read these before quoting any number)
- The migrations were **written by the author** and modelled on documented differences; none came from a real migration or an AI assistant.
- **8 tasks, one library pair (pandas -> Polars)**, 17 migrations, one 20-row sample. It shows the approach can separate good from bad
  rewrites; it does not show that it generalises to other libraries, dialects or real projects.
- The profile's settings were chosen after seeing the first runs on this same benchmark, so its 0 of 8 is partly fitted to it.
- The sample test caught 8 of 9, so on these tasks fixwitness's gain over simply running the sample is one migration (`T1 keeps_null_group`,
  which needs a NULL customer the sample does not contain).
- Not measured here: the effect on the real-package study (catch rate and false alarms on Fivetran's dbt packages). That needs a re-run.
