# Tasks for Gemini (or any other AI): three independent work packages

Use with `study/PARALLEL_HANDOFF.md` (sections 1 and 2: connect to GitHub, the rules). Paste into Gemini:
"Read study/PARALLEL_HANDOFF.md and study/GEMINI_TASKS.md in https://github.com/batrarishab14/fixwitness (branch
claude/fixwitness-memory-leak-8ej3fi). Do work package <E1|E2|E4>. Follow the rules."
Each package is its own branch from the latest `origin/main`, a full test run (`python -m pytest -q tests`, about 10 minutes) before
every push, a draft pull request, and nothing merged. Report only numbers a command in the repository reproduces.

## E1: pull-request gate (branch gemini/e1-gate)
Make the GitHub Action (`action.yml`, `.github/workflows`, `docs/ci/`) a drop-in gate for data-code pull requests, especially
AI-assisted ones. (1) The comment: answer first (one sentence, the smallest input, how to reproduce), details collapsed, and a documented
"accepted differences" flow (`fixwitness accept`, recorded in fixwitness.toml). (2) Inputs: `fail-on` (fail | review | never),
changed-paths filter, time budget, comment only when something changed. (3) A copy-paste example workflow in `docs/ci/` and a test that runs the
Action's logic on a throwaway git repo. (4) Check it end to end on THIS repository only with a throwaway PR, then close it and delete the branch.
Do not edit `cases.py`, `sql.py`, generators in `core.py` or `runner.py`.

## E2: library migration pack (branch gemini/e2-libs)
Extend `benchmark/migration/` (17 pandas to Polars tasks; `run_migration_bench.py`, `RESULTS.md`). Add 25+ new tasks: pandas to Polars (groupby
order, merge on NULL keys, dtype of ints with NULLs, rounding, rank method, datetime truncate, quantile interpolation, drop_duplicates keep,
sort stability), and pandas to DuckDB SQL. Each: original, correct rewrite, wrong rewrite with one documented pitfall (cite the library docs URL
after reading it; leave out any you cannot cite), a data generator, ground truth measured on 3000 rows. Report four settings (default,
`--profile migration`, sample-only, row-count baseline): wrong caught, correct flagged. Keep the original 17 numbers unchanged; report the new
tasks separately and do NOT tune `src/` on them (a false alarm is a finding to list, not to fix). No `src/` edits.

## E4: safer runs (branch gemini/e4-sandbox)
The first risk a reviewer raises: scripts run as the user (process isolation and a timeout, not a sandbox). Smallest honest step: (1) find what
isolation works without root or Docker on Linux, GitHub runners and macOS; `--no-network` (unshare) exists, Linux only; (2) a documented container
recipe (Dockerfile plus one `docker run` mounting the repo read-only), tested if docker is present, else marked "untested"; (3) a `--sandbox`
option only if you can implement it and TEST it (a script that writes outside the work dir or reads ~/.ssh is blocked); (4) update SECURITY.md
and README Limits with exactly what is and is not isolated. Never claim a property you did not test. Touch only `runner.py`, `cli.py`/`config.py`
for the option, `SECURITY.md`, `docs/`, `Dockerfile`, tests.

---
# Addendum (30 Nov 2026, 1:50 AM EST): Gemini/Jules takes six packages, run in parallel

Jules (or any agent) can run several tasks at once: start ONE TASK PER PACKAGE below, each on its own branch. Do not combine them.
Packages E1, E2, E4 are above. Three more:

## A1: quickbooks misses (branch gemini/a1-quickbooks)
Tune-half misses quickbooks@v0.9.1 (credit sign flip, `total_amount` empty in every seed row), v0.12.2 (one more column in a coalesce list),
v0.14.1 (`nullif(total_amount, 0)`), v1.6.2 and v1.9.2 (fallback account lookup needs a foreign key that points at a real parent row).
Do not repeat what failed: filling the columns on changed lines lost quickbooks@v0.15.0 (study/RUN11_COMPARISON.md on branch claude/exp-run11-doc);
linking keys named for their role changed nothing (study/RUN10_COMPARISON.md). Diagnosis so far: study/MISSES_TUNE_HALF.md on branch claude/exp-trigger.
Find why each still passes (real diff from a blobless clone of fivetran/dbt_quickbooks, the seeds, the run's proof.json on branch study-results-run33),
then the smallest general generator or linker change that makes the needed rows appear, with unit tests.

## A2: edge values and new columns (branch gemini/a2-edge-values)
hubspot@v1.9.3 (ids cast to int instead of bigint: needs an id above 2,147,483,647), klaviyo@v1.1.1 (a new JSON shape in property_attribution:
needs a JSON-shaped value), google_ads@v1.3.1 (the fix reads two NEW source columns the seed lacks). Make general generators driven by what the
SQL does (casts to int add 2147483648; JSON functions on a text column add a minimal JSON object; a column the changed SQL reads and the seed lacks is added),
each with a unit test. Same diagnosis files as A1.

## F1: marketo@v0.9.1 without the timeout (branch gemini/f1-marketo)
marketo@v0.9.1: the 31 delete-lead rows point at no real lead, so a repeated delete never fans out. Cause found: `lead_id` matches two tables
(`marketo_lead_data` and `marketo_activity_merge_leads_data`, which only ends in the word "leads"), so `link_tables` links nothing. A first fix that
prefers the table whose whole name matches is on branch claude/w1-dupkeys (PR #17) but made marketo run past 1500 s (baseline 586 s). Take the linking
change only, find what makes the run slow and bound it, keep marketo under 2x its baseline, and add a unit test. Do NOT touch the pairs generator (already in PR #22).

## What Gemini/Jules can and cannot do, and the split of work
- Gemini writes code and tests, runs `python -m pytest -q tests` (about 10 minutes) before every push, pushes its branch and opens a DRAFT pull request.
- Gemini probably cannot run the 116-package study (it needs the GitHub Actions workflow). Do NOT claim catch numbers. Write in the PR: "needs a study run".
- The orchestrator (Claude) runs the study on your branch (30-candidate fast set, then a full run), reads every new FAIL against its release note, and merges only if
  no confirmed catch is lost, refactors stay at 2 real FAILs, and no package is more than 2x slower.
- Estimates (not promises; each begins when Jules starts the task): E2 3 to 4 hours, E1 3 hours, E4 3 hours, A1 4 to 6 hours, A2 4 to 6 hours, F1 3 to 4 hours.
  Then 1 to 2 hours of study runs and review each.
