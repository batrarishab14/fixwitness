## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If `field_name` is 'periodic_update_time', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs. |

Not checked: `CHANGELOG.md` (documentation); `DECISIONLOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 4 valid inputs.**

For example: If `field_name` is 'periodic_update_time', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@pr294/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `c5f2cfa03a16` (original) vs working tree (fix); changed: `.changes/1.11.0-a1.yml`, `CHANGELOG.md`, `DECISIONLOG.md`, `README.md`, `dbt_project.yml` and 9 more. dbt project: changed `int_zendesk__reply_time_business_hours`, `int_zendesk__reply_time_calendar_hours`, `int_zendesk__sla_policy_applied`, `zendesk__sla_policies`; compared `zendesk__sla_policies`; SQL on warehouse; tables `time_zone_data` (time_zone_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `user_tag_data` (user_tag_data.csv), `schedule_data` (schedule_data.csv), `ticket_sla_policy_data` (ticket_sla_policy_data.csv), `sla_policy_metric_history_data` (sla_policy_metric_history_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_data` (ticket_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `brand_data_postgres` (brand_data_postgres.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `user_data` (user_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 303 of 307 comparable valid inputs give the same output |
| Not comparable | 2 valid inputs made the original fail too |
| Needs review | 0 of 8 inputs in review categories () differ |

- Note: 2 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **The job fails.** If `field_name` is 'periodic_update_time', the fix fails (fixwitness.sqlrun: query failed: InvalidTextRepresentation: invalid input syntax for type json) while the original runs.
  - case 301: `precondition` input 'periodic_update_time' in `ticket_field_history_data.field_name` (after-failed); input shrunk to the rows that show it
  - CONTEXT:  JSON data, line 1: open
  - the same change on 3 more input(s): case 302 (periodic_update_time), case 307 (periodic_update_time), case 308 (periodic_update_time)

Proof ID `19bb3a27770d70c3` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@pr294/out/integration_tests_dbt_project/proof.json`
