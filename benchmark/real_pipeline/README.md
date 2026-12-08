# Real multi-model commits (dbt-labs/jaffle-shop) through check_edits

`PYTHONPATH=src python benchmark/real_pipeline/run.py [jaffle_shop_new|jaffle_shop_classic]` (read-only clones in /tmp/real, or `REPO_DIR=`) -> `results_<project>.csv/.txt`
(needs duckdb, sqlglot, jinja2; about 3 minutes).

The edits are **real**: old = the parent commit, new = the commit, in a public dbt project nobody here wrote. Ten commits that
changed `models/**/*.sql` were used (the others add only YAML or unsupported time-spine macros; `fe8ee95` was dropped before running because its
old side has a Jinja syntax error). A small Jinja shim renders `ref`, `source`, `cents_to_dollars`, `dbt.date_trunc`, `generate_surrogate_key`
and `var(truncate_timespan_to)` (as `current_timestamp`); the time-spine models (dbt_date / date_spine) are left out of both sides.
Base-table schemas come from the project's own seed CSVs read by DuckDB.

**Labels** were written by Claude (Sonnet 5.5) from each commit's SQL diff, before the first run, single labeller, no blind reviewer:
7 commits change some model's output (one only reorders columns), 3 are whitespace-only controls. The commit message was not used
as the label: "Linting fixes" (c830af0) really changes counts and is labelled as a change.

**First run, untuned (results_first_run_jaffle_shop_new.txt):** caught 2/7, controls clean 3/3. The five misses were `UNVERIFIED`, never a false SAME,
and came from two tool bugs that only real dbt SQL showed: the inlined SQL was written with the generic dialect (`CURRENT_TIMESTAMP()`
does not exist in DuckDB), and a CTE named like the model it reads (`with orders as (select * from orders)`, normal dbt style) was
treated as reading itself. A third miss was harness-side (one commit has no seed CSVs; the parent's schema is now used).

**After fixing those (tuned on these cases; results_jaffle_shop_new.txt):** caught 7/7, controls clean 3/3.

**What this shows:** the check works end to end on real dbt project history, and the real SQL found bugs the hand-written sets did not.
**What it does not show:** accuracy in the wild. Ten commits of one project, labelled by the author of the tool, and the
number after the fixes is tuned. A second project and a blind reviewer are the next step.

## Second project: classic dbt-labs/jaffle_shop (untuned, one run, tool unchanged since the first project's fixes)
Every commit that touched `models/` after the initial one (20 commits, chosen by git history, not by outcome). Labels by Claude from the diffs, written
before the run. Pre-declared rule (in `run.py`, independent of the tool): a commit is excluded when either side's models do not bind on DuckDB over
empty seed tables: 14 of 20 are excluded (13 are the mid-refactor "alias juggling" commits that leave broken SQL; 51b79db also, because the seed CSV
at that revision still has no email column in the harness's schema fallback). Result on the 6 that ran: changes caught 1/1, controls clean 5/5.
Small n: this mostly shows the tool does not raise false alarms on real formatting/alias/`using`-to-`on` rewrites, and flags an added-columns edit.

## Blind label review (Haiku, shown only the diffs, no messages, no tool output) - `blind_labels_haiku.csv`
30 commits from both projects. The blind reviewer agreed with the author's label on all 17 commits that satisfy the bind rule or were not
broken mid-refactor; its 13 disagreements are all the broken intermediate commits, which the bind rule excludes (it called them DIFFERS or UNSURE
because the SQL does not run). No case that was measured had its label contradicted.

**Untuned numbers (one run each, tool as it was when run):** jaffle-shop (new) first run 2/7 caught, 3/3 controls clean; classic jaffle_shop 1/1 caught,
5/5 controls clean (6 of 20 ran). **Tuned:** jaffle-shop (new) 7/7 and 3/3 after three fixes found on it.
