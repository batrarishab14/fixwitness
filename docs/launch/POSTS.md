# Launch posts (drafts, not posted)

Owner posts these; nothing here has been posted. Post only after the install line you quote works (today: install from GitHub;
`pip install fixwitness-data` only after the PyPI release exists and is checked in a clean venv; never quote `pip install fixwitness`, which is another project). Re-check every number on the day.

## Verified numbers (the only ones allowed in the posts)

> **13 Dec 2026 re-check:** the Fivetran figures (27 of 63, 11 of 32, 0 of 26, 116 releases) are committed records from 2 Dec 2026 and were NOT re-run (they need the package clones and the held-out rows). Do not post them as current measurements; use benchmark/BASELINE.md numbers instead.

| Number | Source (computed 30 Nov 2026) |
|---|---|
| 27 of 63 real bug fixes caught (43%), hand-read against release notes | study/RUN15_COMPARISON.md; benchmark/realrepo/runs/run5/bug_inspections.csv (22 matches) + 3 later catches named in RUN8/RUN9/RUN15_COMPARISON.md; all 25 are FAIL in results.csv on branch `study-results-run33` |
| 11 of 32 on the half never tuned on | study/RUN15_COMPARISON.md; benchmark/realrepo/holdout.csv |
| 0 false alarms in 26 real refactors (2 FAIL, both read as real) | results.csv on `study-results-run33` (24 PASS + 2 FAIL of 43 refactor releases); benchmark/realrepo/inspections.csv |
| 116 releases processed (28 "not checked") | results.csv on `study-results-run33` |
| Snowflake to Databricks demo: 3 vs 3 rows and 7 vs 7 total match; fixwitness FAIL, 111 valid inputs differ; correct rewrite PASS 114 of 114 | re-run 13 Dec 2026, Python 3.12, duckdb 1.5.6, sqlglot 30.8.0; examples/migration_dialect |
| pandas to Polars: 9 of 9 wrong caught, 0 of 8 correct flagged with `--profile migration` (17 migrations, author-written) | benchmark/migration/RESULTS.md |

Not allowed: claims of dbt upgrade checking on real production projects (only DuckDB, one reproduced engine difference), real Snowflake or Databricks runs (not done), any outside user count (none), the Zendesk #284
PR unless it has merged. Speed: a first-use pandas check went from 4 min 37 s to 14 s (commit 6f3b646); "about 20 s" is not in a file, do not use it.

---

## Show HN

**Title:** Show HN: fixwitness – did my SQL migration change my numbers? (row counts matched, the logic didn't)

When you move a query from Snowflake to Databricks, the usual check is row counts and totals. Those can match while the logic is wrong.
Example in the repo: an SLA report keeps Snowflake's `datediff('day', start, end)` argument order; Databricks' two-argument `datediff` is
`datediff(end, start)`. Rows: 3 vs 3. Total tickets: 7 vs 7. Every duration has flipped sign.

fixwitness runs the old and the new query on about a hundred edge-case inputs built from your sample data, compares outputs cell by cell, and
shows the smallest input that differs: FAIL, 111 valid inputs differ, `avg_days_to_resolve` 1.7 -> -1.7. The correct rewrite passes, 114 of 114.

```
pip install "fixwitness-data[duckdb,dialects] @ git+https://github.com/batrarishab14/fixwitness"
fixwitness check --before sla_snowflake.sql --after sla_databricks.sql --table tickets=tickets.csv --dialect snowflake --after-dialect databricks
```

How well does it work beyond a demo I wrote? I ran it on 116 real releases of Fivetran's public dbt packages (candidates frozen before any run):
27 of 63 real bug fixes caught (43%, each read by hand against its release note), 11 of 32 on the half I never tuned on, and 0 false alarms
in 26 real refactors. The misses I diagnosed were all cases where the package's sample data lacked the rows the bug needs.

What it is not: a proof (a PASS means no difference on generated inputs); a comparison of your existing tables (use a data-diff tool for
that); a run on real warehouses (SQL is translated to DuckDB with sqlglot, so some functions are emulated). dbt upgrade checking exists (DuckDB only, tested on one engine-version difference).
No outside users yet; reports of misses are the most useful feedback. https://github.com/batrarishab14/fixwitness

---

## r/dataengineering

**Title:** Row counts and totals matched after our "migration", the numbers didn't: a checker for rewrites, tested on 116 real dbt releases

Same demo as above (Snowflake `datediff` order vs Databricks), the command, the FAIL output, and then: 27 of 63 real bug fixes caught, 0 false
alarms in 26 refactors, 60% of the real bugs not caught, and why (no rows in the sample for the bug). State the limits (DuckDB translation, not real
warehouses; dbt-upgrade checking only on DuckDB). Link to study/RUN15_COMPARISON.md. Ask: "What do you check today when you migrate a model between
warehouses, besides counts and sums?"

---

## dbt Community Slack (only in the channel where sharing tools is allowed; read its rules first)

> Open-source tool for the "did my rewrite change my numbers" question: runs the old and new SQL on edge-case inputs built from your sample and shows
> the smallest input that differs. Demo: a Snowflake to Databricks `datediff` argument-order mistake passes row-count and total checks (3 vs 3, 7 vs 7)
> and fails here (111 valid inputs differ). On 116 real Fivetran package releases it caught 27 of 63 real bug fixes with 0 false alarms in 26 refactors.
> Not a proof, runs on DuckDB not real warehouses, dbt upgrade checks only on DuckDB. github.com/batrarishab14/fixwitness. How do you check dbt upgrades today?

---

## LinkedIn

> In the demo in the repo, a report moves from Snowflake SQL to Databricks SQL. Row count: 3 vs 3. Total tickets: 7 vs 7. Every duration had flipped sign, because
> `datediff` takes its arguments in a different order. I built fixwitness to answer "did my migration change my numbers?" by running the old and new
> code on edge-case inputs and showing the smallest input that differs. On 116 real releases of public dbt packages it caught 27 of 63 real bug fixes
> (43%) and raised no false alarm on 26 refactors. It misses bugs whose rows your sample lacks, and it runs on DuckDB, not on your warehouse.
> Open source: github.com/batrarishab14/fixwitness

---

## Demo script (60 seconds, for a screen recording)

Start in an empty directory with a venv active and the install line already run (it takes a few seconds; do it off camera).

1. (0:00) Say: "Snowflake to Databricks. The usual check is row counts and totals."
   ```
   B=https://raw.githubusercontent.com/batrarishab14/fixwitness/main/examples/migration_dialect
   for f in tickets.csv sla_snowflake.sql sla_databricks.sql sla_databricks_correct.sql reconcile.py; do curl -sSfO $B/$f; done
   python reconcile.py
   ```
   Expected:
   ```
   rows:           3 vs 3 -> match
   total tickets:  7 vs 7 -> match
   old: [('high', 3, 2, 1.7), ('low', 2, 1, 3.5), ('medium', 2, 1, 2.5)]
   new: [('high', 3, 3, -1.7), ('low', 2, 2, -3.5), ('medium', 2, 2, -2.5)]
   ```
2. (0:20) "Same data, the new query has the wrong `datediff` order." Run (about 26 s on the test machine; cut or speed up the wait):
   ```
   fixwitness check --before sla_snowflake.sql --after sla_databricks.sql --table tickets=tickets.csv --dialect snowflake --after-dialect databricks
   ```
   Expected first lines: `## fixwitness: FAIL`, `The fix changes output on 107 valid inputs.`, `For example: On the sample as given, within_sla for 'high' changes from 2 to 3 (and 5 more cells).`; then `row 1, avg_days_to_resolve: '1.7' -> '-1.7'`. Exit code 1 (`echo $?`).
3. (0:45) The fixed rewrite:
   ```
   fixwitness check --before sla_snowflake.sql --after sla_databricks_correct.sql --table tickets=tickets.csv --dialect snowflake --after-dialect databricks
   ```
   Expected: `## fixwitness: PASS, confidence 90/100 (HIGH)` and `PASS: 110 of 110 comparable valid inputs give the same output`. Exit code 0.
4. (0:55) End on the "What it is not" box in the README. Do not show or claim a dbt upgrade check.

---

## Say this plainly in every post (from the benchmarks, benchmark/mutation/RESULTS.md and benchmark/dialects/RESULTS.md)
- It reports FAIL on 60 of 68 injected mistakes (3 more only as REVIEW; plain sample test: 50; row-count-and-sums: 47) and FAIL on 1 of 22
  correct rewrites (9 more as REVIEW: they differ only on NULL, repeated-key or case edge cases the data does not contain). Read every REVIEW.
- When your sample already contains the rows that trigger the bug, running the sample once is as good (dialect benchmark: 15 of 19 vs 14 of 19, re-run on sqlglot 30.8.0 / duckdb 1.5.6 on 7 Dec 2026).
