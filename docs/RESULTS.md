# Measured results

All case files behind these numbers were written by the tool's author or with AI models, not by outside parties, and
they are not part of this repository. Treat them as development results and expect lower numbers on your own code.
"Tuned" means the tool was changed after seeing the cases. "Untuned" means the set was run once, before any change.

| What was measured | Result | Tuned or untuned | Who wrote the cases |
|---|---|---|---|
| dbt model edits checked by `fixwitness dbt` (40 that change results and 40 equivalent ones, one 24-model DuckDB project) | 25 of 40 changes caught, **5 reported as same**, 10 no answer; 4 of 40 equivalent edits flagged, 14 no answer | Untuned (run once, 25 December 2026) | Claude |
| SQL rewrites that change behaviour, and equivalent ones (32 cases) | 16 of 16 changes found, 0 of 16 false alarms | Tuned (first run: 13 of 15, 1 of 14) | Claude |
| Documented SQL bug patterns (68 cases) | 67 of 68 caught, 3 of 59 correct rewrites flagged | Mixed (the untuned part: 38 of 39) | Claude, some from public write-ups |
| Real before/after SQL from merged dbt-utils, dbt-expectations and audit-helper commits | 22 of 23 fixes caught, 1 of 9 controls flagged | Untuned | Those projects' maintainers; labels by Claude |
| pandas and Polars changes, fresh mutations | 7 of 14 caught, 0 of 10 false alarms | Untuned (a later re-run, after changes, gave 11 of 14) | Claude |
| Library upgrades (pandas, Polars, DuckDB; 14 cases) | 6 of 8 changes caught, 0 of 6 false alarms; the other 2 reported `unverified` | Tuned (first run: 6 of 8, 0 of 6) | Claude, from upstream release notes |
| MySQL 5.7 to 8.4 (`upgrade mysql`; four sets of 10 documented breaks and 10 queries that behave the same) | 9, 5, 4 and 10 of 10 breaks caught, 0 of 40 flagged. 7 of the 10 caught in the fourth set are queries that fail on the new version; the missed ones reported no difference, `unverified` or `NEEDS_SCHEMA` | Untuned (each set run once; the first set's miss was fixed, 10 of 10 tuned) | An AI model that did not write the feature, from MySQL documentation, checked on both servers |
| PostgreSQL by image, 11-16 to 17 (`upgrade postgres --from --to`; seven sets of 10 documented breaks and 10 queries that behave the same) | 5, 7, 7, 6, 5, 6 and 9 of 10 breaks caught; 0 of 60 flagged on the first six sets and 1 of 10 on the seventh. 5 of the 9 caught in the seventh set are queries that fail on the new version. The sixth set includes release-note values (5 of 10 without them). Rerun of the first six sets and the three MySQL sets after fixes: 90 of 90 breaks caught, 3 of 90 safe queries flagged, each on `NaN`, `Infinity` or badly formed text, where the two versions do differ. With the XML values added later, one more of those safe queries is flagged: `xpath()` text of a CDATA section differs between 11 and 17 | Each set run once untuned; the rerun is tuned | An AI model that did not write the feature, checked on both servers |
| Silent upgrade breaks, both servers (30 queries that run on both versions and return something else, 15 PostgreSQL and 15 MySQL, and 30 that return the same) | 26 of 30 breaks caught (PostgreSQL 12 of 15, MySQL 14 of 15), 0 of 30 safe queries flagged. The four misses gave `unverified` | Untuned: run once, after two practice sets of 20 + 20 | One AI model wrote the cases and another labelled them; neither saw the tool's code. Run on both servers |
| Silent upgrade breaks, second set (60 new queries, same make-up; run after the check began deriving input values from column types and the query's literals) | 27 of 30 breaks caught (PostgreSQL 14 of 15, MySQL 13 of 15), 0 of 30 safe queries flagged. The three misses gave `unverified`. The practice set before it: 18 of 20, 0 of 20 | Untuned: run once | One AI model wrote the cases and another labelled them; neither saw the tool's code. Run on both servers |
| MySQL with release-note values (held, not in `main`; the third set) | 6 of 10 breaks caught (4 of 10 without them), 0 of 10 flagged | Untuned | An AI model that did not write the feature, checked on both servers |
| Fixes to failing data jobs (56 fixes, 35 wrong) | 29 of 35 wrong fixes caught, 0 of 21 correct ones rejected. A sample test caught 6 | Tuned | The tool's author |

A PASS or a `same` is evidence on generated inputs, not a proof. See [Limits](../README.md#limits).
