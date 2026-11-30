## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `sf_task_data` row has an empty `referral_account_c`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 303 valid inputs.**

For example: If a `sf_task_data` row has an empty `referral_account_c`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@v1.1.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `bd8821490201` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `docs/run_results.json` and 2 more. dbt project: changed `int_salesforce__date_spine`; compared `salesforce__daily_activity`; SQL on warehouse; tables `sf_task_data` (sf_task_data.csv), `sf_opportunity_data` (sf_opportunity_data.csv), `sf_event_data` (sf_event_data.csv), `sf_lead_data` (sf_lead_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 303 comparable valid inputs give the same output |

**What could go wrong:**

- **Rows added or lost.** If a `sf_task_data` row has an empty `referral_account_c`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 000: `empty` input '' in `sf_task_data.referral_account_c` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If `referral_account_c` repeats the value of another row (''), in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 001: `duplicate` input '' in `sf_task_data.referral_account_c` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If a `sf_task_data` row has an empty `who_id`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 002: `empty` input '' in `sf_task_data.who_id` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If `who_id` repeats the value of another row ('0031G00001S3ckZQAR'), in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 003: `duplicate` input '0031G00001S3ckZQAR' in `sf_task_data.who_id` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If two `sf_task_data` rows of the same group have `who_id` = '0031G00001S3JniQAF' and '0031G00001S3JniQAF ', in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 004: `pairs` input '0031G00001S3JniQAF | 0031G00001S3JniQAF ' in `sf_task_data.who_id` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If a `sf_task_data` row has an empty `call_disposition`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 005: `empty` input '' in `sf_task_data.call_disposition` (changed); input shrunk to the rows that show it
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If `call_disposition` repeats the value of another row (''), in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 006: `duplicate` input '' in `sf_task_data.call_disposition` (changed)
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'
- **Rows added or lost.** If a `sf_task_data` row has an empty `recurrence_day_of_month`, in `salesforce__daily_activity`, the output has 2577 rows instead of 32; a new row for '2019-11-11T00:00:00' appears.
  - case 007: `empty` input '' in `sf_task_data.recurrence_day_of_month` (changed)
  - salesforce__daily_activity: row count: 32 -> 2577
  - salesforce__daily_activity: row 1, date_day: '2026-10-30T00:00:00' -> '2019-11-11T00:00:00'

Proof ID `9a058c1c0727eb8c` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@v1.1.1/out/integration_tests_dbt_project/proof.json`
