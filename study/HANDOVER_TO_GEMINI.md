# Handover to Gemini: fixwitness (30 Nov 2026)

You are taking over the building. A second AI (Claude) only assesses, plans and reviews: when you finish a task, tell the owner the branch name or pull request
number, and the owner asks Claude to review it. Read this whole file first, then `study/PARALLEL_HANDOFF.md` sections 1 and 2 (how to connect, the rules).

## 1. What fixwitness is (one paragraph)
An open-source tool (MIT, Python 3.11+, repo github.com/batrarishab14/fixwitness). You give it the original and the changed version of SQL, a dbt model or
pandas/Polars code. It runs both on about 300 generated edge-case inputs built from your sample data, compares outputs cell by cell, and reports the smallest
input that differs, with a replayable proof. Use case worth building for: "I migrated or upgraded this code: did my numbers change?".

## 2. Where it stands (verified from files; main = 823cf53 or later)
| Fact | Number | Source |
|---|---|---|
| Real bug fixes caught (hand-read against release notes) | 26 of 63 (41%) | study/RUN13_COMPARISON.md |
| Same, on the half never tuned on | 11 of 32 | benchmark/realrepo/holdout.csv + study/RUN13_COMPARISON.md |
| False alarms on real refactors | 0 in 26 (2 flagged, both real) | study/RUN13_COMPARISON.md |
| Injected mistakes caught on 800 to 5,000 rows | 63 of 68 (plain sample test 50; row count + sums 47) | benchmark/mutation/results.csv |
| **Correct rewrites wrongly flagged on that data** | **10 of 22 (45%): the main weakness** | benchmark/mutation/results.csv, rewrite_triage.csv |
| Dialect migration (19 cited cases) | 15 caught, 4 of 19 false alarms; running the sample once: 16 and 2 | benchmark/dialects/RESULTS.md |
| dbt upgrade (`--dbt-upgrade`) | works on DuckDB; one real difference reproduced (duckdb 1.1.3 vs 2.0.1) | README, PR #19 |
| Speed | pandas check about 14 s | PR #15 |
| Users / PyPI / real Snowflake or Databricks runs | none / not yet / none | |

Read-only truths: a PASS is not a proof; 60% of real bug fixes are missed because the sample lacks the rows the bug needs; SQL runs on DuckDB (translated with sqlglot).

## 3. Rules (from the owner; break none)
1. Never push to `main`. Own branch per task from the LATEST `origin/main` (`git fetch origin && git checkout -b gemini/<task> origin/main`). Open a DRAFT pull request. Never merge.
2. Run the full tests before every push: `python -m pytest -q tests` (about 15 minutes). Never skip or weaken a test to get green.
3. Report only numbers a command in the repository reproduces, and write that command next to the number. Mark everything else "not measured". Never round up.
4. The held-out half of the real-package study (`benchmark/realrepo/holdout.csv`, column half=holdout) must not be read or tuned on. Tune on `tune` only.
5. Never contact anyone, post anywhere, or open issues or pull requests on any other repository. Do not touch the owner's other accounts. No employer material.
6. If you cannot push (no network or no token), do the work in a folder and give the owner a zip or a `git format-patch` to commit; say so plainly.
7. Commits are authored as the owner. End commit messages with a line naming yourself as co-author.

## 4. Plan, in priority order (effort in working hours; start at the top)

### G1. A "REVIEW" level for differences that only appear on invented edge cases (biggest product gain) , 8 to 12 h
Problem: 10 of 22 correct rewrites were flagged because they differ on edge cases (NULL or repeated keys, mixed-case groups) that the real data does not contain. A user who wants "same on today's data" sees noise.
Design to build and measure (adjust only with a written reason):
- Verdict `REVIEW` (exit code 0, printed prominently) when the sample as given and every input whose shape the user's data already contains give identical output, but some generated input differs. `FAIL` stays for: the sample as given differs, or a difference on an input category the data already shows (a NULL exists in that column, duplicates exist, etc.).
- The report says which edge case differs and "your data does not contain this case today".
- Measure with `python benchmark/mutation/run.py` (about 60 minutes cold, cached after): recall on 68 non-equivalent mistakes, and false alarms on 22 correct rewrites, before and after. Split honestly: choose the rule using models M01 to M06, report on M07 to M11 untouched. A mistake that becomes REVIEW instead of FAIL counts as "caught only as review"; report both.
- Done when: the two tables (before/after, tune/untouched) are in `benchmark/mutation/RESULTS.md`, the real-package study shows no confirmed catch lost (run it, see section 6), README documents the verdict, tests cover each rule.

### G2. Library migration pack , 4 to 6 h
Spec: `study/GEMINI_TASKS.md`, package E2. 25+ new pandas to Polars and pandas to DuckDB tasks with cited pitfalls; keep the original 17 numbers; do not tune `src/` on the new ones.

### G3. Pull-request gate , 4 h
Spec: `study/GEMINI_TASKS.md`, package E1 (answer-first PR comment, accept flow, copy-paste workflow, test on a throwaway PR in this repo only).

### G4. Safer runs , 4 h
Spec: `study/GEMINI_TASKS.md`, package E4. Never claim a protection you did not test.

### G5. Customer discovery kit (documents only; the owner sends) , 3 h
Write `docs/DISCOVERY.md`: a 10-question interview script for analytics engineers who migrated a warehouse or upgraded dbt in the last 12 months (what they checked, what broke, what it cost, what they would pay for); a one-page screening checklist; a tracking sheet template (CSV); the kill signal (fewer than 3 of 8 had the problem in a year means stop building). Do not contact anyone.

### G6. Paper references , 3 h
Branch `claude/exp-refs` has `study/paper/REFERENCES_CANDIDATES.md`. For each citation in `study/paper/DRAFT.md` marked `[CITE]`, fetch the real source and quote the exact sentence you rely on, or remove the claim. Known fixes: Datafold's README says "no longer actively supporting or developing" (not "archived").

### G7. Accuracy tweaks, last (low yield) , 4 to 6 h each
`study/GEMINI_TASKS.md`: A1 (quickbooks), A2 (hubspot, klaviyo, google_ads), F1 (marketo). Each needs a 116-package study run: ask the owner to have Claude run it, or run `.github/workflows/study.yml` on your branch yourself if you can (inputs: empty for all packages; `only` = comma list for a subset). Accept only if: no confirmed catch lost, refactor FAILs still 2 (fivetran_log@v2.4.0-a1, netsuite@v1.7.0), no package more than 2x slower.

## 5. What the owner does (not you)
PyPI trusted publisher (project fixwitness, owner batrarishab14, repo fixwitness, workflow publish.yml, environment pypi), a GitHub environment `pypi`, GitHub Pages from `main` /docs.
Then a release v0.6.0 is tagged and `pip install fixwitness` is verified. Interviews and outreach (G5) are the owner's.

## 6. How to measure and report each task
For every task, write in the pull request body: (1) what changed in one paragraph; (2) the exact commands you ran and their output; (3) tests: the count from `pytest -q`; (4) numbers with their source file; (5) what you did NOT measure; (6) risks.
Reproducible commands: `python -m pytest -q tests`; `python benchmark/mutation/run.py`; `python benchmark/dialects/run.py`; `python benchmark/migration/run_migration_bench.py`; real-package study: the `study` workflow (results appear on branches `study-results-run<N>`; baseline: `study-results-run36`, `results.csv` column `outcome`).

## 7. How Claude reviews (so you can pass it the first time)
The owner says "review PR #N". Claude: reads the diff and its scope; checks the branch contains current `main`; reruns the key command and compares each number to the file; runs or checks the full tests and CI; for any change to case generation requires the 116-package study with no catch lost; reads each new bug FAIL against its release note. It rejects a number it cannot reproduce.

## 8. Known pitfalls from this weekend (do not repeat)
- A branch started from an old `main` cost an hour: always fetch first.
- Two pull requests both edited the README and broke a test that requires the Quick start within the README's first 40 lines. Check `tests/test_first_run.py` after README edits.
- An installed copy and an editable install behave differently (the dbt upgrade check hid every difference on installed copies until fixed). Test in a clean virtual environment with `pip install .`.
- Ideas that did not work (do not retry without a new reason): filling columns on changed lines (lost a catch), role-named key linking (no effect), raising rows or cases (no effect or slower). Details: study/RUN10_COMPARISON.md, RUN11_COMPARISON.md, study/EXPERIMENTS.md.
- Sandboxes may block hosts (documentation sites, hub.getdbt.com). Say what was blocked; do not invent citations.

## 9. Suggested schedule (if you start Monday 30 Nov)
Tue 1 Dec: G1 built, benchmark run. Wed 2 Dec: G1 study run, review. Thu 3 Dec: G2, G5. Fri 4 Dec: G3, G6. Weekend: G4, then G7 only if time remains. Estimates, not promises.
