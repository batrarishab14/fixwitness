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
