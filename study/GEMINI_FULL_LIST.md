# Complete list for Gemini (1 Dec 2026, written after G1 opened PR #26)

Use with `study/HANDOVER_TO_GEMINI.md` (what the tool is, the rules) and `study/GEMINI_TASK_CARDS.md` (cards T1 to T6, full text).
One card at a time, one branch per card (`gemini/<card>` from the latest `origin/main`), draft pull request, never merge, never push to `main`,
never commit `poetry.lock`, report only numbers a command reproduces. If Gemini cannot push (sandbox without network), see `HANDOVER_TO_GEMINI.md` rule 6.
Where Gemini works from pasted text only (no repository), do only the "text" cards marked [T].

## Where things stand (facts, from files and pull requests)
- main = 26 of 63 real bug fixes (41%), held-out half 11 of 32, 0 false alarms in 26 refactors (study/RUN13_COMPARISON.md).
- Benchmark on 800 to 5,000 rows: 63 of 68 mistakes caught, 10 of 22 correct rewrites flagged (benchmark/mutation/RESULTS.md).
- **G1 = PR #26 (draft, not merged, not yet reviewed by Claude):** REVIEW verdict (exit 0) for differences only on edge cases the data lacks. Its own numbers: false alarms 10 to 1 of 22
  (tune 7 to 0, untouched 3 to 1), mistakes FAIL 63 to 60 (3 become REVIEW; FAIL-or-REVIEW still 63). Off by default for dbt projects. The real-package study for it was still running.
  Do not start anything marked [src] until PR #26 is merged or the owner says go: it changed 10 files in src/fixwitness.

## NOW: safe in parallel with PR #26 (no src/ edits)
| # | Card | Files | Kind |
|---|---|---|---|
| 1 | **T3** interview kit | docs/DISCOVERY.md, docs/discovery_tracker.csv | [T] text only |
| 2 | **T1** release checklist and DOI metadata | docs/RELEASE_CHECKLIST.md, .zenodo.json | needs repo |
| 3 | **T2** Marketplace readiness of the Action | action.yml (fields only), docs/ci/ | needs repo |
| 4 | **T5** tests for the least-covered functions | tests/test_extra_*.py | needs repo + test run |
| 5 | **T4** paper references, verified | study/paper/REFERENCES.md | needs web fetch |
| 6 | **T6** memo: scope dbt runs to changed models | docs/DBT_SCOPING.md | needs repo (read only) |
| 7 | **R1** REVIEW measured on two more benchmarks | docs/REVIEW_MEASURED.md | needs repo + run |
| 8 | **P1** second-reader packet for the study | study/paper/SECOND_READER_PACKET.md, study/paper/agreement.py | needs repo |
| 9 | **A0** architect analysis (one big prompt, text) | none (answer in chat) | [T] |

### R1. Measure REVIEW on the other benchmarks (after PR #26 is pushed; read only)
Goal: PR #26 measured only the mutation benchmark. Check REVIEW on `benchmark/dialects` and `benchmark/migration`, where it was not measured.
Steps: `git fetch origin && git checkout -b gemini/r1 origin/claude/g1-review-level`; `pip install duckdb sqlglot pandas polars`; run `python benchmark/dialects/run.py` and `python benchmark/migration/run_migration_bench.py` (each about 10 minutes); compare each result file with the same command on `origin/main` (use `git worktree add /tmp/m origin/main`).
Report only: for each benchmark, wrong rewrites caught as FAIL, as REVIEW only, missed; correct rewrites FAIL, REVIEW, PASS; before and after. Do not edit src. File: docs/REVIEW_MEASURED.md with the commands and the two tables.

### P1. Second-reader packet (documents and one small script)
Goal: the study's findings were read by one person; a second independent reader is needed for any paper (study/paper/DRAFT.md, threats to validity).
Steps: from `benchmark/realrepo/runs/run5/bug_inspections.csv` and the run-5 findings, choose 12 flagged bug-fix releases (all 12 chosen by a fixed rule written in the file, e.g. every 3rd by id). For each write a blinded entry: package, release, the release-note text (copy from the package CHANGELOG), the finding sentence from the report, and NO label. Write the instructions for the reader (labels: matches, same-model, unclear, not-the-bug, with the definition of each from study/paper/DRAFT.md section 3). Write `study/paper/agreement.py`: reads two CSVs of labels and prints percent agreement and Cohen's kappa; include a test with a tiny example whose answer you computed by hand.
Check: `python study/paper/agreement.py study/paper/example_a.csv study/paper/example_b.csv` prints the hand-computed values.

### A0. Architect analysis (text only; paste, no repo needed)
Use the single big prompt from the owner's last message (Parts 1 to 5 over src_bundle.txt, results_run36.csv, bug_inspections.csv, MISSED_BUGS.md, mutation_results.csv, rewrite_triage.csv). Claude checks every cited line.

## AFTER PR #26 MERGES [src]: one at a time, Claude runs the 116-package study before merge
- **S1 scoped dbt runs** (from the T6 memo): build and compare only models changed and their downstream. Target: checks under 2 minutes on a typical package. Measure time on 5 packages before and after.
- **S2 library migration pack** (benchmark/migration/, no src edits): 25+ new pandas to Polars and pandas to DuckDB tasks with cited pitfalls; keep the original 17 numbers; do not tune src on the new tasks.
- **S3 pull-request gate** (action.yml, docs/ci/, comment text): answer-first comment, accepted-differences flow, `fail-on` input (fail, review, never); test on a throwaway PR in this repository only, then close it.
- **S4 safer runs** (runner.py, SECURITY.md, Dockerfile): a documented container recipe and a `--sandbox` option only if a test proves a script cannot write outside its work dir or read ~/.ssh. Never claim an untested protection.
- **S5 accuracy tweaks, low yield**: quickbooks misses, hubspot/klaviyo/google_ads edge values and new columns, marketo linking without the timeout. Each accepted only if the study shows no confirmed catch lost (intercom, linkedin, quickbooks@v0.15.0, stripe@v0.14.1; marketo finishes), refactor FAILs still 2, no package more than 2x slower.

## Owner only (not Gemini)
PyPI trusted publisher (project fixwitness, owner batrarishab14, repo fixwitness, workflow publish.yml, environment pypi); GitHub environment `pypi`; GitHub Pages from main /docs;
Zenodo-GitHub link and a release v0.6.0 (docs/RELEASE_CHECKLIST.md from T1); Marketplace listing (T2); five to eight interviews using docs/DISCOVERY.md; a second reader for P1;
approval before any upstream pull request (Zendesk #284 text is ready in benchmark/realrepo/open_issues/zendesk-284/PR.md) or any outreach.

## After the interviews
Card I1 [T]: the owner pastes the filled tracker CSV; Gemini returns counts (how many had the problem, hours lost, what they checked, what they would pay) and states the stop signal result (fewer than 3 of 8 means stop building). No invented rows.
