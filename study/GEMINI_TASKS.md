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
