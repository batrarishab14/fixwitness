# More documented cases (E01-E13): untuned run, then one dev-set fix

Run: `python benchmark/documented_extra/run.py` (SQL via `sqlequiv`, 200 inputs, seed 1337; about 3 minutes).
Cases and labels are in `cases_sql.py`, committed before the first run (see git history). The first run changed nothing in `src/`; the fix below came after it.  `benchmark/realrepo/holdout.csv` was not read. Same generator and settings as market23.
Each bug case has a control `c` (a correct rewrite of the same fix, expected `equivalent`).

## Untuned result (`results_untuned.csv`, main with PR 59)
| | Count |
|---|---|
| New documented cases that are an old/new code pair | 13 |
| Caught | 7 of 13 |
| Controls wrongly flagged | 0 of 12 |

Caught: E01 OR-alias join fan-out, E02 `>=` vs `>` boundary, E03 NULL sum on empty input, E10 overlapping promotion ranges,
E11 LEFT JOIN turned inner by WHERE, E12 incremental filter drops late rows, E13 `= NULL`.
Missed: E04, E05, E06, E07 (Oracle empty string is NULL), E08 (footfall summed per sales line), E09 (`SUM(DISTINCT)` offered as a fix).

Root causes, from reading `src/fixwitness/sqlequiv.py` (not tested by a fix, because fixing on this set would stop it being a fresh set):
- E04-E07: the text pool is `[None, a, A, b, " a", "a ", ab, x]` and has no empty string, so `''` vs NULL never differs. One cause, four cases from one source.
- E08, E09: most likely the two tables never share a (store, day) key often enough for the fan-out to show; not confirmed.

## Combined with market23, untuned numbers (`benchmark/market23`)
Cases that can be written as an old/new code pair ("catchable class"): market23 has 16 (15 caught, M21 not reproduced), this set has 13.
| | Caught | Of |
|---|---|---|
| market23 | 15 | 16 |
| documented_extra | 7 | 13 |
| **Both** | **22** | **29 (76%)** |

Read this number with its limits:
- 22 of 29 clears 75%, but market23's 15 of 16 came after fixing the generator on those same 23 cases, so it is a dev-set rate. Only the 7 of 13 here (54%) is untouched by tuning.
- 4 of the 6 misses here share one cause and one source; counted by source rather than by case the new set is 10 sources.
- Cases written by us: all 29 SQL pairs are our own rendering of what a source described (the sources rarely give the SQL). Labels follow the source text. Same author as the tool.
- Source types: ISSUE (a bug report in a tracker): E02, E03. WRITEUP (practitioner migration or post-mortem): E01, E04-E07, E11. TUTORIAL (worked example, demo data, not an incident): E08-E10, E12, E13. E03 is a simplified rendering of the dbt-utils macro; the issue does not show its SQL.
- Out-of-scope cases found in the same search (10, `OUT_OF_SCOPE` in `cases_sql.py`) are not counted: config or materialization changes, clock- or engine-dependent behaviour, Python code, parse errors, and one issue with no SQL.
- Controls are small, so "0 false alarms" is 0 of 12 here and 0 of 12 in market23.

## After the empty-string fix (`results.csv`), a dev-set fix: tuned on these cases
The misses E04-E07 (Oracle empty string is NULL) came from one gap: the text pool had no `''`, and the CSV used to load tables
cannot tell `''` from NULL. The fix adds `''` to the text pool, loads it as `''` through a marker, and writes it as `""` in counterexamples
(`src/fixwitness/sqlequiv.py`, `src/fixwitness/equiv/sql_adapter.py`, `tests/test_sqlequiv_empty_string.py`).

| | Untuned | After fix (tuned on this set) |
|---|---|---|
| New set, bug variants caught | 7/13 | 11/13 |
| New set, controls wrongly flagged | 0/12 | 0/12 |
| market23 bug variants / controls (re-run) | 16/16, 0/12 | 16/16, 0/12 |
| Both sets, cases caught of 29 | 22 (76%) | 26 (90%) |

The 90% is not an honest estimate of future catch rate: both sets have now been used to fix the generator. The untuned
7 of 13 (54%) and the 76% above are the numbers to quote as measured before fixing; the 90% is "after fixing what these 29 cases showed".
Still missed: E08 and E09, the fan-out cases (cause not confirmed). Needs a fresh set to measure the fix.

## Second dev-set fix: join-key multiplicity inputs (E08, E09)

Cause (confirmed by reading the counterexamples): the random inputs almost never gave `sales` and `traffic` the same
(store, day) key twice, so a join that sums `footfall` once per sales line looked the same as one that sums it once.
Fix (`join_key_classes`, `_multiplicity_inputs` in `src/fixwitness/sqlequiv.py`): columns with the same name and kind in two
tables, or equated in a query, are treated as a join key, and 9 extra inputs share key values with 1, 2 or 3 rows per key on each side,
with varying and with equal non-key values. This is a dev-set fix: it was written after seeing E08 and E09 missed.

| | Before (PR 59 + empty-string fix) | After |
|---|---|---|
| New set, bug variants caught | 11/13 | 13/13 |
| New set, controls wrongly flagged | 0/12 | 0/12 |
| market23 bug variants / controls (re-run) | 16/16, 0/12 | 16/16, 0/12 (`results.csv` unchanged) |

Quote the untuned 7/13 (54%) as the honest number; 13/13 is after fixing on these cases. A fresh set is still needed.

## Coverage-gap report (`src/fixwitness/coverage.py`)
On an `equivalent` verdict the record gets a `coverage` entry: each WHERE, JOIN ON or CASE WHEN condition that differs between old and new
is re-run on the generated inputs and counted true and false. "never true", "never false" and "evaluated on no rows" are listed as gaps,
and `render` prints them under the verdict. It does not change the verdict. Not measured here: it is a report, not a catch-rate change.

## Re-check on duckdb 1.5.6 (7 Dec 2026)
Re-run of `run.py` on current main, duckdb 1.5.6: bug variants caught **12/13, not 13/13**, controls flagged 0/12 (`run.py` prints 1/12 because it counts the E01c `error` as not-equivalent; E01c was not flagged, it could not run). E01 and E01c now return `error`
(`NotImplementedException: Cannot perform non-inner join on subquery`): DuckDB 1.5.6 cannot execute the E01 query, so it is unrunnable for every tool, not a
detection result. `results.csv` was regenerated on duckdb 1.5.6 (versions recorded per row; the 13/13 file is in git history). The market23 re-run is 16/16 with 1/12 controls flagged (M18c), see `../market23/README.md`.

## Fresh fan-out set (8 Dec)
Before/after for the multiplicity fix on this set: 10/13 before PR 64 (E08, E09, E01 missed), 12/13 now (`results_before_pr64.csv`).
A fresh 12-case fan-out set, `benchmark/fanout_fresh`, scores 12/12 with 0/10 false alarms both before and after the fix, so it does not discriminate. See its README.
