# Holdout 2 results

64 frozen cases (24 SQL, 20 pandas, 20 Polars; 32 equivalent, 32 different), committed in d363af3b before any run. Labels were written by an AI assistant for the tool's author, so they are not independent. Reproduce: `python benchmark/holdout_equiv/run.py cases out.csv` (pandas 3.0.5, polars, duckdb, sqlglot).

## First and only clean run (`results.csv`, tool at 2fcdda11)
| Stack | Different cases caught | False alarms on equivalent |
|---|---|---|
| SQL | 12 / 12 | 0 / 12 |
| pandas | 10 / 10 | 0 / 10 |
| Polars | 8 / 10 | 0 / 10 |
| **All** | **30 / 32** | **0 / 32** |

## Misses (both Polars)
- **HL18** `filter(amount < 100)` vs `<= 100`: the pandas and Polars adapters never passed the numbers written in the code to the input generator, so no row sat on the boundary (SQL already did this).
- **HL20** `group_by("cust").agg(qty.first())` vs `.last()`: the generator repeated only the first column as a key (here `id`), so no group had several rows.

## Fixes, tuned on a separate dev set (`dev_cases.py`, 8 cases, different from the holdout)
Dev before the fix: 0/6 caught. After: 6/6 caught, 0/2 false alarms. Changes: adapters pass code numeric literals to the generator (integer columns only take whole-number literals); every string column is also tried as a repeated key. While tuning, a bug showed up: a fractional literal in an int column crashed both sides identically and read as "equivalent". Fixed with the whole-number rule.

## After the fix (`results_after_fix.csv`)
32 / 32 caught, 0 / 32 false alarms. **This is not a clean holdout number**: the generator was changed after seeing the holdout's misses, even though the fix was tuned on dev cases. Quote 30 / 32 as the held-out rate.

## Limits
Same-author labels; small, mostly one-line changes; SQL runs on DuckDB so engine-specific semantics are out of reach (see benchmark/equiv/RESULTS.md); "equivalent" means no difference on generated inputs, not a proof.
