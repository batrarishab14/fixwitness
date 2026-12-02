## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "status" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "status" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

Reason code: `NO_COMPARABLE_INPUT`

`integration_tests`: commit `0baeb69a6aa5` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 79 more. dbt project: changed `stg_zendesk__audit_log`, `stg_zendesk__audit_log_tmp`, `stg_zendesk__brand`, `stg_zendesk__brand_tmp`, `stg_zendesk__daylight_time`, `stg_zendesk__daylight_time_tmp`, `stg_zendesk__domain_name`, `stg_zendesk__domain_name_tmp`, `stg_zendesk__group`, `stg_zendesk__group_tmp`, `stg_zendesk__organization`, `stg_zendesk__organization_tag`, `stg_zendesk__organization_tag_tmp`, `stg_zendesk__organization_tmp`, `stg_zendesk__schedule`, `stg_zendesk__schedule_holiday`, `stg_zendesk__schedule_holiday_tmp`, `stg_zendesk__schedule_tmp`, `stg_zendesk__sla_policy_metric_history`, `stg_zendesk__sla_policy_metric_history_tmp`, `stg_zendesk__ticket`, `stg_zendesk__ticket_chat`, `stg_zendesk__ticket_chat_event`, `stg_zendesk__ticket_chat_event_tmp`, `stg_zendesk__ticket_chat_tmp`, `stg_zendesk__ticket_comment`, `stg_zendesk__ticket_comment_tmp`, `stg_zendesk__ticket_field_history`, `stg_zendesk__ticket_field_history_tmp`, `stg_zendesk__ticket_form_history`, `stg_zendesk__ticket_form_history_tmp`, `stg_zendesk__ticket_schedule`, `stg_zendesk__ticket_schedule_tmp`, `stg_zendesk__ticket_sla_policy`, `stg_zendesk__ticket_sla_policy_tmp`, `stg_zendesk__ticket_tag`, `stg_zendesk__ticket_tag_tmp`, `stg_zendesk__ticket_tmp`, `stg_zendesk__time_zone`, `stg_zendesk__time_zone_tmp`, `stg_zendesk__user`, `stg_zendesk__user_tag`, `stg_zendesk__user_tag_tmp`, `stg_zendesk__user_tmp`; compared `zendesk__document`, `zendesk__sla_policies`, `zendesk__ticket_backlog`, `zendesk__ticket_enriched`, `zendesk__ticket_field_history`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`; SQL on warehouse; tables `time_zone_data` (time_zone_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `organization_tag_data` (organization_tag_data.csv), `domain_name_data` (domain_name_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `organization_data` (organization_data.csv), `user_tag_data` (user_tag_data.csv), `schedule_data` (schedule_data.csv), `ticket_sla_policy_data` (ticket_sla_policy_data.csv), `sla_policy_metric_history_data` (sla_policy_metric_history_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_data` (ticket_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `audit_log_data` (audit_log_data.csv), `ticket_chat_event_data` (ticket_chat_event_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `brand_data_postgres` (brand_data_postgres.csv), `ticket_chat_data` (ticket_chat_data.csv), `group_data` (group_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `user_data` (user_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 296 valid inputs made the original fail too |
| Needs review | 0 of 12 inputs in review categories () differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: UndefinedColumn: column "status" does not exist
LINE 23:         ,status
                  ^
- Note: 296 valid inputs could not be compared because the original failed on them

Proof ID `b8c9f717eaace532` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@v1.7.0/out/integration_tests_dbt_project/proof.json`
