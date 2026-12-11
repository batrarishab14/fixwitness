# Scorecard v1: 11 incidents and the three-tool head-to-head (11 Dec 2026, untuned, one run each)

Plan and its review: [PLAN.md](PLAN.md). Frozen before any run: `FROZEN.sha256` (sha256 of `INCIDENTS.csv` and `cases.json`; `sha256sum -c FROZEN.sha256` still passes). `benchmark/realrepo/holdout.csv` was not read. No contact, no change to any public repo.

## 1. The 11 incidents: 0 of 11 runnable by the standalone SQL check
Labels: Claude (from the 8 Dec pain research, re-read at source for most; rows 6, 7, 17 were read at first pass only). List: [INCIDENTS.csv](INCIDENTS.csv).

| label | count | rows |
|---|---|---|
| runnable (public old/new SQL pair exists) | **0** | none |
| replayed (committed replay, not a standalone-SQL run) | 2 | 10 (pandas #52151: MISSED, dev build only), 22 (DuckDB 0.8: CAUGHT, version-pair mode, battery written knowing the target) |
| not runnable | 9 | 5, 6, 7, 8, 12, 17, 21, 23, 30 |

So the standalone SQL check was run on **0** incidents and the recall target (9 of 11) is **not met: 0 of 11 by this check**. The 2 replays are old same-author results and are not counted as a run. Reasons: engine behaviour changes that need Snowflake, Spark, Postgres or MySQL in two versions; vendor posts with no SQL; one source (Netlify) blocked by this session's network; sqlglot #1902 is a GitHub discussion whose text could not be fetched. I did not write SQL for any of them, because a synthetic pair would be our case, not the incident. Reaching 9 of 11 would need a version-pair mode (frozen by the owner) plus the actual SQL from the sources.

## 2. Head-to-head on scorecard v1 (47 cases)
Cases: 32 pairs rendered from merged dbt-utils, dbt-expectations and dbt-audit-helper commits (`upstream_fixes`) plus 15 pairs from commits that call themselves a refactor (`refactor_audit`, PR 91's committed CSV). 23 labelled `different`, 24 `equivalent`. **Label source:** the maintainer's commit message (fix or refactor), judged by Claude; 6 labels are `disputed` because an earlier replay in plain DuckDB contradicts the message (U26, R01, R04, R06c, R06d, R11b), flagged before this run and shown both ways. R12b is a display-only change and keeps its as-written label.
**Caveats you must read:** (a) we chose the commits, wrote the macro arguments and table types, and rendered the SQL with a Jinja shim, so only the SQL and the commit message are upstream's; (b) these cases were run on fixwitness before (21/23, 1/9), so this is **not** a fresh unseen measurement and does not count toward rule 9's "fresh outside" number; (c) n is small, 6 cases come in same-macro pairs; (d) dbt packages only.

Same inputs for all: `old`, `new` SQL and column types per case (`cases.json`). Each tool run once. fixwitness: `sqlequiv.check_equivalence`, 200 generated inputs, seed 1337, duckdb 1.5.6, sqlglot 30.8.0, main 07dce5f, py3.13. provensql 0.2.0 (PyPI), given a catalog with the column types, sqlglot 30.40.0. sql-equivalence-guard 0.1.0 at git fb3bca78 (not on PyPI), 200 trials, 60 rows, seed 1337, nullable columns, ints 0..40; two settings fixed in PLAN.md before the run: edge bias 0.0 (its CLI default) and 0.15 (the value its README recommends). Raw per-case CSVs: `raw/results_*.csv`, versions in each row.

### Labels as written (maintainer commit message)
| tool | caught | missed | false alarms | controls clean | could not run (bugs / controls) |
|---|---|---|---|---|---|
| fixwitness | 22/23 | 1 | 6/24 | 18 | 0 / 0 |
| provensql | 5/23 | 0 | 0/24 | 1 | 18 / 23 |
| sql-equivalence-guard bias 0.0 | 13/23 | 10 | 2/24 | 22 | 0 / 0 |
| sql-equivalence-guard bias 0.15 | 17/23 | 6 | 6/24 | 18 | 0 / 0 |

### With the 6 disputed labels corrected (U26, R01, R04, R06c, R06d, R11b)
| tool | caught | missed | false alarms | controls clean | could not run (bugs / controls) |
|---|---|---|---|---|---|
| fixwitness | 27/27 | 0 | 1/20 | 19 | 0 / 0 |
| provensql | 5/27 | 0 | 0/20 | 1 | 22 / 19 |
| sql-equivalence-guard bias 0.0 | 14/27 | 13 | 1/20 | 19 | 0 / 0 |
| sql-equivalence-guard bias 0.15 | 22/27 | 5 | 1/20 | 19 | 0 / 0 |

### Per set, as written
**upstream_fixes**

| tool | caught | false alarms | could not run |
|---|---|---|---|
| fixwitness | 22/23 | 1/9 | 0 |
| provensql | 5/23 | 0/9 | 27 |
| sql-equivalence-guard bias 0.0 | 13/23 | 1/9 | 0 |
| sql-equivalence-guard bias 0.15 | 17/23 | 1/9 | 0 |

**refactor_audit**

| tool | caught | false alarms | could not run |
|---|---|---|---|
| fixwitness | 0/0 | 5/15 | 0 |
| provensql | 0/0 | 0/15 | 14 |
| sql-equivalence-guard bias 0.0 | 0/0 | 1/15 | 0 |
| sql-equivalence-guard bias 0.15 | 0/0 | 5/15 | 0 |


How to read it:
- **fixwitness** caught 22/23 as written; the one miss is U26, which is a label dispute (the DuckDB rendering is genuinely equivalent). Its 6 flagged controls are 5 disputed refactors that replay to real differences (R01, R04, R06c, R06d, R11b) plus R12b (value shown to the user changes, pass/fail does not). With the 6 disputes corrected: 27/27 caught and 1/20 flagged (R12b). **Those corrections were made by us from our own earlier replays, so read the as-written table first.**
- **provensql** is conservative by design: of 47 cases it answered 5 DIFFERENT/SCHEMA_CHANGE, 1 EQUIVALENT, and **41 UNKNOWN or parse errors** (28 "canonical forms differ and neither proof stage decided", 7 parse errors on the rendered SQL, 6 other). Its 0 false alarms come from not deciding, not from deciding correctly: 23 of 24 controls were "could not run". Not a defect: it never claims a wrong answer; it just does not answer most of this kind of SQL (windows, complex CTEs, QUALIFY-style rewrites).
- **sql-equivalence-guard** needs the user to choose edge bias. At its default 0.0 it caught 13/23 with 2/24 false alarms; at the README's 0.15 it caught 17/23 with 6/24 (the same 5 disputed refactors plus R12b flagged, i.e. real differences). It never errored.
- **Not a win to claim.** fixwitness is ahead on catches in both tables, but the tuning of its generator was done on a set that includes many of these very cases (they are the upstream_fixes cases), and the cases are ours to select. The honest statement is: on these 47 cases, same-author selected, fixwitness caught more than either rival; it does not show the product works on cases it was not developed against.

## Harness notes (disclosed, nothing hidden)
- provensql's first run (`raw/results_provensql_run0_wrapper_bug.csv`) was 47 errors from a wrong import in my wrapper (`from provensql import compare` gives a function); fixed in `run_tool.py` and re-run once. The numbers above are the second run. Nothing else was re-run.
- Provensql catalog maps `integer`, `text`, `date`, `timestamp` to INT64, STRING, DATE, TIMESTAMP; sql-equivalence-guard has no key pools or boundary values here (generic setting). Both are my reconstruction, not the authors' recommended workflows.
- sql-equivalence-guard has no PyPI release; installed from a public clone, read-only.

## Reproduce
```
python -m venv fwv && . fwv/bin/activate && pip install duckdb==1.5.6 sqlglot==30.8.0 -e . && PYTHONPATH=src python benchmark/scorecard_v1/run_tool.py fixwitness out.csv
python -m venv rv && . rv/bin/activate && pip install provensql==0.2.0 && python benchmark/scorecard_v1/run_tool.py provensql out.csv
# sql-equivalence-guard: clone julianodutraa/sql-equivalence-guard at fb3bca78, pip install -e ., then run_tool.py seg0 / seg15
python benchmark/scorecard_v1/summarize.py
```
