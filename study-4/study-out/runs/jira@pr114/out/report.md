## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If two `issue` rows of the same group have `_fivetran_deleted` = 'FALSE' and 'false', in `jira__daily_issue_field_history`, the output has 184 rows instead of 183; a new row for '2020-12-10' appears. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code); `integration_tests/.gitignore` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 10 valid inputs.**

For example: If two `issue` rows of the same group have `_fivetran_deleted` = 'FALSE' and 'false', in `jira__daily_issue_field_history`, the output has 184 rows instead of 183; a new row for '2020-12-10' appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@pr114/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `688a1ab627d1` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 9 more. dbt project: changed `int_jira__field_history_scd`, `int_jira__issue_calendar_spine`, `jira__daily_issue_field_history`; compared `jira__daily_issue_field_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `issue` (issue.csv), `priority` (priority.csv), `version` (version.csv), `resolution` (resolution.csv), `component` (component.csv), `issue_field_history` (issue_field_history.csv), `status` (status.csv), `field` (field.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `issue_type` (issue_type.csv), `user` (user.csv), `comment` (comment.csv), `sprint` (sprint.csv), `project` (project.csv), `status_category` (status_category.csv), `field_option` (field_option.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 251 of 261 comparable valid inputs give the same output |
| Needs review | 0 of 45 inputs in review categories (inputs that break your dbt tests (stg_jira__field: unique(field_id); stg_jira__issue_field_history: unique_combination_of_columns(field_id, issue_id, updated_at); stg_jira__user: unique(user_id))) differ |

- Note: 2 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 031, 062)

**What could go wrong:**

- **Rows added or lost.** If two `issue` rows of the same group have `_fivetran_deleted` = 'FALSE' and 'false', in `jira__daily_issue_field_history`, the output has 184 rows instead of 183; a new row for '2020-12-10' appears.
  - case 009: `pairs` input 'FALSE | false' in `issue._fivetran_deleted` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: row count: 214 -> 215
  - jira__daily_issue_field_history: row 154, issue_id: '10018' -> '10015'
- **Rows added or lost.** If two `issue` rows of the same group have `_fivetran_synced` = '2020-11-06 22:23:41' and '2020-11-06 22:23:41', in `jira__daily_issue_field_history`, the output has 215 rows instead of 214; a new row for '2020-12-10' appears.
  - case 012: `pairs` input '2020-11-06 22:23:41 | 2020-11-06 22:23:41' in `issue._fivetran_synced` (changed)
  - jira__daily_issue_field_history: row count: 214 -> 215
  - jira__daily_issue_field_history: row 154, issue_id: '10018' -> '10015'
  - the same change on 6 more input(s): case 023 (2020-06-11 07:38:03 / 2020-06-11 07:3...), case 024 (5ed0edbe2999b60c23255b4f / 5ED0EDBE29...), case 027 (TP-12 / tp-12), case 030 (5ed0edbe2999b60c23255b4f / 5ED0EDBE29...), case 033 (2020-06-11 07:38:03 / 2020-06-11 07:3...), ...

Proof ID `50ea15ef558672f9` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@pr114/out/integration_tests_dbt_project/proof.json`
