## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `sf_opportunity_data` row has an empty `_fivetran_synced`, in `salesforce__daily_activity`, the output has 2579 rows instead of 31; a new row for '2019-11-11T00:00:00' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 303 valid inputs.**

For example: If a `sf_opportunity_data` row has an empty `_fivetran_synced`, in `salesforce__daily_activity`, the output has 2579 rows instead of 31; a new row for '2019-11-11T00:00:00' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@v1.1.1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `bd8821490201` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `docs/run_results.json` and 2 more. dbt project: changed `int_salesforce__date_spine`; compared `salesforce__daily_activity`; SQL on warehouse; tables `sf_opportunity_data` (sf_opportunity_data.csv), `sf_lead_data` (sf_lead_data.csv), `sf_task_data` (sf_task_data.csv), `sf_event_data` (sf_event_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 303 comparable valid inputs give the same output |

**What could go wrong:**

- **Rows added or lost.** If a `sf_opportunity_data` row has an empty `_fivetran_synced`, in `salesforce__daily_activity`, the output has 2579 rows instead of 31; a new row for '2019-11-11T00:00:00' appears.
  - case 000: `empty` input '' in `sf_opportunity_data._fivetran_synced` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 31 -> 2579
  - salesforce__daily_activity: row 1, date_day: '2026-11-02T00:00:00' -> '2019-11-11T00:00:00'
  - the same change on 7 more input(s): case 001 (2019-04-04 18:47:01), case 002 (2019-04-04 18:47:01 / 2019-04-04 18:4...), case 003 (no detail), case 004 (9CcfAt8qtZvCTwFvwOFLcg==), case 005 (wfQo3+JVfsNIdcz/mUkZkA== / WFQO3+JVFS...), ...

Proof ID `2a9db56104791604` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@v1.1.1/out/integration_tests_dbt_project/proof.json`
