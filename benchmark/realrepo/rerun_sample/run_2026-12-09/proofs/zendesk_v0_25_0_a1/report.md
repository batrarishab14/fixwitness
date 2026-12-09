## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('next_reply_time', 'not set'), so identical output proves nothing about it; add rows that have it |

Not checked: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md` (documentation); `.gitignore` (not code); `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**Not exercisable with this data: no input reaches what the change touched ('next_reply_time', 'not set'), so identical output proves nothing about it; add rows that have it.**

Reason code: `NOT_EXERCISABLE`

Coverage: not exercisable with this data: no input reaches what the change touched ('next_reply_time', 'not set'), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `886586b26ff9` (original) vs working tree (fix); changed: `.github/PULL_REQUEST_TEMPLATE/maintainer_pull_request_template.md`, `.github/workflows/auto-release.yml`, `.github/workflows/generate-docs.yml`, `.gitignore`, `CHANGELOG.md` and 14 more. dbt project: changed `int_zendesk__agent_work_time_business_hours`, `int_zendesk__reply_time_business_hours`, `int_zendesk__requester_wait_time_business_hours`, `zendesk__sla_policies`, `zendesk__ticket_metrics`; compared `zendesk__sla_policies`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`; SQL on warehouse; tables `organization_tag_data` (organization_tag_data.csv), `schedule_data` (schedule_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `ticket_data` (ticket_data.csv), `user_data` (user_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `group_data` (group_data.csv), `domain_name_data` (domain_name_data.csv), `user_tag_data` (user_tag_data.csv), `time_zone_data` (time_zone_data.csv), `organization_data` (organization_data.csv), `brand_data_postgres` (brand_data_postgres.csv)

| Check | Result |
|---|---|
| Data unchanged | PASS: 306 of 306 comparable valid inputs give the same output |
| Not comparable | 6 valid inputs made the original fail too |
| Needs review | 0 of 8 inputs in review categories () differ |

- Note: ignored column(s) zendesk__ticket_metrics.assignee_last_login_age_minutes, zendesk__ticket_metrics.requester_last_login_age_minutes: they change between two runs of the original on the same input
- Note: 6 valid inputs could not be compared because the original failed on them

**Schema and config changes (read from the manifests, no data):**

- `int_zendesk__agent_work_time_business_hours` reaches: `zendesk__sla_policies`
- `int_zendesk__reply_time_business_hours` reaches: `int_zendesk__reply_time_combined`, `zendesk__sla_policies`
- `int_zendesk__requester_wait_time_business_hours` reaches: `zendesk__sla_policies`
- `int_zendesk__ticket_first_reply_time_business` reaches: `zendesk__ticket_metrics`, `zendesk__ticket_summary`
- `int_zendesk__ticket_first_resolution_time_business` reaches: `zendesk__ticket_metrics`, `zendesk__ticket_summary`
- `int_zendesk__ticket_full_resolution_time_business` reaches: `zendesk__ticket_metrics`, `zendesk__ticket_summary`
- `int_zendesk__ticket_work_time_business` reaches: `zendesk__ticket_metrics`, `zendesk__ticket_summary`
- `zendesk__ticket_metrics` reaches: `zendesk__ticket_summary`
- affected but not compared by the data run: `int_zendesk__agent_work_time_business_hours`, `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_combined`, `int_zendesk__requester_wait_time_business_hours`, `int_zendesk__ticket_first_reply_time_business`, `int_zendesk__ticket_first_resolution_time_business`, `int_zendesk__ticket_full_resolution_time_business`, `int_zendesk__ticket_work_time_business`

_Not checked: columns not known (select * and no declared columns), so column changes cannot be seen in: int_zendesk__agent_work_time_business_hours, int_zendesk__reply_time_business_hours, int_zendesk__reply_time_combined, int_zendesk__requester_wait_time_business_hours, int_zendesk__ticket_first_reply_time_business, int_zendesk__ticket_first_resolution_time_business, int_zendesk__ticket_full_resolution_time_business, int_zendesk__ticket_work_time_business; dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

Proof ID `d4b42a3e0ed30d5c` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/zendesk_v0_25_0_a1/out/integration_tests_dbt_project/proof.json`
