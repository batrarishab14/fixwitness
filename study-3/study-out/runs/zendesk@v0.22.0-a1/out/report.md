## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('native_messaging'), so identical output proves nothing about it; add rows that have it |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `.gitignore` (not code); `CHANGELOG.md` (documentation); `LICENSE` (not code); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


**Not exercisable with this data: no input reaches what the change touched ('native_messaging'), so identical output proves nothing about it; add rows that have it.**

Reason code: `NOT_EXERCISABLE`

Coverage: not exercisable with this data: no input reaches what the change touched ('native_messaging'), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `95bf3846d16e` (original) vs working tree (fix); changed: `.buildkite/scripts/run_models.sh`, `.gitignore`, `.quickstart/quickstart.yml`, `CHANGELOG.md`, `LICENSE` and 12 more. dbt project: changed `int_zendesk__updates`, `zendesk__ticket_metrics`; compared `zendesk__sla_policies`, `zendesk__ticket_enriched`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`; SQL on warehouse; tables `brand_data_postgres` (brand_data_postgres.csv), `daylight_time_data` (daylight_time_data.csv), `time_zone_data` (time_zone_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_data` (schedule_data.csv), `group_data` (group_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `ticket_data` (ticket_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `user_tag_data` (user_tag_data.csv), `domain_name_data` (domain_name_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `organization_tag_data` (organization_tag_data.csv), `organization_data` (organization_data.csv), `user_data` (user_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `ticket_comment_data` (ticket_comment_data.csv)

| Check | Result |
|---|---|
| Data unchanged | PASS: 222 of 222 comparable valid inputs give the same output |
| Not comparable | 2 valid inputs made the original fail too |
| Needs review | 0 of 10 inputs in review categories () differ |

- Note: 2 valid inputs could not be compared because the original failed on them
- Note: 79 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 000, 001, 002, 003, 012, 013, 014, 015)

Proof ID `422692deef14eb12` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@v0.22.0-a1/out/integration_tests_dbt_project/proof.json`
