## fixwitness: INCONCLUSIVE (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | INCONCLUSIVE | not exercisable with this data: no input reaches what the change touched ('chat', 'comment - chat', 'native_messaging'), so identical output proves nothing about it; add rows that have it |

Not checked: `.buildkite/scripts/run_models.sh` (CI configuration); `.gitignore` (not code); `CHANGELOG.md` (documentation); `LICENSE` (not code); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `integration_tests/requirements.txt` (not code)

---

### `integration_tests (dbt project)`


`integration_tests`: commit `95bf3846d16e` (original) vs working tree (fix); changed: `.buildkite/scripts/run_models.sh`, `.gitignore`, `.quickstart/quickstart.yml`, `CHANGELOG.md`, `LICENSE` and 12 more. dbt project: changed `int_zendesk__updates`, `zendesk__ticket_metrics`; compared `zendesk__sla_policies`, `zendesk__ticket_enriched`, `zendesk__ticket_metrics`, `zendesk__ticket_summary`; SQL on warehouse; tables `time_zone_data` (time_zone_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `organization_tag_data` (organization_tag_data.csv), `domain_name_data` (domain_name_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `organization_data` (organization_data.csv), `user_tag_data` (user_tag_data.csv), `schedule_data` (schedule_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_data` (ticket_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `brand_data_postgres` (brand_data_postgres.csv), `group_data` (group_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `user_data` (user_data.csv)

| Check | Result |
|---|---|
| Security | not checked (attack payloads turned off) |
| Data unchanged | PASS: 99 of 99 comparable valid inputs give the same output |
| Needs review | 0 of 10 inputs in review categories (inputs that break your dbt tests (stg_zendesk__organization: not_null(organization_id); stg_zendesk__schedule_holiday: not_null(holiday_id); stg_zendesk__ticket: not_null(ticket_id); stg_zendesk__ticket_comment: not_null(ticket_comment_id))) differ |

**Why:** not exercisable with this data: no input reaches what the change touched ('chat', 'comment - chat', 'native_messaging'), so identical output proves nothing about it; add rows that have it.

- Note: 196 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 000, 001, 002, 003, 004, 005, 006, 007)

Proof ID `661d227233b4cc5e` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@v0.22.0-a1/out/integration_tests_dbt_project/proof.json`
