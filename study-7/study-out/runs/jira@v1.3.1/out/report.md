## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 279 valid inputs.**

For example: If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v1.3.1/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `496a987a3767` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/ci/sample.profiles.yml` and 4 more. dbt project: changed `int_jira__field_history_scd`, `int_jira__issue_join`, `int_jira__pivot_daily_field_history`, `jira__daily_issue_field_history`, `jira__issue_enhanced`, `jira__timestamp_issue_field_history`; compared `jira__daily_issue_field_history`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__issue_status_transitions`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__timestamp_issue_field_history`, `jira__user_enhanced`; SQL on warehouse; tables `field_option` (field_option.csv), `issue_multiselect_history` (issue_multiselect_history.csv), `component` (component.csv), `user` (user.csv), `issue` (issue.csv), `field` (field.csv), `status_category` (status_category.csv), `issue_type` (issue_type.csv), `resolution` (resolution.csv), `version` (version.csv), `status` (status.csv), `sprint` (sprint.csv), `project` (project.csv), `priority` (priority.csv), `team` (team.csv), `issue_field_history` (issue_field_history.csv), `comment` (comment.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 279 comparable valid inputs give the same output |
| Needs review | 28 of 28 inputs in review categories () differ |

- Note: ignored column(s) jira__issue_enhanced.open_duration_seconds, jira__issue_status_transitions.minutes_in_status, jira__issue_status_transitions.transition_until, jira__project_enhanced.avg_age_currently_open_seconds, jira__project_enhanced.median_age_currently_open_seconds, jira__timestamp_issue_field_history.valid_until: they change between two runs of the original on the same input
- Note: 1 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 066)

**What could go wrong:**

- **Values change.** If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'date_week', 'issue_id', 'source_relation', 'status', 'status_id', 'sprint', 'story_points', 'story_point_estimate', 'team', 'assignee', 'labe...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'source_relation', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', ...
  - the same change on 7 more input(s): case 001 (0), case 003 (10104), case 004 (9007199254740993 / 1), case 005 (no detail), case 006 (2020-11-23 12:21:00.979), ...

Proof ID `4da9ed18478b6047` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/jira@v1.3.1/out/integration_tests_dbt_project/proof.json`
