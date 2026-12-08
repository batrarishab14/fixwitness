# Fresh set 2 (G01-G10): untuned run

Run: `python benchmark/fresh_set2/run.py` (200 inputs, seed 1337). Output: `results_untuned.csv`.
Cases and labels were committed before the first run (see git history). `benchmark/realrepo/holdout.csv` was not read.
Sources were found by web search on 7 Dec 2026 and none appears in market23, documented_extra or fresh_set. G08 was dropped (no usable source), so 9 bug cases, not 10.

## Result (one run, untuned)
| | Count |
|---|---|
| Bug cases | 9 |
| Caught | 9 of 9 |
| Controls flagged (false alarms) | 0 of 9 |

## Read before quoting
- **This set does not measure the new string-literal fix.** The same cases score 9/9, 0/9 on `origin/main` before the fix. The set was too easy for that purpose.
- **G01 was caught for the wrong reason on both versions.** The old rendering returns `''` when the parameter is absent and the new returns NULL, so they differ on any row without the parameter. The `msg=`-style false match from the issue is not what triggered it. The F04 case (dbt-utils #980) is the one that depends on the literal-harvesting fix (missed before, caught after; that is a dev-set fix, so it is not an untuned number).
- Most cases are classic patterns (NULL in NOT IN, NULL join keys, nulls first/last, boundary dates), which the generator was built for. Do not generalise 9/9 to harder bugs; documented_extra untuned (7/13, 54%) remains the honest headline.
- n = 9, same author wrote the SQL renderings and the tool, SQL is our rendering of what each source describes. G06 is a documented opt-in behaviour change, not a bug.

## Current-code run (8 Dec 2026, duckdb 1.5.6, sqlglot 30.8.0)
`results_current.csv` (versions recorded per row) is the same 18 cases on current main: 9/9 caught, 0/9 controls flagged, identical to `results_untuned.csv`. CI (`scripts/check_benchmark_numbers.py`) compares against it.
