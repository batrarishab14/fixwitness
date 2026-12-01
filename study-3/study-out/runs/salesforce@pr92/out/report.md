## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `sf_opportunity_data` row has an empty `is_deleted`, in `salesforce__opportunity_enhanced`, `days_since_created` for '2019-04-04T18:47:01' changes from -2905 to 2905. |

---

### `integration_tests (dbt project)`


**The fix changes output on 3 valid inputs.**

For example: If a `sf_opportunity_data` row has an empty `is_deleted`, in `salesforce__opportunity_enhanced`, `days_since_created` for '2019-04-04T18:47:01' changes from -2905 to 2905.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@pr92/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `2e99cce10766` (original) vs working tree (fix); changed: `models/salesforce/intermediate/int_salesforce__opportunity_aggregation_by_owner.sql`, `models/salesforce/salesforce__manager_performance.sql`, `models/salesforce/salesforce__owner_performance.sql`, `models/salesforce/salesforce__sales_snapshot.sql`, `models/salesforce/staging/stg_salesforce__opportunity.sql`. dbt project: changed `int_salesforce__opportunity_aggregation_by_owner`, `salesforce__manager_performance`, `salesforce__owner_performance`, `salesforce__sales_snapshot`, `stg_salesforce__opportunity`; compared `salesforce__campaign_performance`, `salesforce__daily_activity`, `salesforce__manager_performance`, `salesforce__opportunity_enhanced`, `salesforce__owner_performance`, `salesforce__sales_snapshot`; SQL on warehouse; tables `sf_campaign_data` (sf_campaign_data.csv), `sf_task_data` (sf_task_data.csv), `sf_user_data` (sf_user_data.csv), `sf_opportunity_data` (sf_opportunity_data.csv), `sf_record_type_data` (sf_record_type_data.csv), `sf_campaign_member_data` (sf_campaign_member_data.csv), `sf_event_data` (sf_event_data.csv), `sf_lead_data` (sf_lead_data.csv), `sf_account_data` (sf_account_data.csv), `sf_user_role_data` (sf_user_role_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 305 of 308 comparable valid inputs give the same output |

**What could go wrong:**

- **Numbers change.** If a `sf_opportunity_data` row has an empty `is_deleted`, in `salesforce__opportunity_enhanced`, `days_since_created` for '2019-04-04T18:47:01' changes from -2905 to 2905.
  - case 178: `empty` input '' in `sf_opportunity_data.is_deleted` (changed); input shrunk to the rows that show it
  - salesforce__opportunity_enhanced: row 1, days_since_created: '-2905' -> '2905'
  - the same change on 1 more input(s): case 235 (false)
- **Numbers change.** If every `is_deleted` in `sf_opportunity_data` is empty (NULL), in `salesforce__opportunity_enhanced`, `days_since_created` for '2018-12-18T18:20:30.829000' changes from -2913 to 2913 (and 1 more cell).
  - case 223: `null-column` input '<all NULL>' in `sf_opportunity_data.is_deleted` (changed); input shrunk to the rows that show it
  - salesforce__opportunity_enhanced: row 1, days_since_created: '-2913' -> '2913'
  - salesforce__opportunity_enhanced: row 1, days_to_close: '-8' -> '8'

Proof ID `ec4d8d9b13890f06` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@pr92/out/integration_tests_dbt_project/proof.json`
