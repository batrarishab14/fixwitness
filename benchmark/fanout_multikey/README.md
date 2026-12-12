# Multi-column-key fan-out set (M01-M12): does the multiplicity fix help? One untuned run per generator

Run: `python benchmark/fanout_multikey/run.py` (200 inputs, seed 1337). Cases and labels (`cases_sql.py`) were written by Claude (Sonnet 5.5) on 8 Dec 2026 and committed before the first run (see git history). `benchmark/realrepo/holdout.csv` was not read.

**Source caveat.** The public write-ups (Holistics, miniml, prachub, cursa, getgalaxy bruin, SystemCraft Press) describe the fan-out *pattern*, but their queries join on one column; I checked the pages and none has a two-column join example.
The two-column keys, tables and columns are our rendering that mirrors the grain they name (e.g. (order_id, line_number)). This is "documented patterns on composite keys", not documented composite-key incidents. Same author as the tool.

## Result (DuckDB 1.5.6, sqlglot 30.8.0, Python 3.13, one run each, untuned, nothing changed in `src/` after seeing it)
| Generator | Bugs caught (of 12) | Controls flagged (of 10) | Missed |
|---|---|---|---|
| Before PR 64 (`1fd9387d^`) | 8 | 0 | M02, M03, M06, M09 |
| Current main | 11 | 0 | M06 |

So on composite-key fan-out the multiplicity inputs turn 3 of 4 misses into catches (M02, M03, M09), with no new false alarms. Raw rows: `results_untuned.csv` (now), `results_before_pr64.csv`.

## Update 12 Dec 2026: M06 fixed, tuned after seeing it
Literal-aware fan-out inputs (2-3 rows per shared key carrying the filter literal) were added to the generator. Re-run once with the same runner: caught **12/12**, false alarms 0/10, only M06 changed. This is a **dev-set fix** (M06 was seen), so 12/12 is tuned; the honest untuned number stays 11/12. `results_untuned.csv` now holds the post-fix rows; the pre-fix rows are in `results_before_pr_k.csv`.

## Read before quoting
- (Before the 12 Dec fix) M06 was missed: `EXISTS` vs a plain join filtered on `category = 'Books'`. The inputs probably never give one (order_id, warehouse) several Books items; cause not confirmed, and not fixed here (it would make this a dev set).
- n = 12 bugs, 10 controls, one author; the 3 gained cases are 3 of 12, so the 95% interval is wide. Sources were not chosen to fit the fix, but the cases were written knowing E08/E09 (the same pattern).
- Does not cover non-equi or expression keys, or fan-out hidden behind views or macros.
