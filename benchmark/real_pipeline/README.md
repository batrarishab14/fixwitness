# Real multi-model commits (dbt-labs/jaffle-shop) through check_edits

`JAFFLE_DIR=<read-only clone> PYTHONPATH=src python benchmark/real_pipeline/run.py` -> `results.csv`, `results.txt`
(needs duckdb, sqlglot, jinja2; about 3 minutes).

The edits are **real**: old = the parent commit, new = the commit, in a public dbt project nobody here wrote. Ten commits that
changed `models/**/*.sql` were used (the others add only YAML or unsupported time-spine macros; `fe8ee95` was dropped before running because its
old side has a Jinja syntax error). A small Jinja shim renders `ref`, `source`, `cents_to_dollars`, `dbt.date_trunc`, `generate_surrogate_key`
and `var(truncate_timespan_to)` (as `current_timestamp`); the time-spine models (dbt_date / date_spine) are left out of both sides.
Base-table schemas come from the project's own seed CSVs read by DuckDB.

**Labels** were written by Claude (Sonnet 5.5) from each commit's SQL diff, before the first run, single labeller, no blind reviewer:
7 commits change some model's output (one only reorders columns), 3 are whitespace-only controls. The commit message was not used
as the label: "Linting fixes" (c830af0) really changes counts and is labelled as a change.

**First run, untuned (results_first_run.txt):** caught 2/7, controls clean 3/3. The five misses were `UNVERIFIED`, never a false SAME,
and came from two tool bugs that only real dbt SQL showed: the inlined SQL was written with the generic dialect (`CURRENT_TIMESTAMP()`
does not exist in DuckDB), and a CTE named like the model it reads (`with orders as (select * from orders)`, normal dbt style) was
treated as reading itself. A third miss was harness-side (one commit has no seed CSVs; the parent's schema is now used).

**After fixing those (tuned on these cases; results.txt):** caught 7/7, controls clean 3/3.

**What this shows:** the check works end to end on real dbt project history, and the real SQL found bugs the hand-written sets did not.
**What it does not show:** accuracy in the wild. Ten commits of one project, labelled by the author of the tool, and the
number after the fixes is tuned. A second project and a blind reviewer are the next step.
