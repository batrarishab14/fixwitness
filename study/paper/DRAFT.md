# Test Fixtures Hide Real Data Bugs: Differential Testing on 116 Releases of Production dbt Packages

**Draft v0.1, 29 Nov 2026. Author: Rishab Batra.** Every number below is computed from files in this repository; the
file is named next to each claim. `[CITE]` marks a statement that needs a verified reference before submission; no
reference has been invented.

## Abstract

Data transformation code (SQL, dbt models, DataFrame pipelines) is changed constantly, increasingly by AI assistants,
and a change that silently alters a number is rarely caught by the tests that ship with the code. We ask two questions on
real code: would a differential checker that needs no expected outputs have caught the bugs that maintainers of widely used
dbt packages later fixed, and how often does it raise false alarms on changes their authors described as behaviour-preserving?
We froze a corpus of 216 single-pull-request releases from Fivetran's public dbt packages, labelled from their changelogs
before any run, and ran fixwitness, an open-source differential checker, on the in-scope 71 bug fixes and 39 refactors
with default settings on Postgres. On the first protocol run fixwitness reported a difference for 31 of 63 checkable bug fixes;
reading each against its release note, 22 are the described bug (35%). On refactors it reported 2 differences in 25 checkable
releases, both real. The central finding is about the fixtures rather than the tool: in all 10 misses we diagnosed, the package's
own integration-test seed data did not contain the row combination the bug needs (a second account of a type, two policies on
one ticket, a non-null foreign key), in either version. No single-value mutation can expose such a bug. Generating the missing
precondition from the SQL (two rows sharing a value the query compares a column with) added a confirmed catch in a held-out half
of the corpus without new false alarms. We release the corpus, labels, harness and results.

## 1. Introduction

- Problem: data code changes silently change numbers; dbt projects ship tests (`not_null`, `unique`, `relationships`) and small seed
  fixtures, but those check properties, not whether a change preserved output. `[CITE: dbt testing docs]`
- Survey context (verify wording and source before use): dbt Labs' 2026 State of Analytics Engineering report says 71% of respondents
  worry about wrong outputs reaching stakeholders, and 72% prioritise AI-assisted coding versus 24% AI-assisted pipeline testing or
  observability. `[CITE: dbt Labs 2026 report; re-check figures]`
- Differential testing compares two versions on the same inputs and needs no oracle `[CITE: McKeeman 1998, differential testing]`.
  Data-diff tools compare versions on existing data (Recce; Datafold's open-source data-diff was archived in May 2024)
  `[CITE: project pages, re-check]`. They cannot show a difference on data that does not exist.
- Contributions:
  1. A frozen corpus of 216 real releases from 52 Fivetran dbt packages with changelog-derived labels fixed before any run, and a
     harness that re-runs it (`benchmark/realrepo/`).
  2. An empirical measure of what a no-oracle differential checker catches on real bug fixes (22 of 63 confirmed by hand on the
     protocol run; 23 of 63 on the current code) and its false-alarm rate on real refactors (no false alarm in 25 checked).
  3. A diagnosis of misses: in 10 of 10 diagnosed cases the fixture lacks the bug's precondition, in both versions.
  4. Two mechanisms that follow from it, measured on the corpus: reporting "not exercisable with this data" instead of a silent pass,
     and synthesising the missing precondition from the SQL; the latter evaluated on a held-out half fixed before tuning.

## 2. fixwitness

- Input: the original and the changed code (a git commit range, or two files), and the sample data the project already has
  (dbt seeds). No expected output.
- Cases: about 300 inputs built from the first rows of the sample by changing one cell or a pair of rows per category (NULL column,
  empty value, duplicate key, duplicate row, case and whitespace variants, number formats, time edges, boolean flips, pairs of rows of one
  group); for dbt, the project's own tests are applied as rules so invalid inputs are reviewed, not failed. (`src/fixwitness/cases.py`, `sql.py`)
- Execution: dbt builds both versions with the project's own macros and packages, on DuckDB or a warehouse (Postgres in the study);
  the published models downstream of the change are compared cell by cell. (`dbtmode.py`, `compare.py`)
- Output: PASS / FAIL / INCONCLUSIVE, each difference shrunk to the fewest rows that show it, explained in a sentence, with a replayable
  proof record. (`shrink.py`, `explain.py`, `report.py`)
- Exercise check (added during this work): if the change tests a value no input row contains, or reads a column that is empty in every
  input, a PASS becomes INCONCLUSIVE ("not exercisable with this data"). (`exercise.py`)
- Precondition synthesis (added during this work): (a) a value the change tests that no input has is given to the column it is compared
  with; (b) for each value the SQL compares a text column with, two rows receive it, so a join or filter on that value can fan out.
  (`core.py: _precondition_cases, _fanout_cases`)

## 3. Study design (protocol committed before the first run: `benchmark/realrepo/PROTOCOL.md`)

- Corpus: Fivetran's public dbt packages, cloned with full history. A release is a candidate when its CHANGELOG entry names exactly one
  pull request that is one commit on the main line and changes at least one `.sql` file in `models/` or `macros/`. 216 candidates
  (161 bug-fix, 55 refactor) across 52 packages, dated Dec 2021 to Nov 2026. (`candidates.csv`)
- Labels, from the CHANGELOG text only, before any run: bug fixes `wrong-data` (60) or `crash-on-data` (13), else out of scope
  (one-warehouse only, compile error, non-default configuration, incremental only, connector-specific types, feature); refactors
  `refactor` or `out:announced`. In scope: 71 bug fixes, 39 refactors (two bug-fix releases whose text describes only a refactor moved).
- Direction: a bug fix is run in the direction a bug arrives (the fixed commit is the original, its parent is the change), so the question
  is whether the checker flags the change that introduces the bug. Refactors run parent -> commit.
- Execution: `fixwitness check --base <parent> --no-attacks`, defaults only, one run per candidate, 25-minute limit, Postgres 16 with
  dbt-postgres, the package's own integration-test seeds as the only data. (`run_study.py`, `.github/workflows/study.yml`)
- Reading: every reported difference on a bug fix was read against the release note and classified `matches` (the described bug),
  `same-model` (in the model the note names, field not named), `unclear`, or `not-the-bug`. Only `matches` is counted as a catch.
  (`runs/run5/bug_inspections.csv`)
- Held-out split for the synthesis evaluation: whole packages assigned to `tune` or `holdout` with a fixed seed, committed before the
  synthesis generator was written. (`benchmark/realrepo/holdout.csv`, `study/HOLDOUT.md`)

## 4. Results

### RQ1: real bug fixes
- Protocol run (run 5): 63 of 71 bug fixes could be checked (8 did not compile or changed no compiled SQL). fixwitness reported a
  difference for 31 (49%, the upper bound). Read against the notes: 22 `matches`, 3 `same-model`, 4 `unclear`, 2 `not-the-bug`.
  **Confirmed catch rate 22 of 63 (35%).** (`runs/run5/RESULTS.md`)
- Current code (run 8, after the changes in section 2): all 22 still caught, plus zendesk_source@v0.18.2 (crash on an `agent:` actor id
  with no number), found by a two-row synthesised case: **23 of 63 (37%)**. (`study/RUN8_COMPARISON.md`)

### RQ2: real refactors
- Run 5: 25 of 39 refactors checkable; 2 differences reported, both real (a release described as a speed-up that changed output; a changed
  `source_relation`). **No false alarm in 25.** Unchanged on the current code (same 2; run 8). (`runs/run5/RESULTS.md`, `RUN8_COMPARISON.md`)

### RQ3: why bugs are missed
- 10 misses diagnosed by reading the real diff and the real seed CSVs, most also re-run under Postgres (`study/MISSED_BUGS.md`). In all 10,
  the seed lacks the precondition in both versions, for example: zero `Accounts Payable` rows (quickbooks v0.5.3), no ticket linked to two
  SLA policies (zendesk v1.5.1), no two role-change rows with the same timestamp (zendesk v1.0.1), `total_amount` null in every row
  (quickbooks v0.9.1), a foreign key pointing at a missing parent (quickbooks v1.6.2, v1.9.2). 22 of the 32 misses remain undiagnosed.

### RQ4: do the mechanisms help?
- Exercise check: on the current code, 13 releases that previously returned a silent PASS are now reported as not exercisable with the seed
  data (`study/RUN6_COMPARISON.md`). This changes no catch count; it removes false assurance.
- Synthesis: first value synthesis made 4 previously unexercisable releases run and added one new FAIL whose reading is `unclear`
  (quickbooks v0.5.3: shows the precondition, not the duplicate) (`RUN7_COMPARISON.md`); the two-row generator added one confirmed catch in the
  **held-out** half (9 -> 10 of 32 checked) and none in the tune half (13 of 31), with no new refactor difference (`RUN8_COMPARISON.md`).
- Regression guard: 13 packages with hand-verified outcomes run weekly; during this work it would have flagged a change that briefly lost the
  stripe v0.14.1 catch (`benchmark/realrepo/regression.csv`).

### Secondary: library migrations (author-written, small)
- 17 pandas -> Polars migrations (8 correct, 9 with documented pitfalls), ground truth measured on 3000 rows: default settings catch 9 of 9
  but flag 8 of 8 correct rewrites (parsing and printing differences); a migration profile catches 9 of 9 and flags 0 of 8; running the
  sample alone catches 8 of 9. Tuned after seeing the runs; reported as a demonstration only. (`benchmark/migration/RESULTS.md`)

## 5. Discussion
- For package maintainers: integration-test seeds are written to make models compile and tests pass, not to contain the multi-row situations
  bugs live in. Adding a second row of each type, a child row per parent, and ties on window keys would have exposed most diagnosed misses.
- For tool builders: mutating existing rows has a ceiling; generating preconditions from the query (joins, filters, window keys) is where
  the remaining catches are. One generator moved one held-out catch; more generators are needed and must be measured the same way.
- For users: a PASS from any data-diff or differential tool means "no difference on these inputs". Tools should say when the inputs never reach
  the change.

## 6. Threats to validity
- One vendor's packages (Fivetran), one warehouse in the main runs (Postgres); results may differ elsewhere.
- Labels from changelog text; the reading of findings was done by the tool's author (no second reader yet; plan: an independent reader on all
  31+ flagged releases and Cohen's kappa).
- The held-out half is not fully unseen: 4 of its misses were hand-diagnosed before the split. Releases after the freeze (`after_freeze.csv`)
  are the clean test set and are not yet reported.
- Tool versions (dbt-core, adapters) are the latest at run time and recorded per run, not pinned.
- Small effect sizes: the synthesis gains are 1 confirmed catch; no statistical claim is made.

## 7. Related work `[ALL CITE, verify each]`
Differential and metamorphic testing of compilers and databases (e.g. SQLancer-style approaches to DBMS testing) test the engine, not the
user's query. Data validation tools (Great Expectations, dbt tests, Soda) check declared properties. Data-diff tools (Recce, Datafold) compare
versions on existing data. Test-data generation for SQL queries (query-aware generation to cover predicates, e.g. work on SQL test-data generation
and mutation testing of SQL) is closest to the synthesis direction. Position: we measure on real releases with a frozen protocol, and the finding
is about fixtures.

## 8. Artifact
Corpus, labels, harness, every run's results (branches `study-results-run*`), hand-read files and the tool: github.com/batrarishab14/fixwitness
(MIT). A DOI-archived snapshot will accompany submission.

## To do before submission
1. Verify every `[CITE]` with a real source; remove any claim without one.
2. Second reader for the 31+ flagged bug fixes; report agreement.
3. Report the after-freeze releases as the clean test.
4. Diagnose more of the 22 undiagnosed misses.
5. Choose a peer-reviewed venue (not pay-to-publish), check its page limit and format, convert to its template.
