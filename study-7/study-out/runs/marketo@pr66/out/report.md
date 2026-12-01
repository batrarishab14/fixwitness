## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

`integration_tests`: commit `9f51e90c8c3b` (original) vs working tree (fix); changed: `.changes/1.4.3.yml`, `dbt_project.yml`, `integration_tests/dbt_project.yml`, `macros/marketo_union_relations.sql`, `models/intermediate/int_marketo__lead.sql` and 2 more. dbt project: changed `int_marketo__lead`; compared `marketo__lead_history`, `marketo__leads`; SQL on warehouse; tables `marketo_lead_data` (marketo_lead_data.csv), `marketo_activity_open_email_data` (marketo_activity_open_email_data.csv), `marketo_activity_email_delivered_data` (marketo_activity_email_delivered_data.csv), `marketo_activity_change_data_value_data` (marketo_activity_change_data_value_data.csv), `marketo_activity_delete_lead_data` (marketo_activity_delete_lead_data.csv), `marketo_activity_merge_leads_data` (marketo_activity_merge_leads_data.csv), `marketo_campaign_data` (marketo_campaign_data.csv), `marketo_email_template_history_data` (marketo_email_template_history_data.csv), `marketo_activity_send_email_data` (marketo_activity_send_email_data.csv), `marketo_activity_click_email_data` (marketo_activity_click_email_data.csv), `marketo_activity_unsubscribe_email_data` (marketo_activity_unsubscribe_email_data.csv), `marketo_activity_email_bounced_data` (marketo_activity_email_bounced_data.csv), `marketo_lead_describe_data` (marketo_lead_describe_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 293 valid inputs made the original fail too |
| Needs review | 0 of 8 inputs in review categories () differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: DuplicateColumn: column "email" specified more than once
- Note: 293 valid inputs could not be compared because the original failed on them

Proof ID `8362f54ee646ca3b` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/marketo@pr66/out/integration_tests_dbt_project/proof.json`
