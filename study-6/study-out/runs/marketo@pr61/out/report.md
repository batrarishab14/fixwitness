## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

`integration_tests`: commit `4473d382e34f` (original) vs working tree (fix); changed: `models/marketo__email_sends.sql`. dbt project: changed `marketo__email_sends`; compared `marketo__campaigns`, `marketo__email_sends`, `marketo__email_templates`, `marketo__leads`, `marketo__programs`; SQL on warehouse; tables `marketo_lead_data` (marketo_lead_data.csv), `marketo_activity_open_email_data` (marketo_activity_open_email_data.csv), `marketo_activity_email_delivered_data` (marketo_activity_email_delivered_data.csv), `marketo_activity_delete_lead_data` (marketo_activity_delete_lead_data.csv), `marketo_activity_merge_leads_data` (marketo_activity_merge_leads_data.csv), `marketo_program_data` (marketo_program_data.csv), `marketo_campaign_data` (marketo_campaign_data.csv), `marketo_email_template_history_data` (marketo_email_template_history_data.csv), `marketo_activity_send_email_data` (marketo_activity_send_email_data.csv), `marketo_activity_click_email_data` (marketo_activity_click_email_data.csv), `marketo_activity_unsubscribe_email_data` (marketo_activity_unsubscribe_email_data.csv), `marketo_activity_email_bounced_data` (marketo_activity_email_bounced_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 286 valid inputs made the original fail too |
| Needs review | 0 of 14 inputs in review categories (inputs that break your dbt tests (stg_marketo__activity_click_email: not_null(activity_id); stg_marketo__activity_email_bounced: not_null(activity_id); stg_marketo__activity_email_delivered: not_null(activity_id); stg_marketo__activity_open_email: not_null(activity_id))) differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once
- Note: 286 valid inputs could not be compared because the original failed on them

Proof ID `f5127a57acc45651` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/marketo@pr61/out/integration_tests_dbt_project/proof.json`
