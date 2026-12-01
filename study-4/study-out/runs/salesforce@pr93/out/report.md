## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "AccountNumber" does not exist) while the original runs. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 261 valid inputs.**

For example: If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "AccountNumber" does not exist) while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@pr93/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `2e99cce10766` (original) vs working tree (fix); changed: `.changes/2.5.0-a1.yml`, `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json` and 41 more. dbt project: changed `salesforce__account_daily_history`, `salesforce__campaign_daily_history`, `salesforce__contact_daily_history`, `salesforce__opportunity_daily_history`, `stg_salesforce__account`, `stg_salesforce__campaign`, `stg_salesforce__campaign_member`, `stg_salesforce__contact`, `stg_salesforce__event`, `stg_salesforce__lead`, `stg_salesforce__opportunity`, `stg_salesforce__opportunity_line_item`, `stg_salesforce__order`, `stg_salesforce__product_2`, `stg_salesforce__record_type`, `stg_salesforce__task`, `stg_salesforce__user`, `stg_salesforce__user_role`; compared `salesforce__account_daily_history`, `salesforce__campaign_daily_history`, `salesforce__campaign_performance`, `salesforce__contact_daily_history`, `salesforce__contact_enhanced`, `salesforce__daily_activity`, `salesforce__manager_performance`, `salesforce__opportunity_daily_history`, `salesforce__opportunity_enhanced`, `salesforce__opportunity_line_item_enhanced`, `salesforce__owner_performance`, `salesforce__sales_snapshot`, `stg_salesforce__order`; SQL on warehouse; tables `sf_product_2_data` (sf_product_2_data.csv), `sf_campaign_member_data` (sf_campaign_member_data.csv), `sf_account_data` (sf_account_data.csv), `sf_opportunity_data` (sf_opportunity_data.csv), `sf_lead_data` (sf_lead_data.csv), `sf_campaign_history_data` (sf_campaign_history_data.csv), `sf_record_type_data` (sf_record_type_data.csv), `sf_user_role_data` (sf_user_role_data.csv), `sf_task_data` (sf_task_data.csv), `sf_event_data` (sf_event_data.csv), `sf_user_data` (sf_user_data.csv), `sf_contact_data` (sf_contact_data.csv), `sf_account_history_data` (sf_account_history_data.csv), `sf_opportunity_line_item_data` (sf_opportunity_line_item_data.csv), `sf_campaign_data` (sf_campaign_data.csv), `sf_order_data` (sf_order_data.csv), `sf_contact_history_data` (sf_contact_history_data.csv), `sf_opportunity_history_data` (sf_opportunity_history_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 261 comparable valid inputs give the same output |
| Needs review | 47 of 47 inputs in review categories () differ |

**What could go wrong:**

- **The job fails.** If the file is tables as given, the fix fails (fixwitness.sqlrun: query failed: UndefinedColumn: column "AccountNumber" does not exist) while the original runs.
  - case 000: `file-structure` input '<tables as given>' (after-failed)
  - HINT:  Perhaps you meant to reference the column "sf_account_data.account_number".
  - the same change on 7 more input(s): case 001 (TRUE), case 003 (0), case 004 (no detail), case 005 (2019-11-11 17:23:34), case 007 (no detail), ...

Proof ID `7e156ead88e7ec4c` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/salesforce@pr93/out/integration_tests_dbt_project/proof.json`
