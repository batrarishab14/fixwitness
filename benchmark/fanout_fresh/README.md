# Join fan-out set (F01-F12): fresh cases for the fan-out fix, one untuned run

Run: `python benchmark/fanout_fresh/run.py` (200 inputs, seed 1337). Output: `results_untuned.csv`.
Cases and labels (`cases_sql.py`) were written by Claude (Sonnet 5.5) on 8 Dec 2026 and committed before the first run. `benchmark/realrepo/holdout.csv` was not read.
Same author as the tool. Sources are 7 public write-ups about join fan-out found by web search (Google/Looker "The problem of SQL fanouts",
Holistics fan-out resolution, Looker symmetric aggregates, a miniml fan-out note, a dataskew article, SystemCraft Press, Bruin SQL lesson).
The SQL is our rendering of what each source describes; most sources give no complete query. Table and column names are ours.
None of the cases is in market23, documented_extra, fresh_set or fresh_set2.

## Results (DuckDB 1.5.6, sqlglot 30.8.0, Python 3.13, one run each)
| Generator | documented_extra bugs caught | documented_extra controls flagged | This set bugs caught | This set controls flagged |
|---|---|---|---|---|
| Before PR 64 (`1fd9387d^`) | 10/13 (E08, E09 and E01 missed) | 1/12 (E01c, DuckDB error) | 12/12 | 0/10 |
| Current main (with the multiplicity inputs) | 12/13 (E01 missed: DuckDB cannot run an OR join on a subquery) | 1/12 (same E01c) | 12/12 | 0/10 |

Raw rows: `results_untuned.csv` (now), `results_before_pr64.csv` here and in `benchmark/documented_extra/`.

## Read before quoting
- **This set does not show that the multiplicity fix helps.** The old generator also catches all 12. The fix (PR 64) only changed E08 and E09 on documented_extra, and that part is a dev-set result (fix written after seeing those misses).
- Why this set was easy: its keys are single integer columns that already collide in the random pools. E08/E09 were hard because they join on two columns (store, day).
  So the honest claim is "no regression and no new false alarms on 12 fresh single-key fan-out cases", not "multi-column fan-out is solved".
- n = 12 bugs, 10 controls, one author. Seven of the ten controls are the same pre-aggregation or DISTINCT-subquery rewrite pattern. F07c is a trivial control.
- Not covered: fan-out through multi-column keys beyond E08/E09, fan-out via non-equi joins (E10 only), and queries whose keys are strings or dates built by expressions.
