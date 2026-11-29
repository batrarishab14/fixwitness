## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears. |

Not checked: `CHANGELOG.md` (documentation); `README.md` (documentation); `docs/catalog.json` (not code); `docs/index.html` (not code); `docs/manifest.json` (not code); `docs/run_results.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 222 valid inputs.**

For example: If the file is tables as given, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v0.12.2/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `a9628976d152` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 5 more. dbt project: changed `int_jira__agg_multiselect_history`, `int_jira__issue_join`, `jira__daily_issue_field_history`, `jira__issue_enhanced`; compared `jira__daily_issue_field_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `field_option` (field_option.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `component` (component.csv), `user` (user.csv), `issue` (issue.csv), `field` (field.csv), `status_category` (status_category.csv), `issue_type` (issue_type.csv), `resolution` (resolution.csv), `version` (version.csv), `status` (status.csv), `sprint` (sprint.csv), `project` (project.csv), `priority` (priority.csv), `issue_field_history` (issue_field_history.csv), `comment` (comment.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 222 comparable valid inputs give the same output |
| Needs review | 86 of 86 inputs in review categories (inputs that break your dbt tests (stg_jira__field: unique(field_id); stg_jira__issue_field_history: unique_combination_of_columns(field_id, issue_id, updated_at); stg_jira__user: unique(user_id))) differ |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 000: `file-structure` input '<tables as given>' in `None` (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If `id` is the number 0, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 001: `numeric-format` input '0' in `field_option.id` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If `id` repeats the value of another row (10104), in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 003: `duplicate` input '10104' in `field_option.id` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If two `field_option` rows of the same group have `id` = 9007199254740993 and 1, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 004: `pairs` input '9007199254740993 | 1' in `field_option.id` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If a `field_option` row has an empty `_fivetran_synced`, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 005: `empty` input '' in `field_option._fivetran_synced` (changed); input shrunk to the rows that show it
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If `_fivetran_synced` repeats the value of another row ('2020-11-23 12:21:00.979'), in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 006: `duplicate` input '2020-11-23 12:21:00.979' in `field_option._fivetran_synced` (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If two `field_option` rows of the same group have `_fivetran_synced` = '2020-11-17 12:20:52.552' and '2020-11-17 12:20:52.552', in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 007: `pairs` input '2020-11-17 12:20:52.552 | 2020-11-17 12:20:52.552' in `field_option._fivetran_synced` (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
- **Values change.** If a `field_option` row has an empty `name`, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 008: `empty` input '' in `field_option.name` (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...

Proof ID `d3819e9ac4348769` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v0.12.2/out/integration_tests_dbt_project/proof.json`
