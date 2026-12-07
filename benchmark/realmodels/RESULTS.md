# fixwitness on real public dbt models (jaffle-shop and jaffle_shop_duckdb)

Run on 7 Dec 2026 with `python3 benchmark/realmodels/run.py` (see its docstring for the edit list). Public projects,
read-only clones, nothing sent anywhere. Edits are written by the fixwitness author and labelled by hand, so this is a
self-authored benchmark, not independent evidence.

| | |
|---|---|
| Projects / real models | 2 projects (dbt-labs/jaffle-shop, dbt-labs/jaffle_shop_duckdb), 17 models (12 staging and mart models with Jinja macros and dbt_utils, 5 classic ones), 6 and 3 source tables |
| Edits run | 91 (59 refactors, 13 bugs, 19 data-dependent) |
| Refactors flagged (false alarms) | **0 of 59** (keyword case, ON operands swapped, 2 independent CTEs reordered, CTE renamed, final select wrapped in a subquery) |
| Bugs caught | **13 of 13** (left join to inner join 4/4, sum to max 5/5, count distinct dropped 1/1, asc to desc 1/1, `>` to `>=` 1/1, CASE value 1/1) |
| Data-dependent edits flagged | 18 of 19 (`select distinct`: 17/17; `count(x)` to `count(distinct x)` on an id: 1/2). Whether these are bugs depends on the input having identical whole rows, so they are not in the headline |
| Runtime per check | median 16 s, mean 20 s, max 54 s (4 cores, 3 checks in parallel, 40 generated inputs each, dbt compile included) |
| Not decided (timeout, error, inconclusive) | 0 |

## Tuned or untuned

* **Untuned** (first run, with only the three blockers below fixed): 13 of 14 bugs caught, 0 of 58 false alarms. The one
  "miss" was a label error of mine: in `jaffle_shop_duckdb` `customers.sql` the first `left join` feeds a grouped CTE whose
  extra NULL group is never joined, so `inner join` gives the same output. It is now labelled a refactor (`RELABEL` in the
  script, with the reason) and fixwitness's PASS on it is right.
* **Tuned**: the final run (above) uses code changed after seeing the first run (the dangling-key case, below). The 13/13
  and 0/59 are therefore development-set numbers. Quote the untuned run for outside use.
* The edits were chosen before the run, but the same author wrote the tool and the edits, and only two projects with few
  joins in staging models were used (staging models have no join to turn into an inner join, so 13 bugs is a small number).

After the last code change (the `id` column no longer counts as a key), orders and customers of both projects were re-run: 11/11 bugs, 0/21 false alarms. The table above is the run before that change.

## Where it broke, and what was fixed

Before the fixes none of the jaffle-shop models could be checked at all.

1. **Project pins a dbt version that is not installed.** jaffle-shop says `require-dbt-version: >=2.0.0`; `dbt deps` aborted.
   fixwitness only renders and compiles, so every dbt call now passes `--no-version-check`.
2. **Samples in nested folders.** The source samples sit in `seeds/jaffle-data/`; fixwitness only looked at `seeds/*.csv`
   and stopped with "no sample for the dbt sources". Folders below a data folder are now searched too.
3. **Large source tables.** The samples had 62,000 orders and 90,000 order items. Every generated input ran on all of
   them: a check of one model took more than 4 minutes and ended INCONCLUSIVE (the original timed out on its own sample).
   New `fksample.py` finds the keys by value (a column whose values are almost all values of a unique column elsewhere),
   starts from the most connected table and keeps only the rows that still join (children capped at 6 per kept parent).
   The same check now takes 25 s and gives a verdict. Tables with at most 400 rows are left alone.
4. **Timestamps typed as text.** `date_trunc('day', ordered_at)` failed because ISO timestamps in a CSV were typed as text;
   they are now typed as timestamps when every value looks like `2024-09-01T15:01:00`.
5. **Dangling foreign keys were never generated** (found with the edit above, then checked by hand): a new `orphan-key` case
   points one row's key at no row of the other table (an INNER JOIN drops it, a LEFT JOIN keeps it). It is generated from
   the keys found by value. No real bug in this run needed it, so its effect on catch rate here is zero; it has a unit test.

## Where it still breaks or is weak

* Snowflake, BigQuery and other warehouse-only SQL and macros that need a warehouse are not run; this run is DuckDB only.
* Foreign keys are found by value overlap, not from the project's `relationships` tests; a key with many NULLs or a
  composite key is not found.
* Only models whose compiled SQL fits DuckDB were tried (jaffle-shop is plain). dbt-project-evaluator and mrr-playbook
  were not run here: both need packages from the dbt hub, which this machine cannot reach.
* 13 bug edits is a small sample, and the edits are simple. It says the multi-table, multi-CTE path works on these
  projects, not how well it finds real bugs in large projects.
