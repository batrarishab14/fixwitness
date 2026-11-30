# fixwitness 0.6.0: brief for a technical review

Everything below is checked against files in this repository. Where something is not measured or not done, it says so.
Date: 29 Nov 2026. Author: Rishab Batra.

## 1. What it is, in one paragraph
fixwitness runs the original and the changed version of data code (SQL, dbt models, pandas/Polars/PySpark, scripts) on about 300
generated edge-case inputs built from the sample data the project already has, and reports where the output differs, with the
smallest input that shows it. It needs no expected output. It runs as a CLI, a GitHub Action (PR comment), a Claude Code skill and an MCP
server. Python 3.11+, MIT, no runtime dependencies (DuckDB, dbt, sqlglot, pandas, polars are optional).

## 2. The problem and the use case worth buying
Silent changes to numbers after a rewrite: an AI-assisted refactor, a library or warehouse migration, a dbt upgrade (dbt's own CLI now says v2
is the default for new installs). Differential comparison is the right tool when the change should not alter output.
Where it is strongest (measured): behaviour-preserving changes (refactors, migrations). Where it is weaker: finding a bug in a single version.

## 3. Evidence (all reproducible; each links to its source file)
| Claim | Number | Source |
|---|---|---|
| Real bug fixes caught, hand-confirmed | 24 of 63 (run 5's checkable set; 38%), 11 of 32 in a held-out half | study/RUN9_COMPARISON.md |
| Real refactors: false alarms | 0 in 26 checked (2 flagged, both real); 17 more could not be exercised | benchmark/realrepo/runs/run5/, RUN9 |
| Why the rest are missed | 10 of 10 diagnosed: the test data lacks the rows the bug needs | study/MISSED_BUGS.md |
| Library migrations (author-written, 17 cases) | 9 of 9 mistakes caught; 0 of 8 correct rewrites flagged with the migration profile | benchmark/migration/RESULTS.md |
| Reliability on real packages | all 116 candidates run to a result (none crashes the runner; 28 report "not exercisable" or no compiled change); 13 packages checked weekly against hand-verified outcomes | benchmark/realrepo/regression.csv, RUN9 |
| Tests | 190+ tests; CI runs tests, data checks on real seeds, the migration benchmark, and an install test | .github/workflows/ |

Verify in 10 minutes: `pip install git+https://github.com/batrarishab14/fixwitness`, `fixwitness demo`; then
`python benchmark/realrepo/check_regression.py <results.csv>` against any study-results branch.

## 4. What changed this week (merged, each with green CI and a full real-package study where it touches case generation)
Memory runaway fixed (a 16.8 MB seed made a run grow past 5 GB); rolling-window code now exercised; "not exercisable with this data"
instead of a silent PASS; migration profile (also applied automatically between DataFrame libraries); honest confidence score; two row
generators (two matching rows; an all-empty column filled); weekly regression check; a held-out split fixed before tuning.
Two of my own changes broke something (a CI test; a lost confirmed catch): both were caught by CI or the real-package study and fixed.

## 5. Architecture in five lines (src/fixwitness, 9.9k lines)
`plan.py` resolves what to run (git diff, files, dbt project, DataFrame function) -> `cases.py`/`sql.py`/`formats.py` generate inputs ->
`runner.py` runs both sides in a temp dir with a timeout -> `compare.py` compares cell by cell -> `shrink.py`/`explain.py`/`report.py` produce
the finding, the smallest input, a replayable proof (`docs/proof.schema.json`). `exercise.py` says when no input reaches the change.
`dbtmode.py` builds both versions with dbt itself; `warehouse.py` runs on Postgres (Snowflake/BigQuery connections are untested).

## 6. Risks a reviewer should weigh (stated plainly)
1. **It executes the scripts it is given as the user.** Process isolation and a timeout, not a sandbox (SECURITY.md). Use CI or a container for untrusted code.
2. **Accuracy is modest and measured on one vendor's packages** (Fivetran dbt, Postgres). 38% of real bug fixes; the rest need rows the sample lacks.
3. **A PASS is not a proof.** Every PASS says so and gives the measured miss rate; small samples score LOW and the report says why.
4. **No outside users yet; not on PyPI** (the publish workflow is ready; it needs the owner's PyPI trusted-publisher setup).
5. **Warehouse coverage:** Postgres tested; Snowflake and BigQuery follow the documented APIs and are untested.
6. **The labels and the reading of findings are by one person** (the author); a second reader is planned (study/paper/DRAFT.md).
7. **Author-written benchmarks** (migration) are demonstrations; the real-package study is the evidence.
8. **Commits are unsigned** (authored as the owner); GitHub shows them as Unverified.

## 7. Decisions asked of the reviewer
1. Is "did the upgrade or migration change my numbers?" the right lead use case, or should the product stay a general fix checker?
2. Release now as 0.6.0 on PyPI (soft launch), or wait for the dbt-upgrade mode (about 3 days) and the Snowflake/BigQuery tests?
3. Sandboxing: is process isolation enough for the launch, or should a container runner come first?
4. Priority after launch: accuracy (more row generators, measured on the held-out set) vs adoption (Marketplace, talks) vs the paper.

## 8. Next 30 days
Release and install check on a clean machine; interviews with 8-10 analytics engineers (kill signal: fewer than 3 had the problem in a year);
upgrade mode for dbt v1 vs v2; speed (typical PR under 2 minutes); the next generators (ties on window keys, linked rows); paper submission;
2-3 upstream fixes with proofs. Plan: study/PLAN_BUSINESS_ADOPTION_ACCURACY.md.
