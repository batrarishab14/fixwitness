## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `zendesk__ticket_summary`, `unreplied_ticket_count` for 'test.fw_compiled' changes from 0 to 3. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 251 valid inputs.**

For example: If the file is tables as given, in `zendesk__ticket_summary`, `unreplied_ticket_count` for 'test.fw_compiled' changes from 0 to 3.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@pr305/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `7b491eac5b25` (original) vs working tree (fix); changed: `.changes/1.11.1.yml`, `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json` and 2 more. dbt project: changed `zendesk__ticket_summary`; compared `zendesk__ticket_summary`; SQL on warehouse; tables `time_zone_data` (time_zone_data.csv), `ticket_schedule_data` (ticket_schedule_data.csv), `organization_tag_data` (organization_tag_data.csv), `domain_name_data` (domain_name_data.csv), `ticket_comment_data` (ticket_comment_data.csv), `organization_data` (organization_data.csv), `user_tag_data` (user_tag_data.csv), `schedule_data` (schedule_data.csv), `daylight_time_data` (daylight_time_data.csv), `ticket_data` (ticket_data.csv), `ticket_field_history_data` (ticket_field_history_data.csv), `ticket_tag_data` (ticket_tag_data.csv), `brand_data_postgres` (brand_data_postgres.csv), `group_data` (group_data.csv), `ticket_form_history_data` (ticket_form_history_data.csv), `schedule_holiday_data` (schedule_holiday_data.csv), `user_data` (user_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 48 of 299 comparable valid inputs give the same output |
| Not comparable | 1 valid inputs made the original fail too |
| Needs review | 8 of 8 inputs in review categories () differ |

- Note: 1 valid inputs could not be compared because the original failed on them

**What could go wrong:**

- **Numbers change.** If the file is tables as given, in `zendesk__ticket_summary`, `unreplied_ticket_count` for 'test.fw_compiled' changes from 0 to 3.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - zendesk__ticket_summary: row 1, unreplied_ticket_count: '0' -> '3'
  - the same change on 7 more input(s): case 002 (London), case 003 (Dublin / DUBLIN), case 004 (no detail), case 005 (2022-01-19T03:03:33.969Z), case 006 (2022-01-19T03:03:33.969Z / 2022-01-19...), ...

Proof ID `99b1d2ee1bb39d48` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/zendesk@pr305/out/integration_tests_dbt_project/proof.json`
