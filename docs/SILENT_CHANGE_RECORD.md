# Silent-change record: library bumps that changed a computed result (run 9 Dec 2026)

Question: across recent releases of pandas, DuckDB and Polars, does a version bump change what generated pipeline code computes without any error?

Scope in this run: **pandas, DuckDB, Polars only.** sqlglot and PySpark are not covered (see "Not run").

## Method (fixed before the run)

- Bump selection rule: `benchmark/silent_change/SELECTION_RULE.md` (rule R1: newest 5 minor series per library, 4 adjacent pairs, latest patch of each). Chosen by the rule, not by us.
- Code under test: the 32-function battery in `benchmark/upgrade_bumps/cases/` (written by us before any run; same-author caveat). The battery was chosen by us, not by the bump rule.
- Run: `python benchmark/silent_change/run.py`, one run, **untuned**, date 9 Dec 2026, Python 3.12, sandbox venvs (pinned). Raw rows: `benchmark/silent_change/results.csv` (128 rows).
- Classes (from `benchmark/upgrade_bumps/run.py`): `same`, `representation` (equal after treating NaN/None and -0.0/0.0 as equal), `order-only`, `crash-before/after`, `different` (value change).
- "Silent" here means: both sides returned values, and the difference is not documented in the release notes we checked.

## Counts

| bump | rows | same | representation | value change | crash |
|---|---|---|---|---|---|
| pandas 2.1.4 -> 2.2.3 | 12 | 12 | 0 | 0 | 0 |
| pandas 2.2.3 -> 2.3.3 | 12 | 12 | 0 | 0 | 0 |
| pandas 2.3.3 -> 3.0.6 | 12 | 8 | 4 | 0 | 0 |
| pandas 3.0.6 -> 3.1.2 | 12 | 12 | 0 | 0 | 0 |
| DuckDB 1.2.2 -> 1.3.2 | 9 | 9 | 0 | 0 | 0 |
| DuckDB 1.3.2 -> 1.4.5 | 9 | 7 | 2 | 0 | 0 |
| DuckDB 1.4.5 -> 1.5.6 | 9 | 9 | 0 | 0 | 0 |
| DuckDB 1.5.6 -> 2.0.1 | 9 | 7 | 2 | 0 | 0 |
| Polars 1.43.2 -> 1.44.2 | 11 | 11 | 0 | 0 | 0 |
| Polars 1.44.2 -> 2.0.0 | 11 | 11 | 0 | 0 | 0 |
| Polars 2.0.0 -> 2.1.0 | 11 | 11 | 0 | 0 | 0 |
| Polars 2.1.0 -> 2.2.0 | 11 | 11 | 0 | 0 | 0 |
| **total** (8 representation rows = 4 + 2 + 2) | **128** | **119** | **8** | **0** | **0** |


**Silent value changes found: 0.** Every row that differs is a representation difference, not a different number.

## Representation differences (each checked against release notes today)

| id | bump | function | what differs | replay | verdict |
|---|---|---|---|---|---|
| R1 | pandas 2.3.3 -> 3.0.6 | pd_groupby_cummin, pd_sort_nulls, pd_str_split, pd_value_counts | missing key in a string column is `None` in 2.3.3 and `NaN` in 3.0.6 | `study/silent_change_replays/replay_pandas_str_missing_nan.py` (reproduced today: `key= None` vs `key= nan`) | **DOCUMENTED.** pandas 3.0.0 what's new: "The missing value sentinel is always `NaN` (`np.nan`)" for the new default str dtype. Source: https://pandas.pydata.org/docs/whatsnew/v3.0.0.html . Not silent. |
| R2 | DuckDB 1.3.2 -> 1.4.5 | db_order_nulls, db_round | the sign of zero: input `-0.0` read from a pandas frame becomes `0.0` in 1.4.5, so `round(-0.0)` prints `-0.0` in both, but the displayed input changes | `study/silent_change_replays/replay_duckdb_round_signed_zero.py` (reproduced today on 1.3.2 and 1.4.5, printed input differs) | **UNSURE.** Not in the 1.4.0 or 1.5.0 release announcements we read (https://duckdb.org/2025/09/16/announcing-duckdb-140 and https://duckdb.org/2026/03/09/announcing-duckdb-150). Numerically equal (both 0). No GitHub issue search done across duckdb/duckdb. Counts as undocumented sign-of-zero change, not a value change. |
| R3 | DuckDB 1.5.6 -> 2.0.1 | db_order_nulls, db_round | the same sign-of-zero input behaviour, flipped back (1.5.6 reads `-0.0` as `0.0`, 2.0.1 keeps `-0.0`) | same replay, versions 1.5.6 and 2.0.1 | **UNSURE**, same as R2. Release notes for 2.0.1 not read yet. |

## Not run (stated, not hidden)

- **sqlglot**: no battery of SQL-translation cases exists in this repo for version bumps. Not run today.
- **PySpark**: needs a Java run-time and a Spark battery. Not run today.
- **Release notes for pandas 3.0.1 to 3.1.2, DuckDB 2.0.x and all Polars bumps**: not read line by line. Polars shows 0 differences in 4 bumps, so the record does not depend on those notes, but a silent change documented or not is not ruled out for those bumps.
- **Battery coverage**: 32 functions chosen by us. A bump with 0 rows is "no difference in this battery", not "no silent change". The previous run (`benchmark/upgrade_bumps/RESULTS.md`, 8 Dec) found the same pattern: the battery finds little.
- DuckDB 1.2.2 -> 1.3.2 and 1.4.5 -> 1.5.6 and all Polars bumps: 0 rows of any kind outside `same`.

## Duplicate check

- Done for every non-`same` row above, against release notes (links given) and one web search per item. A GitHub issue search was not possible from this session (only fixwitness is reachable); the two UNSURE rows need a manual issue search before any report.
- No upstream bug report is proposed from this run. Filing is on hold (owner rule).

## Replay files

- `study/silent_change_replays/replay_pandas_str_missing_nan.py`
- `study/silent_change_replays/replay_duckdb_round_signed_zero.py`
Run commands are in each file's docstring. Both were run today under both pins listed in the table.

## Widened DuckDB run (9 Dec, second part)

Scope: 301 DuckDB SQL expressions written by us (strings, dates, numbers, windows, NULLs and casts), grouped in 7 functions. 258 scalar expressions are evaluated per input row; 43 full-SELECT statements (joins, groups, sets) are **not covered** by this shape, because they change the row count. Harness: `benchmark/silent_change/wide/run_duckdb_wide.py`, one run, untuned.

Bumps: the 4 current pairs above, plus 3 older pairs (DuckDB 0.9.2 to 0.10.3, 0.10.3 to 1.0.0, 1.0.0 to 1.1.3). Results: `benchmark/silent_change/wide/results_duckdb_wide.csv` (49 rows: 7 bumps x 7 functions).

| bump | rows | same | differs | error (environment or harness) |
|---|---|---|---|---|
| 0.9.2 -> 0.10.3 | 7 | 1 | 0 | 6 (old side cannot be built or loaded by the harness; not a finding) |
| 0.10.3 -> 1.0.0 | 7 | 7 | 0 | 0 |
| 1.0.0 -> 1.1.3 | 7 | 5 | 2 | 0 |
| 1.2.2 -> 1.3.2 | 7 | 6 | 1 | 0 |
| 1.3.2 -> 1.4.5 | 7 | 6 | 1 | 0 |
| 1.4.5 -> 1.5.6 | 7 | 7 | 0 | 0 |
| 1.5.6 -> 2.0.1 | 7 | 6 | 1 | 0 |

Each differing expression, checked:

| bump | expression | before -> after | kind | verdict |
|---|---|---|---|---|
| 1.0.0 -> 1.1.3 | `y / 0`, `x / 0` | NULL -> inf | **value change, both sides return values** | **DOCUMENTED.** DuckDB 1.1.0 announcement, "IEEE-754 semantics for division by zero": "Previously, DuckDB would return `NULL` when dividing by zero ... Starting with this release, DuckDB will return `inf` instead." Source: https://duckdb.org/2024/09/09/announcing-duckdb-110 . Not silent. |
| 1.0.0 -> 1.1.3 | `d BETWEEN DATE ... AND DATE ...` | error -> False | error becomes a value (loud before) | loud, not silent. Not checked in the release notes. |
| 0.9.2 -> 0.10.3 | `to_days(y)` | error type changes | both raise | loud, not silent |
| 1.2.2 -> 1.3.2 | `to_days(y)` | BinderException -> ConversionException | both raise, different error | loud, not silent |
| 1.3.2 -> 1.4.5 | `fill(x) OVER (...)` | CatalogException -> 1.5 | function added (loud before) | loud, not silent |
| 1.5.6 -> 2.0.1 | `mod(y, 0)` | NULL -> InvalidInputException | value becomes an error | loud, not silent. Not checked against the 2.0.0 announcement text (it does not mention it; read today). |

Counts for this part: **silent value changes not documented: 0.** One value change found (division by zero), documented in the 1.1.0 announcement. Four loud changes (error to value, or error to a different error). Sign-of-zero (from the first part) did not reproduce in this shape.

Note on the earlier version of this run: the first pass of this battery showed many "different" cells. They were artifacts (NULL spelled three ways; window results returned out of input order). Both were fixed before the run whose numbers are above. The fixes are in `make_duckdb_wide.py`.

## Not done yet

- Widened pandas and Polars batteries, and older 2-to-3-year pairs for them.
- sqlglot and PySpark batteries (pinned, sandbox).
- The 43 full-SELECT expressions need a separate shape (they change row count).
- The DuckDB sign-of-zero item: the 1.4.5 and 2.0.0 announcement text does not mention it. The full changelog was not read, so it stays UNSURE.

## Widened pandas, Polars, sqlglot (9 Dec, third part)

Batteries written by us, untuned, one run each: pandas 73 expressions (3 functions), Polars 70 (3 functions), sqlglot 45 fixed SQL translations (3 functions). Scripts: `benchmark/silent_change/wide/`.

| library | bumps | rows | same | differs | errors or crashes |
|---|---|---|---|---|---|
| pandas | 2.0.3->2.1.4 (old), 2.1.4->2.2.3, 2.2.3->2.3.3, 2.3.3->3.0.6, 3.0.6->3.1.2 | 15 | 8 | 7 | see below |
| Polars | 0.20.31->1.0.0 (old), 1.0.0->1.9.0 (old), 1.43.2->1.44.2, 1.44.2->2.0.0, 2.0.0->2.1.0, 2.1.0->2.2.0 | 18 | 13 | 5 | see below |
| sqlglot | 30.35->30.36, 30.36->30.37, 30.37->30.38, 30.38->30.39, 25.10->25.11 (old), 25.20->25.21 (old) | 18 | 18 | 0 | 0 |
| PySpark | 3.5.10->4.0.5, 4.0.5->4.1.4, 4.1.4->4.2.1, 4.2.1->4.3.0 | 1 | 0 | 0 | 1 (see below) |

Each differing cell, checked (the sandbox has no access to the GitHub issue search, so duplicate checks are against release-note text only):

| bump | expression | before -> after | kind | verdict |
|---|---|---|---|---|
| pandas 2.0.3->2.1.4 | `df['x'].corr(df['y'])` | AttributeError -> TypeError | error type | loud, not silent |
| pandas 2.1.4->2.2.3 | `df['y'].apply(lambda v: v * 0.1)` | TypeError -> NULL | error becomes a value | loud, not silent |
| pandas 2.3.3->3.0.6 (3 functions) | harness could not represent the 2.3.3 side ("Unrepresentable"); output of 3.0.6 printed | - | harness limitation | not a finding |
| pandas 3.0.6->3.1.2 | `groupby('k')['x'].sum()`, `mean()`, `transform('sum')` | 0.0 -> -0.0 (sign of zero) | representation, numerically equal | **UNSURE.** pandas 3.1.0 whatsnew (first 100k chars read) mentions only "last few floating-point digits" for float groupby sum/mean (GH 65103), not signs of zero. https://pandas.pydata.org/docs/whatsnew/v3.1.0.html |
| pandas 3.0.6->3.1.2 | `df['y'].apply(lambda v: v * 0.1)` | NULL -> TypeError | value becomes an error | loud, not silent |
| Polars 0.20.31->1.0.0 | `pl.col('y').cast(pl.Int8)` | ComputeError -> InvalidOperationError | error type | loud, not silent |
| Polars 1.0.0->1.9.0 | `pl.col('x').sign()` | 1 -> 1.0 | dtype spelling (int-looking float vs int) | representation, not a value change |
| Polars 1.44.2->2.0.0 | `pl.col('k').str.zfill(5)` on a string with `Ω` | `000Ω` -> `0000Ω` | **value change, both sides return values** | **UNSURE, silent candidate.** The new output is the one with 5 characters, which is what `zfill(5)` asks for; the old one padded to 4 characters (it counted `Ω` as wider). Polars 2.0 upgrade guide (first 100k chars read, https://docs.pola.rs/releases/upgrade/2/) has no zfill mention. Not yet searched in the Polars changelog or issues. |
| Polars 1.44.2->2.0.0 | `pl.col('s').str.to_datetime(strict=False)` | ComputeError -> NULL | error becomes a value | loud, not silent |

Counts for this part: **silent value changes not documented: 0 confirmed; 1 UNSURE candidate (Polars zfill with a non-ASCII character).** Two sign-of-zero candidates (pandas 3.1 groupby sum; DuckDB from part 1) are representation-only and UNSURE.

sqlglot: 0 differences in 6 bumps. Caveats: the 45 translations are fixed text per row, so this checks the SQL text generated, not data. One known construct is dropped (Oracle `(+)` outer join prints a warning and is translated without the join condition); the same in both versions.

PySpark: **not completed.** The first run row (3.5.10 to 4.0.5, one function) shows the old side failing inside the harness worker with `RuntimeError`, and the new side raising per-expression Spark errors (for example `DIVIDE_BY_ZERO` under ANSI mode, which Spark 4 enables by default). The same battery runs directly under both 3.5.10 and 4.0.5 in this sandbox, so the failure is in the harness worker running Spark (likely the JVM's output on stdout), not in the battery. The run was stopped after 1 row. This is blocking: PySpark is not in the counts.

## Still open
- DuckDB changelog full text (only the 1.4.5, 1.5.0, 2.0.0 announcements were read). The sign-of-zero item stays UNSURE.
- Polars zfill: search the Polars changelog and issues before calling it silent.
- PySpark worker failure (fix the worker or run the battery outside the harness, then compare pairs by hand).
- Older pandas/Polars pairs and the 43 full-SELECT DuckDB expressions have their own shape; not done.
