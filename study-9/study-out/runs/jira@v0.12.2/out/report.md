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

Reason code: `SAMPLE_DIFFERS`

`integration_tests`: commit `a9628976d152` (original) vs working tree (fix); changed: `CHANGELOG.md`, `README.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/index.html` and 5 more. dbt project: changed `int_jira__agg_multiselect_history`, `int_jira__issue_join`, `jira__daily_issue_field_history`, `jira__issue_enhanced`; compared `jira__daily_issue_field_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__user_enhanced`; SQL on warehouse; tables `issue` (issue.csv), `priority` (priority.csv), `version` (version.csv), `resolution` (resolution.csv), `component` (component.csv), `issue_field_history` (issue_field_history.csv), `status` (status.csv), `field` (field.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `issue_type` (issue_type.csv), `user` (user.csv), `comment` (comment.csv), `sprint` (sprint.csv), `project` (project.csv), `status_category` (status_category.csv), `field_option` (field_option.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 222 comparable valid inputs give the same output |
| Needs review | 86 of 86 inputs in review categories (inputs that break your dbt tests (stg_jira__field: unique(field_id); stg_jira__issue_field_history: unique_combination_of_columns(field_id, issue_id, updated_at); stg_jira__user: unique(user_id))) differ |

**What could go wrong:**

- **Values change.** If the file is tables as given, in `jira__daily_issue_field_history`, column `components` disappears and column `component` appears.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'issue_id', 'status', 'sprint', 'summary', 'components', 'story_points', 'issue_day_id']] -> [['date_day', 'issue_id', 'status', 'component', ...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', 'resolved_at', 'cre...
  - the same change on 7 more input(s): case 001 (0), case 002 (no detail), case 003 (10011), case 004 (9007199254740993 / 1), case 005 (no detail), ...

Proof ID `0e5d1e849612462f` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v0.12.2/out/integration_tests_dbt_project/proof.json`
