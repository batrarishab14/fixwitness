# Upgrade check on 20 real version bumps (measured 8 Dec 2026)

Question: when a library bump changes what a pipeline computes, does fixwitness's existing version-diff check
(`fixwitness version-diff`, same code under two pinned environments on generated inputs) catch it?

Honest answer up front: **it found little.** Of 20 consecutive public releases of pandas, Polars and DuckDB, a generic
battery of 32 pipeline operations found a silent value change in 3 bumps. Two of those are changes the maintainers
documented. One is unverified. dbt and Postgres were not run (see "Not done").

## What was run, and when

- Command: `python benchmark/upgrade_bumps/run.py` (builds cached virtualenvs with uv, Python 3.11 unless a bump needs 3.8 or 3.10).
- Code under test: `benchmark/upgrade_bumps/cases/*.py`, 32 functions written by us from `make_cases.py`.
  Every function is a generic pipeline operation (group sum, quantile, sort, split, rolling mean, integer division, a DuckDB SQL query, etc.).
  None was chosen because it is a known bug. **Same-author caveat:** we chose the operations and knew the documented changes when we wrote them.
- Bumps: consecutive PyPI releases (`results.csv` has the exact pins). Four are patch-level bumps used as controls (PD6, PL2, DB2, DB8).
- Final run: one run, date 8 Dec 2026, file `results.csv`, 211 rows (one row per function per bump).
- Labels: **tuned.** Four harness fixes were made after the first runs, so this is not an untuned number.
  1. The first run counted a crash on one side as a value change (for example Polars 0.19.19 raised on a one-row input). Crashes are now their own class.
  2. NaN vs None and -0.0 vs 0.0 were counted as changes. They are now a "representation" class, not a value change.
  3. `db_int_division` used `//`, which DuckDB 0.7.1 does not have, so it errored on every input. Changed to `%`.
  4. DuckDB 0.10.3 failed to resolve the name `df` in a replacement scan on one-row frames. The DuckDB functions now register the frame explicitly.
  The first raw run flagged 53 of 211 rows as "different". After the fixes the final classes are below.

## Classes in the final run (211 rows)

| class | rows | meaning |
|---|---|---|
| same | 176 | identical output |
| different | 3 | both sides returned values and the values differ |
| order-only | 7 | same rows, different order (NULL ordering is the case of interest) |
| representation | 16 | NaN vs None, -0.0 vs 0.0; not a value change |
| crash-before | 9 | the old version raised on the smallest input; loud, not silent |
| crash-after | 0 | none |

## One row per bump

| bump | library | before -> after | result | real, user-visible? | notes |
|---|---|---|---|---|---|
| PD1 | pandas | 1.0.3 -> 1.5.3 | **value change** in `pd_groupby_quantile` (NaN vs 0.0 for a group key) | **yes, documented** (pandas #33200, NaN group keys) | 2 representation, 1 order-only tie (`value_counts`) not counted |
| PD2 | pandas | 1.4.4 -> 1.5.3 | none | | 1 representation |
| PD3 | pandas | 1.5.3 -> 2.0.3 | none | | 1 representation. Pandas 2.0 had many documented changes that this battery does not touch. |
| PD4 | pandas | 2.0.3 -> 2.1.4 | none | | |
| PD5 | pandas | 2.1.4 -> 2.2.3 | none | | |
| PD6 | pandas | 2.2.2 -> 2.2.3 (control) | none | | no false alarm |
| PD7 | pandas | 1.3.5 -> 1.5.3 | none | | 2 representation |
| PL1 | polars | 0.19.19 -> 0.20.25 | crash-before on 9 of 11 functions (one-row input) | loud, not silent | the other two are the same |
| PL2 | polars | 0.20.25 -> 0.20.31 (control) | none | | no false alarm |
| PL3 | polars | 0.20.31 -> 1.0.0 | none | | |
| PL4 | polars | 1.0.0 -> 1.9.0 | none | | |
| PL5 | polars | 1.9.0 -> 1.12.0 | none | | |
| DB1 | duckdb | 0.7.1 -> 0.8.0 | **value change** in `db_int_division` (0 -> -0.5 for `-y/2`), and **order-only** change in `ORDER BY` with NULLs (6 functions) | **yes, documented** (DuckDB 0.8.0 release notes: `/` float division; NULLs sort last) | the order-only rows are the same NULL-ordering change seen in six queries |
| DB2 | duckdb | 0.8.0 -> 0.8.1 (control) | none | | no false alarm |
| DB3 | duckdb | 0.8.1 -> 0.9.2 | none | | 8 representation (NULL group key shown as NaN vs None) |
| DB4 | duckdb | 0.9.2 -> 0.10.3 | none | | |
| DB5 | duckdb | 0.10.3 -> 1.0.0 | none | | |
| DB6 | duckdb | 1.0.0 -> 1.1.3 | none | | |
| DB7 | duckdb | 1.1.3 -> 1.2.2 | **value change** in `db_string_split` (`''` on the old side, NULL on the new, for a NULL input) | **UNSURE.** Not checked against DuckDB 1.2 release notes today. | |
| DB8 | duckdb | 1.1.2 -> 1.1.3 (control) | none | | no false alarm |
| dbt | dbt-core / dbt-duckdb | not run | | | needs `--dbt-upgrade` on a project; not done |
| Postgres | postgres | not run | | | no server here; not done |

Summary: 3 of 20 bumps show a silent value change (PD1, DB1, DB7). 2 of the 3 are documented by maintainers (PD1, DB1). One is unverified (DB7). The 4 patch controls gave 0 false alarms in the final run.

## The 60% gate (documented result changes by DuckDB, pandas, Postgres maintainers)

| documented change | source | caught in this run? |
|---|---|---|
| DuckDB 0.8.0: `/` became float division | DuckDB 0.8.0 release notes (from the pain review; not re-read today) | yes (DB1, `db_int_division`) |
| DuckDB 0.8.0: NULLs sort last by default | same | yes, as order-only (DB1, `db_order_nulls` and five more) |
| pandas #33200: groupby quantile with NaN group keys | pandas issue (from the pain review; not re-read today) | yes (PD1, `pd_groupby_quantile`) |
| pandas #52151: `groupby(observed=False).min` | pandas issue; only on dev builds, not in any release pair | no (dev build only; matches `benchmark/version_diff` case M20) |
| Postgres ROLLUP change, v17 vs v18 | PostgreSQL mailing list (pain review) | not run |

Caught 3 of 4 runnable documented changes (75%). **This is not a clean catch rate.** The battery was written knowing these four targets, so the 75% is same-author and tuned. The gate in the plan needs outside-written cases frozen before the run. Postgres: 0 run.

## Gate status against the plan

- Gate 1 (outside-written benchmark, catch at least 80%, at most 1 in 10 controls flagged): **not run.** The cases here are ours. The 75% above is not this gate.
- Gate 2 (at least 20 real bumps across at least 5 public projects, report each real difference): **partly met.** 20 bumps, but on 3 libraries (pandas, Polars, DuckDB), not 5 projects. The functions run are ours, not the projects' own code. 2 real, documented differences were found. dbt and Postgres are unmeasured. The plan says "if no bump produces a real, explainable difference, stop": we did find some, but only 2 in 20.

## What this does and does not show

- The existing check does catch the two documented changes it was pointed at, once a generic battery reaches them.
- In 20 real bumps, a generic battery found a real, documented, user-visible silent change in 2 bumps. That is a low rate, and it comes from famous old changes.
- Most of the raw noise was on the harness side (crashes, NaN vs None, one environment-specific fault). Those would have produced false alarms for any user, so the harness must classify them before it reports anything.
- Patch bumps gave no false alarms in this sample. That is 4 controls, too few to rate.

## Not done (and why)

- dbt upgrades: `--dbt-upgrade` needs a dbt project and two dbt environments. Not run in this pass.
- Postgres majors: no server in this sandbox. `pgserver` or a similar wheel could provide one; not tried.
- Five real projects' own code: the bumps are library releases, and the functions are ours. Real project code would be the next step.
- Checking DB7 against DuckDB 1.2 release notes: needs a source read, not done.

## Reproduce

    uv venv -p 3.11 /tmp/fwenv && uv pip install -p /tmp/fwenv/bin/python -e . "numpy<2" pytest
    FIXWITNESS_ENV_DIR=/tmp/fwenvs /tmp/fwenv/bin/python benchmark/upgrade_bumps/make_cases.py
    FIXWITNESS_ENV_DIR=/tmp/fwenvs /tmp/fwenv/bin/python benchmark/upgrade_bumps/run.py   # ~5 min, needs package index access
