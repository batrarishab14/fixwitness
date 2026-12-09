## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "count_visitors_guideSeen" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "count_visitors_guideSeen" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

Reason code: `NO_COMPARABLE_INPUT`

`integration_tests`: commit `4c68e8e9d1c8` (original) vs working tree (fix); changed: `.changes/1.4.2.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 5 more. dbt project: changed `int_pendo__calendar_spine`, `int_pendo__guide_alltime_metrics`, `int_pendo__guide_daily_metrics`; compared `pendo__account_daily_metrics`, `pendo__feature_daily_metrics`, `pendo__guide`, `pendo__guide_daily_metrics`, `pendo__page_daily_metrics`, `pendo__visitor_daily_metrics`; SQL on warehouse; tables `application_history` (application_history.csv), `feature_event` (feature_event.csv), `account_history` (account_history.csv), `page_rule_history` (page_rule_history.csv), `feature_history` (feature_history.csv), `user` (user.csv), `guide_event` (guide_event.csv), `guide_history` (guide_history.csv), `event` (event.csv), `guide_step_history` (guide_step_history.csv), `page_history` (page_history.csv), `group_data` (group_data.csv), `visitor_history` (visitor_history.csv), `page_event` (page_event.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 299 valid inputs made the original fail too |
| Needs review | 0 of 2 inputs in review categories () differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: UndefinedColumn: column "count_visitors_guideSeen" does not exist
LINE 24:   "count_visitors_guideSeen"
           ^
- Note: 299 valid inputs could not be compared because the original failed on them

**Schema and config changes (read from the manifests, no data):**

- `int_pendo__calendar_spine` reaches: `pendo__account_daily_metrics`, `pendo__feature_daily_metrics`, `pendo__guide_daily_metrics`, `pendo__page_daily_metrics`, `pendo__visitor_daily_metrics`
- `int_pendo__guide_alltime_metrics` reaches: `pendo__guide`, `pendo__guide_daily_metrics`
- `int_pendo__guide_daily_metrics` reaches: `pendo__guide_daily_metrics`
- affected but not compared by the data run: `int_pendo__calendar_spine`, `int_pendo__guide_alltime_metrics`, `int_pendo__guide_daily_metrics`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_pendo__calendar_spine, int_pendo__guide_alltime_metrics, int_pendo__guide_daily_metrics; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

Proof ID `12c32c0b8cd53085` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/pendo_v1_4_2/out/integration_tests_dbt_project/proof.json`
