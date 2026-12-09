## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear. |

Not checked: `CHANGELOG.md` (documentation); `docs/catalog.json` (not code); `docs/manifest.json` (not code)

---

### `integration_tests (dbt project)`


**The fix changes output on 279 valid inputs.**

For example: If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear.

Reproduce it: `fixwitness replay /tmp/rr/out/run1/runs/jira_v1_3_1/out/integration_tests_dbt_project/proof.json`

Reason code: `SAMPLE_DIFFERS`

Coverage: not exercisable with this data: no input reaches what the change touched ('collaborators', 'labels', 'quarter'), so identical output proves nothing about it; add rows that have it

`integration_tests`: commit `8803f924cec6` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `docs/catalog.json`, `docs/manifest.json`, `integration_tests/ci/sample.profiles.yml` and 4 more. dbt project: changed `int_jira__field_history_scd`, `int_jira__issue_join`, `int_jira__pivot_daily_field_history`, `jira__daily_issue_field_history`, `jira__issue_enhanced`, `jira__timestamp_issue_field_history`; compared `jira__daily_issue_field_history`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__issue_status_transitions`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__timestamp_issue_field_history`, `jira__user_enhanced`; SQL on warehouse; tables `issue_multiselect_history` (issue_multiselect_history.csv), `status` (status.csv), `project` (project.csv), `field_option` (field_option.csv), `issue_type` (issue_type.csv), `user` (user.csv), `sprint` (sprint.csv), `issue` (issue.csv), `priority` (priority.csv), `component` (component.csv), `field` (field.csv), `team` (team.csv), `status_category` (status_category.csv), `issue_field_history` (issue_field_history.csv), `resolution` (resolution.csv), `version` (version.csv), `comment` (comment.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 279 comparable valid inputs give the same output |
| Needs review | 28 of 28 inputs in review categories () differ |

- Note: ignored column(s) jira__issue_status_transitions.transition_until, jira__timestamp_issue_field_history.valid_until: they change between two runs of the original on the same input
- Note: 1 inputs were left out: on them the original's own output changes from run to run (for example ties in ORDER BY or row_number()), so a difference there is not the change's (cases 104)

**Schema and config changes (read from the manifests, no data):**

- `int_jira__field_history_scd` reaches: `int_jira__issue_calendar_spine`, `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_issue_field_history`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `int_jira__issue_join` reaches: `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `int_jira__issue_sprint` reaches: `int_jira__issue_join`, `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `int_jira__pivot_daily_field_history` reaches: `int_jira__field_history_scd`, `int_jira__issue_calendar_spine`, `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_issue_field_history`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `int_jira__pivot_timestamp_field_history` reaches: `int_jira__timestamp_field_history_scd`, `jira__issue_status_transitions`, `jira__timestamp_issue_field_history`
- `int_jira__timestamp_field_history_scd` reaches: `jira__issue_status_transitions`, `jira__timestamp_issue_field_history`
- `jira__daily_issue_field_history` reaches: `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_sprint_issue_history`, `jira__issue_enhanced`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `jira__issue_enhanced` reaches: `int_jira__project_metrics`, `int_jira__user_metrics`, `jira__daily_sprint_issue_history`, `jira__project_enhanced`, `jira__sprint_enhanced`, `jira__user_enhanced`
- `jira__timestamp_issue_field_history` reaches: `jira__issue_status_transitions`
- affected but not compared by the data run: `int_jira__field_history_scd`, `int_jira__issue_calendar_spine`, `int_jira__issue_join`, `int_jira__issue_sprint`, `int_jira__pivot_daily_field_history`, `int_jira__pivot_timestamp_field_history`, `int_jira__project_metrics`, `int_jira__timestamp_field_history_scd`, `int_jira__user_metrics`

_Not checked: dbt tests, documentation, exposures, grants and hooks; how the warehouse treats a new materialization or type (only the declared change is reported); who queries the changed relations outside dbt (dashboards, other tools)._

**What could go wrong:**

- **Values change.** If the file is tables as given, in `jira__daily_issue_field_history`, columns `assignee`, `labels`, `collaborators`, `quarter` disappear and columns `summary`, `components` appear.
  - case 000: `file-structure` input '<tables as given>' (changed)
  - jira__daily_issue_field_history: header: [['date_day', 'date_week', 'issue_id', 'source_relation', 'status', 'status_id', 'sprint', 'story_points', 'story_point_estimate', 'team', 'assignee', 'labe...
  - jira__issue_enhanced: header: [['issue_id', 'parent_issue_id', 'source_relation', 'original_estimate_seconds', 'remaining_estimate_seconds', 'time_spent_seconds', 'assignee_user_id', 'created_at', ...
  - the same change on 7 more input(s): case 001 (no detail), case 002 (2020-11-10 19:19:41.472), case 003 (2020-11-10 19:19:42.472 / 2020-11-10 ...), case 004 (no detail), case 005 (2020-11-12 12:20:53.506), ...

Proof ID `1d8725375eb4f22d` · re-check with `fixwitness replay /tmp/rr/out/run1/runs/jira_v1_3_1/out/integration_tests_dbt_project/proof.json`
