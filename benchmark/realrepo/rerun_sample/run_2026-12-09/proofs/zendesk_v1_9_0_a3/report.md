## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | no valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "assignee_id" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**No valid input could be compared (the original failed on all of them: fixwitness.sqlrun: query failed: UndefinedColumn: column "assignee_id" does not exist); SQL written for a warehouse needs --dialect NAME (snowflake, bigquery, ...) and sqlglot.**

Reason code: `NO_COMPARABLE_INPUT`

`integration_tests`: commit `b9630a4f1090` (original) vs working tree (fix); changed: `.quickstart/quickstart.yml`, `CHANGELOG.md`, `DECISIONLOG.md`, `README.md`, `dbt_project.yml` and 12 more. dbt project: changed `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_combined`, `int_zendesk__sla_policy_applied`, `stg_zendesk__ticket_tmp`, `zendesk__sla_policies`; compared `zendesk__sla_policies`, `zendesk__ticket_backlog`, `zendesk__ticket_enriched`, `zendesk__ticket_field_history`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`; SQL on warehouse; tables `organization_tag_data` (organization_tag_data.csv), `schedule_data` (schedule_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `ticket_data` (ticket_data.csv), `user_data` (user_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `sla_policy_metric_history_data` (sla_policy_metric_history_data.csv), `ticket_custom_field_data` (ticket_custom_field_data.csv), `group_data` (group_data.csv), `domain_name_data` (domain_name_data.csv), `user_tag_data` (user_tag_data.csv), `ticket_sla_policy_data` (ticket_sla_policy_data.csv), `time_zone_data` (time_zone_data.csv), `organization_data` (organization_data.csv), `brand_data_postgres` (brand_data_postgres.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 0 comparable valid inputs give the same output |
| Not comparable | 305 valid inputs made the original fail too |
| Needs review | 0 of 6 inputs in review categories () differ |

- Note: the original failed on the sample itself: fixwitness.sqlrun: query failed: UndefinedColumn: column "assignee_id" does not exist
LINE 23:         ,assignee_id
                  ^
- Note: 305 valid inputs could not be compared because the original failed on them

**Schema and config changes (read from the manifests, no data):**

- [medium] `ticket_chat_event_data`: seed changed - seed file contents changed: every model reading it gets different data
- [medium] `ticket_comment_data`: seed changed - seed file contents changed: every model reading it gets different data
- [medium] `ticket_data`: seed changed - seed file contents changed: every model reading it gets different data
- [medium] `ticket_field_history_data`: seed changed - seed file contents changed: every model reading it gets different data
- `int_zendesk__commenter_reply_at` reaches: `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_combined`, `zendesk__sla_policies`
- `int_zendesk__reply_time_business_hours` reaches: `int_zendesk__reply_time_combined`, `zendesk__sla_policies`
- `int_zendesk__reply_time_combined` reaches: `zendesk__sla_policies`
- `int_zendesk__sla_policy_applied` reaches: `int_zendesk__agent_work_time_business_hours`, `int_zendesk__agent_work_time_calendar_hours`, `int_zendesk__agent_work_time_filtered_statuses`, `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_calendar_hours`, `int_zendesk__reply_time_combined`, `int_zendesk__requester_wait_time_business_hours`, `int_zendesk__requester_wait_time_calendar_hours`, `int_zendesk__requester_wait_time_filtered_statuses`, `zendesk__sla_policies`
- `stg_zendesk__ticket_tmp` reaches: `int_zendesk__agent_work_time_business_hours`, `int_zendesk__agent_work_time_calendar_hours`, `int_zendesk__agent_work_time_filtered_statuses`, `int_zendesk__assignee_updates`, `int_zendesk__calendar_spine`, `int_zendesk__comment_metrics`, `int_zendesk__commenter_reply_at`, `int_zendesk__comments_enriched`, `int_zendesk__field_calendar_spine`, `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_calendar_hours`, `int_zendesk__reply_time_combined`, `int_zendesk__requester_updates`, `int_zendesk__requester_wait_time_business_hours`, `int_zendesk__requester_wait_time_calendar_hours`, `int_zendesk__requester_wait_time_filtered_statuses`, `int_zendesk__sla_policy_applied`, `int_zendesk__ticket_aggregates`, `int_zendesk__ticket_first_reply_time_business`, `int_zendesk__ticket_historical_assignee`, `int_zendesk__ticket_historical_group`, `int_zendesk__ticket_historical_satisfaction`, `int_zendesk__ticket_historical_status`, `int_zendesk__ticket_reply_times`, `int_zendesk__ticket_reply_times_calendar`, `int_zendesk__ticket_resolution_time_business_combined`, `int_zendesk__ticket_resolution_times_calendar`, `int_zendesk__ticket_schedules`, `int_zendesk__ticket_work_time_business`, `int_zendesk__ticket_work_time_calendar`, `int_zendesk__updates`, `stg_zendesk__ticket`, `zendesk__sla_policies`, `zendesk__ticket_backlog`, `zendesk__ticket_enriched`, `zendesk__ticket_field_history`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`
- affected but not compared by the data run: `int_zendesk__agent_work_time_business_hours`, `int_zendesk__agent_work_time_calendar_hours`, `int_zendesk__agent_work_time_filtered_statuses`, `int_zendesk__assignee_updates`, `int_zendesk__calendar_spine`, `int_zendesk__comment_metrics`, `int_zendesk__commenter_reply_at`, `int_zendesk__comments_enriched`, `int_zendesk__field_calendar_spine`, `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_calendar_hours`, `int_zendesk__reply_time_combined`, `int_zendesk__requester_updates`, `int_zendesk__requester_wait_time_business_hours`, `int_zendesk__requester_wait_time_calendar_hours`, `int_zendesk__requester_wait_time_filtered_statuses`, `int_zendesk__sla_policy_applied`, `int_zendesk__ticket_aggregates`, `int_zendesk__ticket_first_reply_time_business`, `int_zendesk__ticket_historical_assignee`, `int_zendesk__ticket_historical_group`, `int_zendesk__ticket_historical_satisfaction`, `int_zendesk__ticket_historical_status`, `int_zendesk__ticket_reply_times`, `int_zendesk__ticket_reply_times_calendar`, `int_zendesk__ticket_resolution_time_business_combined`, `int_zendesk__ticket_resolution_times_calendar`, `int_zendesk__ticket_schedules`, `int_zendesk__ticket_work_time_business`, `int_zendesk__ticket_work_time_calendar`, `int_zendesk__updates`, `stg_zendesk__ticket`, `stg_zendesk__ticket_tmp`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_zendesk__agent_work_time_business_hours, int_zendesk__agent_work_time_calendar_hours, int_zendesk__agent_work_time_filtered_statuses, int_zendesk__assignee_updates, int_zendesk__calendar_spine, int_zendesk__comment_metrics, int_zendesk__commenter_reply_at, int_zendesk__comments_enriched, int_zendesk__field_calendar_spine, int_zendesk__reply_time_business_hours, int_zendesk__reply_time_calendar_hours, int_zendesk__reply_time_combined, int_zendesk__requester_updates, int_zendesk__requester_wait_time_business_hours, int_zendesk__requester_wait_time_calendar_hours, int_zendesk__requester_wait_time_filtered_statuses, int_zendesk__sla_policy_applied, int_zendesk__ticket_aggregates, int_zendesk__ticket_first_reply_time_business, int_zendesk__ticket_historical_assignee, int_zendesk__ticket_historical_group, int_zendesk__ticket_historical_satisfaction, int_zendesk__ticket_historical_status, int_zendesk__ticket_reply_times, int_zendesk__ticket_reply_times_calendar, int_zendesk__ticket_resolution_time_business_combined, int_zendesk__ticket_resolution_times_calendar, int_zendesk__ticket_schedules, int_zendesk__ticket_work_time_business, int_zendesk__ticket_work_time_calendar, int_zendesk__updates, stg_zendesk__ticket_tmp; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

Proof ID `568d8a6c65cd63b7` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/zendesk_v1_9_0_a3/out/integration_tests_dbt_project/proof.json`
